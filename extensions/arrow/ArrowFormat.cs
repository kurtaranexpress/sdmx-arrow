// Independent experimental NSIWS extension. Existing REST formats are unmodified.
//
// How the extension plugs into NSIWS:
//   1. The host asks ArrowFormatFactory, an IDataWriterPluginContract, which
//      data formats it offers for a REST data request.
//   2. For a supported request it offers one ArrowFormat per Profile, each
//      advertised under that profile's media type. The host matches them
//      against the client's Accept header like any other format.
//   3. For the chosen format the host asks ArrowWriterFactory for a writer
//      engine and drives it with its normal data-retrieval callbacks
//      (see ArrowWriter). Retrieval, mapping and permissions stay with the host.
// Requests that cannot be served exactly get no Arrow format at all, so the
// host answers with its usual 406 instead of a partial stream.
using Microsoft.Extensions.Configuration;
using System.Net;
using System.Net.Mime;
using System.Text;
using System.Xml;
using Nsiws.Arrow.Core;
using Estat.Sdmxsource.Extension.Extension;
using Estat.Sdmxsource.Extension.Factory;
using Estat.Sdmxsource.Extension.Model;
using Org.Sdmxsource.Sdmx.Api.Constants;
using Org.Sdmxsource.Sdmx.Api.Engine;
using Org.Sdmxsource.Sdmx.Api.Factory;
using Org.Sdmxsource.Sdmx.Api.Model.Data;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.DataStructure;
using Org.Sdmxsource.Util;

namespace Nsiws.Arrow;

/// <summary>
/// Derives the flat v1 <see cref="Layout"/> from a dataflow and its DSD.
/// </summary>
internal static class LayoutResolver
{
    /// <summary>
    /// Returns the layout, or null when the structure is outside version 1.
    /// </summary>
    /// <remarks>
    /// Supported subset: SDMX 2.1 time series with a single OBS_VALUE measure,
    /// 2 to 128 dimensions, and up to 128
    /// attributes, each attached at dataset, group, series or observation level.
    /// Complex attributes and measure dimensions are rejected
    /// rather than omitted from the output.
    /// </remarks>
    public static Layout? TryCreate(IDataflowObject flow, IDataStructureObject dsd)
        => TryCreateForQuery(flow, dsd, null);

