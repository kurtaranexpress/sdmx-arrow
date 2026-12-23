using System.Collections.Frozen;

namespace Nsiws.Arrow.Core;

/// <summary>
/// The Arrow output profiles of the flat layout.
/// </summary>
/// <remarks>
/// A profile fixes three independent choices: how OBS_VALUE is typed
/// (decimal128(28,10), float64 or UTF-8 text), whether record batches are compressed
/// with Zstandard, and whether coded columns are dictionary-encoded.
/// The enum order is part of the contract: it is the order in which formats
/// are advertised to the host.
/// </remarks>
/// v1 values keep their names and ordinals; the wide-dictionary and float64
/// profiles are appended and must be negotiated explicitly.
public enum Profile
{
    Decimal, Zstd, DictionaryZstd, Text, TextDictionaryZstd, WideDictionaryZstd, TextWideDictionaryZstd,
    Float64, Float64DictionaryZstd, Float64WideDictionaryZstd
}

/// <summary>
/// Media types and capabilities of each <see cref="Profile"/>.
/// </summary>
public static class Profiles
{
    /// <summary>The registered Arrow IPC stream media type.</summary>
    public const string MediaType = "application/vnd.apache.arrow.stream";

    /// <summary>True when OBS_VALUE is sent as the published lexical text.</summary>
    public static bool IsText(Profile profile) => profile is Profile.Text or Profile.TextDictionaryZstd or Profile.TextWideDictionaryZstd;

    /// <summary>
    /// True when OBS_VALUE is sent as float64: for hosts that store the measure
    /// as a double, whose values often need more than ten fraction digits.
    /// </summary>
    public static bool IsFloat64(Profile profile) => profile is Profile.Float64 or Profile.Float64DictionaryZstd or Profile.Float64WideDictionaryZstd;

    /// <summary>True when record batches are Zstandard-compressed.</summary>
    public static bool UsesZstd(Profile profile) => profile is Profile.Zstd or Profile.DictionaryZstd or Profile.TextDictionaryZstd
        or Profile.WideDictionaryZstd or Profile.TextWideDictionaryZstd or Profile.Float64DictionaryZstd or Profile.Float64WideDictionaryZstd;

    /// <summary>True when coded dimensions and attributes may be dictionary-encoded.</summary>
    public static bool UsesDictionary(Profile profile) => profile is Profile.DictionaryZstd or Profile.TextDictionaryZstd
        or Profile.WideDictionaryZstd or Profile.TextWideDictionaryZstd or Profile.Float64DictionaryZstd or Profile.Float64WideDictionaryZstd;

    /// <summary>True for the separately negotiated Int8/Int16/Int32 dictionary profiles.</summary>
    public static bool UsesWideDictionary(Profile profile) => profile is Profile.WideDictionaryZstd or Profile.TextWideDictionaryZstd
        or Profile.Float64WideDictionaryZstd;

    /// <summary>
    /// The exact Accept / Content-Type value for a profile. The plain media type
    /// (no parameter) selects the uncompressed decimal profile.
    /// </summary>
    /// <exception cref="ArgumentOutOfRangeException">The value is not a defined profile.</exception>
    public static string Mime(Profile p) => p switch
    {
        Profile.Decimal => MediaType,
        Profile.Zstd => MediaType + ";profile=sdmx-zstd",
        Profile.DictionaryZstd => MediaType + ";profile=sdmx-dict-zstd",
        Profile.Text => MediaType + ";profile=sdmx-text",
        Profile.TextDictionaryZstd => MediaType + ";profile=sdmx-text-dict-zstd",
        Profile.WideDictionaryZstd => MediaType + ";profile=sdmx-wide-dict-zstd",
        Profile.TextWideDictionaryZstd => MediaType + ";profile=sdmx-text-wide-dict-zstd",
        Profile.Float64 => MediaType + ";profile=sdmx-float64",
        Profile.Float64DictionaryZstd => MediaType + ";profile=sdmx-float64-dict-zstd",
        Profile.Float64WideDictionaryZstd => MediaType + ";profile=sdmx-float64-wide-dict-zstd",
        _ => throw new ArgumentOutOfRangeException(nameof(p))
    };
}

/// <summary>Declared group key and its attached attributes, in DSD order.</summary>
public sealed class GroupLayout
{
    public string Id { get; }
    public IReadOnlyList<string> Dimensions { get; }
    public IReadOnlyList<string> Attributes { get; }

    public GroupLayout(string id, IEnumerable<string> dimensions, IEnumerable<string> attributes)
    {
        ArgumentException.ThrowIfNullOrEmpty(id);
        Id = id;
        Dimensions = Array.AsReadOnly(dimensions.ToArray());
        Attributes = Array.AsReadOnly(attributes.ToArray());
    }
}

/// <summary>
/// Column layout of one flat SDMX stream: which columns exist,
/// in which order, and which of them are coded.
/// </summary>
/// <remarks>
/// <para>
/// This is the transport contract only. Neither the layout nor the encoder
/// references NSIWS, DataRetriever, the Mapping Store or an SDMXSource runtime
/// assembly, so the core can be tested and reused without a host.
/// </para>
/// <para>
/// Physical column order: every dimension in DSD order (TIME_PERIOD included),
/// then OBS_VALUE, then every attribute in DSD order. Series and observation
/// attributes are listed separately so that the schema metadata can tell a
/// client where each attribute is attached.
/// </para>
/// <para>
/// The constructor rejects any shape outside version 1 instead of emitting a
/// partial stream: 2 to 128 dimensions with a declared observation layout, at most
/// 128 attributes, non-empty and unique column identifiers, and every attribute
/// attached at exactly one of the dataset, group, series or observation levels.
/// </para>
/// </remarks>
public sealed class Layout
{
    /// <summary>Dataflow URN, written to the schema metadata.</summary>
    public string Flow { get; }