    /// <summary>Selects the callback layout for the actual query, not just the DSD.</summary>
    public static Layout? TryCreateForQuery(IDataflowObject flow, IDataStructureObject dsd, string? requestedObservationDimension)
    {
        // First supported subset: SDMX 2.1 single OBS_VALUE time-series,
        // no complex attributes. Reject rather than omit.
        if (flow?.Urn == null || dsd?.Urn == null ||
            dsd.PrimaryMeasure?.Id != "OBS_VALUE" || dsd.DimensionList?.Dimensions == null ||
            dsd.AttributeList?.Attributes == null ||
            (dsd.MeasureList?.Measures?.Any(m => m.Id != "OBS_VALUE") == true) ||
            dsd.GetDimensions(SdmxStructureEnumType.MeasureDimension).Any())
        {
            return null;
        }

        // SDMX 3.0 array (multi-value) components are not delivered to a plug-in
        // format by the stock host: in its SDMX 2.1 retrieval an array attribute
        // is dropped without any callback (lab trace mode `arrays`). Accepting the
        // DSD would write nulls where the published data has values. Refuse.
        if (HasArrayComponent(dsd))
            return null;

        var dims = dsd.DimensionList.Dimensions.Select(d => d.Id).ToArray();
        if (dims.Length is < 2 or > 128)
            return null;
        bool hasTime = dims.Contains("TIME_PERIOD", StringComparer.Ordinal);
        string observationDimension = string.IsNullOrEmpty(requestedObservationDimension)
            ? (hasTime ? "TIME_PERIOD" : "AllDimensions") : requestedObservationDimension;
        // The host has been observed to emit explicit concept callbacks for
        // AllDimensions and implicit callbacks for a named observation axis.
        if (observationDimension != "AllDimensions" &&
            !dims.Contains(observationDimension, StringComparer.Ordinal))
            return null;

        // The initial regrouping acceptance covers time-bearing DSDs with
        // observation-only attributes. Do not infer the relocation of series,
        // group or dataset attributes until those combinations are tested.
        bool regrouped = observationDimension != (hasTime ? "TIME_PERIOD" : "AllDimensions");
        if (regrouped && (!hasTime || dsd.Groups.Any() || dsd.DatasetAttributes.Any() ||
            dsd.GetSeriesAttributes("TIME_PERIOD").Any() || dsd.GroupAttributes.Any()))
            return null;

        // Resolve named group relationships explicitly, not from the order of callback IDs.
        var all = dsd.AttributeList.Attributes.Select(a => a.Id).ToArray();
        var dataset = dsd.DatasetAttributes.Select(a => a.Id).ToArray();
        var groupAttributes = dsd.GroupAttributes;
        var groups = dsd.Groups.Select(g => new GroupLayout(g.Id, g.DimensionRefs,
            groupAttributes.Where(a => a.AttachmentGroup == g.Id).Select(a => a.Id))).ToArray();
        var groupIds = groups.SelectMany(g => g.Attributes).ToHashSet(StringComparer.Ordinal);
        if (!groupIds.SetEquals(groupAttributes.Select(a => a.Id)) ||
            groups.Select(g => g.Id).Distinct(StringComparer.Ordinal).Count() != groups.Length ||
            (observationDimension == "AllDimensions" && groups.Length != 0) ||
            groups.Any(g => string.IsNullOrEmpty(g.Id) || g.Dimensions.Count == 0 ||
                g.Dimensions.Distinct(StringComparer.Ordinal).Count() != g.Dimensions.Count ||
                g.Dimensions.Any(d => d == "TIME_PERIOD" || !dims.Contains(d, StringComparer.Ordinal))))
            return null;

        var series = dsd.GetSeriesAttributes(observationDimension).Select(a => a.Id).Where(id => !groupIds.Contains(id)).ToArray();
        var obs = dsd.GetObservationAttributes(observationDimension).Select(a => a.Id).ToArray();
        var scoped = dataset.Concat(groups.SelectMany(g => g.Attributes)).Concat(series).Concat(obs).ToArray();
        if (all.Length > 128 || scoped.Length != all.Length || scoped.Distinct(StringComparer.Ordinal).Count() != all.Length ||
            !scoped.ToHashSet(StringComparer.Ordinal).SetEquals(all))
        {
            return null;
        }

        var ids = dims.Concat(all).Append("OBS_VALUE").ToArray();
        if (ids.Any(string.IsNullOrEmpty) || ids.Distinct(StringComparer.Ordinal).Count() != ids.Length)
            return null;

        // Coded components are the dictionary candidates; whether a dictionary is
        // actually used depends on the profile and the codelist size (CodebookLoader).
        var coded = dsd.GetDimensions(SdmxStructureEnumType.Dimension, SdmxStructureEnumType.MeasureDimension)
            .Cast<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent>()
            .Concat(dsd.AttributeList.Attributes.Cast<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent>())
            .Where(c => c.HasCodedRepresentation()).Select(c => c.Id).ToHashSet(StringComparer.Ordinal);
        return new Layout(flow.Urn.OriginalString, dsd.Urn.OriginalString, dims, dataset, groups, series, obs, all, coded, observationDimension);
    }

    /// <summary>True if any dimension, attribute or measure may hold more than one value.</summary>
    internal static bool HasArrayComponent(IDataStructureObject dsd)
    {
        IEnumerable<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent> components =
            dsd.DimensionList.Dimensions.Cast<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent>()
                .Concat(dsd.AttributeList.Attributes)
                .Concat((IEnumerable<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent>?)dsd.MeasureList?.Measures
                    ?? Enumerable.Empty<Org.Sdmxsource.Sdmx.Api.Model.Objects.Base.IComponent>());
        if (dsd.PrimaryMeasure != null)
            components = components.Append(dsd.PrimaryMeasure);
        return components.Any(c => c?.Representation?.MaxOccurs is { } max && (max.IsUnbounded || max.Occurrences > 1));
    }
}

/// <summary>
/// One Arrow data format offered to the host: a profile, the request's
/// layout and, for dictionary profiles, the request's codelists.
/// </summary>
internal sealed class ArrowFormat : AbstractRestFormat, IDataFormat
{
    public Profile Profile { get; }

    public Layout Layout { get; }

    /// <summary>Dictionaries by column id; empty for non-dictionary profiles.</summary>
    public IReadOnlyDictionary<string, Codebook> Books { get; }