    /// <summary>Data structure definition URN, written to the schema metadata.</summary>
    public string Dsd { get; }

    /// <summary>All dimensions in DSD order, including TIME_PERIOD.</summary>
    public IReadOnlyList<string> Dimensions { get; }

    /// <summary>The requested observation dimension, or AllDimensions for a flat view.</summary>
    public string DimensionAtObservation { get; }

    /// <summary>Permitted series-key callback IDs (all dimensions for AllDimensions).</summary>
    public IReadOnlyList<string> SeriesDimensions { get; }

    /// <summary>Attributes attached to the dataset (constant across its rows).</summary>
    public IReadOnlyList<string> DatasetAttributes { get; }

    /// <summary>Named group definitions and their attached attributes.</summary>
    public IReadOnlyList<GroupLayout> Groups { get; }

    /// <summary>Attributes attached at series level.</summary>
    public IReadOnlyList<string> SeriesAttributes { get; }

    /// <summary>Attributes attached at observation level.</summary>
    public IReadOnlyList<string> ObservationAttributes { get; }

    /// <summary>All attributes in DSD order: the physical column order after OBS_VALUE.</summary>
    public IReadOnlyList<string> Attributes { get; }

    /// <summary>Dimensions and attributes with a coded representation (dictionary candidates).</summary>
    public IReadOnlySet<string> Coded { get; }

    /// <exception cref="ArgumentException">
    /// The structure is outside the flat SDMX 2.1 time-series layout of version 1.
    /// </exception>
    public Layout(string flow, string dsd, string[] dims, string[] seriesAttrs, string[] obsAttrs, string[] attributes, IEnumerable<string> coded)
        : this(flow, dsd, dims, [], seriesAttrs, obsAttrs, attributes, coded) { }

    /// <summary>Creates a layout including dataset-level attributes.</summary>
    public Layout(string flow, string dsd, string[] dims, string[] datasetAttrs, string[] seriesAttrs, string[] obsAttrs, string[] attributes, IEnumerable<string> coded)
        : this(flow, dsd, dims, datasetAttrs, [], seriesAttrs, obsAttrs, attributes, coded) { }

    /// <summary>Creates a layout including declared group keys and group attributes.</summary>
    public Layout(string flow, string dsd, string[] dims, string[] datasetAttrs, GroupLayout[] groups, string[] seriesAttrs, string[] obsAttrs, string[] attributes, IEnumerable<string> coded)
        : this(flow, dsd, dims, datasetAttrs, groups, seriesAttrs, obsAttrs, attributes, coded, "TIME_PERIOD") { }

    /// <summary>Creates a layout with a fixed or fully flat observation dimension.</summary>
    public Layout(string flow, string dsd, string[] dims, string[] datasetAttrs, GroupLayout[] groups,
        string[] seriesAttrs, string[] obsAttrs, string[] attributes, IEnumerable<string> coded, string dimensionAtObservation)
    {
        ArgumentException.ThrowIfNullOrEmpty(flow);
        ArgumentException.ThrowIfNullOrEmpty(dsd);

        // Every physical column name, used for the emptiness and uniqueness checks.
        var ids = dims.Concat(attributes).Append("OBS_VALUE").ToArray();
        var scoped = datasetAttrs.Concat(groups.SelectMany(g => g.Attributes)).Concat(seriesAttrs).Concat(obsAttrs).ToArray();
        bool allDimensions = dimensionAtObservation == "AllDimensions";
        var seriesDimensions = dims.Where(d => allDimensions || d != dimensionAtObservation).ToHashSet(StringComparer.Ordinal);
        if (dims.Length is < 2 or > 128 || (!allDimensions && !dims.Contains(dimensionAtObservation, StringComparer.Ordinal)) ||
           (allDimensions && groups.Length != 0) ||
           attributes.Length > 128 || ids.Any(string.IsNullOrEmpty) ||
           groups.Select(g => g.Id).Distinct(StringComparer.Ordinal).Count() != groups.Length ||
           groups.Any(g => g.Dimensions.Count == 0 ||
               g.Dimensions.Distinct(StringComparer.Ordinal).Count() != g.Dimensions.Count ||
               !seriesDimensions.IsSupersetOf(g.Dimensions)) ||
           ids.Distinct(StringComparer.Ordinal).Count() != ids.Length ||
           scoped.Distinct(StringComparer.Ordinal).Count() != attributes.Length ||
           scoped.Length != attributes.Length ||
           !scoped.ToHashSet(StringComparer.Ordinal).SetEquals(attributes))
        {
            throw new ArgumentException("Unsupported flat SDMX layout.");
        }

        Flow = flow;
        Dsd = dsd;

        // Defensive copies: callers keep ownership of the arrays they pass in.
        Dimensions = Array.AsReadOnly((string[])dims.Clone());
        DimensionAtObservation = dimensionAtObservation;
        SeriesDimensions = Array.AsReadOnly(dims.Where(d => allDimensions || d != dimensionAtObservation).ToArray());
        Groups = Array.AsReadOnly((GroupLayout[])groups.Clone());
        DatasetAttributes = Array.AsReadOnly((string[])datasetAttrs.Clone());
        SeriesAttributes = Array.AsReadOnly((string[])seriesAttrs.Clone());
        ObservationAttributes = Array.AsReadOnly((string[])obsAttrs.Clone());
        Attributes = Array.AsReadOnly((string[])attributes.Clone());
        Coded = coded.ToFrozenSet(StringComparer.Ordinal);
        if (!Coded.IsSubsetOf(dims.Concat(attributes)))
        {
            throw new ArgumentException("Unknown coded field.");
        }
    }
}