    public ArrowFormat(Profile profile, Layout layout, IReadOnlyDictionary<string, Codebook> books) : base(new UTF8Encoding(false))
    {
        Profile = profile;
        Layout = layout;
        Books = books;
    }

    public string FormatAsString => "Experimental Arrow IPC (SDMX 2.1 time series subset)";

    public DataType SdmxDataFormat => DataType.GetFromEnum(DataEnumType.Generic21);
}

/// <summary>
/// Entry point discovered by the host: offers the Arrow formats for a REST
/// data request.
/// </summary>
/// <remarks>
/// Nothing is offered when the host access policy does not allow Arrow
/// (see <see cref="HostAccessPolicy"/>), or for history and as-of queries,
/// or for structures outside version 1.
/// Codelists are loaded lazily, only when a dictionary profile is chosen.
/// </remarks>
public sealed class ArrowFormatFactory : IDataWriterPluginContract
{
    private readonly Func<HostAccessDecision> access;

    /// <param name="running">The configuration the host was started with.</param>
    public ArrowFormatFactory(IConfiguration running) : this(() => HostAccessPolicy.Decide(running)) { }

    /// <summary>Test seam: supplies the access decision instead of reading host settings.</summary>
    internal ArrowFormatFactory(Func<HostAccessDecision> access) => this.access = access;

    public IEnumerable<string> GetAvailableDataFormats() =>
        access().ArrowAllowed ? Enum.GetValues<Profile>().Select(Profiles.Mime) : [];

    public IEnumerable<IRestResponse<IDataFormat>> GetDataFormats(IRestDataRequest request)
    {
        ArgumentNullException.ThrowIfNull(request);
        // v1 scope: no Arrow where the host applies access control (HostAccessPolicy).
        if (!access().ArrowAllowed)
            yield break;

        var q = request.DataQuery;
        if (q == null || q.IncludeHistory || q.AsOfDate?.Date != null)
        {
            yield break;
        }

        var layout = LayoutResolver.TryCreateForQuery(q.Dataflow, q.DataStructure, q.DimensionAtObservation);
        if (layout == null)
            yield break;

        // One response per profile. The format, and its codelists, are only
        // built if the host selects that profile for this request.
        foreach (var profile in OfferedProfiles(request.Headers))
            yield return new RestResponse<IDataFormat>(
                new Lazy<IDataFormat>(() => new ArrowFormat(profile, layout, Profiles.UsesDictionary(profile) ?
                    CodebookLoader.Load(q.DataStructure, request.RetrievalManager, Profiles.UsesWideDictionary(profile)) : new Dictionary<string, Codebook>())),
                new ResponseContentHeader(new ContentType(Profiles.Mime(profile)), new Lazy<string>(() => null!)));
    }

    /// <summary>
    /// Every profile, except when the request names the plain media type: then
    /// the uncompressed decimal profile and those the request names as well.
    /// </summary>
    /// <remarks>
    /// To the host a type without a profile matches every profile equally. It
    /// takes the first of equal matches, and which one is first depends on the
    /// order in which it loaded the plug-ins. The plain type means one profile.
    /// </remarks>
    private static IEnumerable<Profile> OfferedProfiles(WebHeaderCollection headers)
    {
        var asked = headers.GetAcceptHeaderContentTypes()
            .Where(type => string.Equals(type.MediaType, Profiles.MediaType, StringComparison.OrdinalIgnoreCase))
            .Select(type => type.Parameters["profile"]).ToArray();
        var all = Enum.GetValues<Profile>();
        return !asked.Contains(null) ? all : all.Where(profile => profile == Profile.Decimal ||
            asked.Contains(new ContentType(Profiles.Mime(profile)).Parameters["profile"], StringComparer.OrdinalIgnoreCase));
    }

    /// <summary>SOAP is not supported.</summary>
    public IDataFormat GetDataFormat(ISoapRequest<DataType> request, XmlWriter writer) => null!;
}

/// <summary>Creates an <see cref="ArrowWriter"/> for an <see cref="ArrowFormat"/> chosen by the host.</summary>
public sealed class ArrowWriterFactory : IDataWriterFactory
{
    public IDataWriterEngine GetDataWriterEngine(IDataFormat format, Stream stream)
        => format is ArrowFormat arrow && stream != null ? new ArrowWriter(stream, arrow) : null!;
}


