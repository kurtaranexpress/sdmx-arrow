using System.Text;
using Nsiws.Arrow.Core;
using Org.Sdmxsource.Sdmx.Api.Constants;
using Org.Sdmxsource.Sdmx.Api.Engine;
using Org.Sdmxsource.Sdmx.Api.Model;
using Org.Sdmxsource.Sdmx.Api.Model.Data;
using Org.Sdmxsource.Sdmx.Api.Model.Header;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.Base;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.DataStructure;

namespace Nsiws.Arrow;

/// <summary>
/// NSIWS data writer for the Arrow formats: turns SDMXSource writer
/// callbacks into flat rows for <see cref="ArrowEncoder"/>.
/// </summary>
/// <remarks>
/// <para>
/// The host drives the writer with the usual SDMX callback sequence:
/// <c>StartDataset</c>, optional dataset attributes and groups, then for each series <c>StartSeries</c>,
/// <c>WriteSeriesKeyValue</c> and series <c>WriteAttributeValue</c> calls, then
/// for each observation <c>WriteObservation</c> followed by its observation
/// attributes, and finally <c>Close</c>.
/// </para>
/// <para>
/// One row is pending at a time. An observation becomes a complete row only
/// when the next observation, series or <c>Close</c> arrives, because its
/// attributes follow it. <c>Commit</c> then hands the row to the encoder.
/// </para>
/// <para>
/// This class only checks callback order and flattens series and observation
/// state into fixed row slots. The Arrow schema, value conversion, compression
/// and IPC framing live in <c>Nsiws.Arrow.Core</c>. Every unsupported or
/// out-of-order callback fails the stream (see <see cref="Require"/>); it is
/// never silently skipped.
/// </para>
/// </remarks>
internal sealed class ArrowWriter : IDataWriterEngine
{
    private readonly ArrowFormat format;
    private readonly Layout layout;
    private readonly ArrowEncoder encoder;

    // Callback id to position in the row arrays below, resolved once per request:
    // series dimensions and series attributes are accepted inside a series,
    // observation attributes only after an observation.
    private readonly Dictionary<string, int> dimSlots, datasetSlots, seriesSlots, obsSlots;

    // The current row, in layout order. Series values stay in place for every
    // observation of the series; observation values are cleared per observation.
    private readonly string?[] dimensions, attributes;
    private readonly bool[] attributeSeen;
    private readonly int fixedObservationSlot;
    private int activeObservationSlot = -1;
    private readonly int[] observationPositions, seriesResetPositions;

    // Groups arrive before the first series in the pinned host. Retain only
    // group keys/attributes, not observations; resolve each group once per series.
    private readonly Dictionary<string, GroupState> groups;
    private GroupState? activeGroup;

    private sealed class GroupState
    {
        public Dictionary<string, int> KeySlots { get; }
        public Dictionary<string, int> AttributeSlots { get; }
        public int[] SeriesPositions { get; }
        public int[] RowAttributePositions { get; }
        public string?[] Keys { get; }
        public string?[] Values { get; }
        public bool[] Seen { get; }
        public Dictionary<string, string?[]> Records { get; } = new(StringComparer.Ordinal);

        public GroupState(GroupLayout group, Dictionary<string, int> dimensionPositions, Dictionary<string, int> attributePositions)
        {
            KeySlots = Slots(group.Dimensions);
            AttributeSlots = Slots(group.Attributes);
            SeriesPositions = group.Dimensions.Select(id => dimensionPositions[id]).ToArray();
            RowAttributePositions = group.Attributes.Select(id => attributePositions[id]).ToArray();
            Keys = new string?[KeySlots.Count];
            Values = new string?[AttributeSlots.Count];
            Seen = new bool[Values.Length];
        }

        // Length-prefix each value: no delimiter collision, even with arbitrary SDMX strings.
        public static string Key(IEnumerable<string?> values)
        {
            var key = new StringBuilder();
            foreach (var value in values)
                key.Append(value!.Length).Append(':').Append(value);
            return key.ToString();
        }

        public void Reset()
        {
            Array.Clear(Keys);
            Array.Clear(Values);
            Array.Clear(Seen);
        }
    }

    private int seriesDimensionCount;
    private readonly bool emptyIsNull;
    private ArrowMeasure measure;

    // started: dataset open; inSeries: series key being written or written;
    // pending: an observation awaits its attributes and has not been committed.
    private bool started, inSeries, pending, closed, failed, disposed;

    private static Dictionary<string, int> Slots(IReadOnlyList<string> ids) => ids.Select((id, i) => (id, i)).ToDictionary(x => x.id, x => x.i, StringComparer.Ordinal);

    public ArrowWriter(Stream stream, ArrowFormat format)
    {
        this.format = format;
        layout = format.Layout;
        emptyIsNull = !Profiles.IsText(format.Profile);

        // Map callback IDs directly to the physical row slots once per request.
        var dimensionPositions = Slots(layout.Dimensions);
        var attributePositions = Slots(layout.Attributes);
        dimSlots = layout.SeriesDimensions.ToDictionary(id => id, id => dimensionPositions[id], StringComparer.Ordinal);
        datasetSlots = layout.DatasetAttributes.ToDictionary(id => id, id => attributePositions[id], StringComparer.Ordinal);
        // Without a fixed observation dimension the host writes the attributes that
        // depend on some of the dimensions after every observation, like the others.
        bool flat = layout.DimensionAtObservation == "AllDimensions";
        seriesSlots = (flat ? [] : layout.SeriesAttributes).ToDictionary(id => id, id => attributePositions[id], StringComparer.Ordinal);
        obsSlots = (flat ? layout.SeriesAttributes.Concat(layout.ObservationAttributes) : layout.ObservationAttributes)
            .ToDictionary(id => id, id => attributePositions[id], StringComparer.Ordinal);
        fixedObservationSlot = flat ? -1 : dimensionPositions[layout.DimensionAtObservation];
        observationPositions = obsSlots.Values.ToArray();
        groups = layout.Groups.ToDictionary(g => g.Id, g => new GroupState(g, dimensionPositions, attributePositions), StringComparer.Ordinal);
        seriesResetPositions = seriesSlots.Values.Concat(observationPositions)
            .Concat(groups.Values.SelectMany(g => g.RowAttributePositions)).ToArray();

        dimensions = new string?[layout.Dimensions.Count];
        attributes = new string?[layout.Attributes.Count];
        attributeSeen = new bool[attributes.Length];
        encoder = new ArrowEncoder(stream, format.Profile, layout, format.Books);
    }

    /// <summary>The first refused callback, for the host's log: the host drops that exception and reports only the one of Close. Never a value.</summary>
    private string? failure;

    /// <summary>Fails the writer and aborts the encoder, so no end-of-stream marker is written.</summary>
    private void Fail() { failed = true; encoder.Abort(); }

    /// <summary>Guards every callback; fails the stream before throwing.</summary>
    private void Require(bool ok, string message)
    {
        if (!ok || failed || closed || disposed)
        {
            failure ??= message;
            Fail();
            throw new NotSupportedException(message);
        }
    }

    private void NoAnnotations(IAnnotation[] annotations) => Require(annotations == null || annotations.Length == 0, "Annotations unsupported by this profile.");

    public void WriteHeader(IHeader header) { /* Flow/DSD references are in schema metadata. */ }

    /// <summary>
    /// Opens the single dataset. The dataflow and DSD must be the ones the
    /// format was resolved for, with the negotiated observation layout.
    /// </summary>
    public void StartDataset(IDataflowObject dataflow, IDataStructureObject dsd, IDatasetHeader header, params IAnnotation[] annotations)
    {
        Require(!started && dataflow?.Urn?.OriginalString == layout.Flow && dsd?.Urn?.OriginalString == layout.Dsd, "Unexpected/multiple dataset.");
        Require(string.IsNullOrEmpty(header?.DataStructureReference?.DimensionAtObservation) || header.DataStructureReference.DimensionAtObservation == layout.DimensionAtObservation, "Unexpected observation layout.");
        NoAnnotations(annotations);
        started = true;
        try
        {
            encoder.Begin();
        }
        catch
        {
            Fail();
            throw;
        }
    }

    /// <summary>Commits the pending row of the previous series and clears the row.</summary>
    public void StartSeries(params IAnnotation[] annotations)
    {
        Require(started && !closed, "Dataset not open.");
        NoAnnotations(annotations);
        FinishGroup();
        Commit();
        System.Array.Clear(dimensions);
        if (datasetSlots.Count == 0)
        {
            System.Array.Clear(attributes);
            System.Array.Clear(attributeSeen);
        }
        else
        {
            // A dataset attribute is written once, before any series, and survives every series reset.
            foreach (int i in seriesResetPositions)
            {
                attributes[i] = null;
                attributeSeen[i] = false;
            }
        }
        seriesDimensionCount = 0;
        activeObservationSlot = -1;
        inSeries = true;
    }

    /// <summary>Sets one series-key dimension. Each must arrive once, before the first observation.</summary>
    public void WriteSeriesKeyValue(string id, string code)
    {
        int i = -1;
        Require(inSeries && !pending && dimSlots.TryGetValue(id, out i) && !string.IsNullOrEmpty(code), "Invalid series dimension.");
        Require(dimensions[i] == null, "Duplicate series dimension.");
        dimensions[i] = code;
        seriesDimensionCount++;
    }

    public void WriteObservation(string obsConceptValue, string obsValue, params IAnnotation[] annotations)
        => WriteObservation(layout.DimensionAtObservation, obsConceptValue, obsValue, annotations);

    /// <summary>
    /// Commits the previous observation, then starts a new pending row with
    /// this period and value. Its observation attributes may follow.
    /// </summary>
    public void WriteObservation(string observationConceptId, string obsConceptValue, string obsValue, params IAnnotation[] annotations)
    {
        Require(inSeries && !string.IsNullOrEmpty(obsConceptValue), "Invalid observation dimension.");
        NoAnnotations(annotations);
        int observationSlot = fixedObservationSlot;
        if (observationSlot >= 0)
        {
            Require(observationConceptId == layout.DimensionAtObservation &&
                seriesDimensionCount == dimSlots.Count, "Invalid or incomplete fixed observation key.");
        }
        else
        {
            // In AllDimensions the pinned host supplies every other dimension
            // as a series key, then explicitly names the remaining concept.
            // Never guess the concept or reuse an incomplete row.
            Require(dimSlots.TryGetValue(observationConceptId, out observationSlot) &&
                seriesDimensionCount == dimensions.Length - 1 &&
                (activeObservationSlot == observationSlot ||
                    (activeObservationSlot == -1 && dimensions[observationSlot] == null)),
                "Invalid or incomplete flat observation key.");
        }
        bool firstObservation = !pending;
        Commit();
        activeObservationSlot = observationSlot;
        if (firstObservation && groups.Count != 0)
            CopyGroupAttributes();
        try
        {
            // The host hands over a database null as an empty text. No number is
            // written so, hence it can only mean "no value" in a numeric column.
            measure = encoder.PrepareMeasure(emptyIsNull && obsValue?.Length == 0 ? null : obsValue);
        }
        catch
        {
            Fail();
            throw;
        }
        dimensions[observationSlot] = obsConceptValue;
        foreach (int i in observationPositions)
        {
            attributes[i] = null;
            attributeSeen[i] = false;
        }
        pending = true;
    }

    /// <summary>
    /// Sets a dataset attribute before the first series, a series attribute
    /// before its first observation, or an observation attribute afterwards.
    /// Repeated or incorrectly scoped attributes are refused.
    /// </summary>
    public void WriteAttributeValue(string id, string attributeValue)
    {
        Require(started, "Dataset not open.");
        if (activeGroup != null)
        {
            Require(activeGroup.AttributeSlots.TryGetValue(id, out int groupSlot), "Attribute is not declared for this group.");
            Require(!activeGroup.Seen[groupSlot], "Repeated group attribute.");
            activeGroup.Seen[groupSlot] = true;
            activeGroup.Values[groupSlot] = attributeValue;
            return;
        }
        var slots = !inSeries ? datasetSlots : pending ? obsSlots : seriesSlots;
        Require(slots.TryGetValue(id, out int i), "Attribute is not declared at this level.");
        Require(!attributeSeen[i], "Repeated attribute.");
        attributeSeen[i] = true;
        attributes[i] = attributeValue;
    }

    /// <summary>Hands the pending row, if any, to the encoder.</summary>
    private void Commit()
    {
        if (!pending)
            return;
        try
        {
            encoder.AppendRow(dimensions, measure, attributes);
            pending = false;
        }
        catch
        {
            Fail();
            throw;
        }
    }

    /// <summary>
    /// Commits the last row and completes the stream. A footer means the host
    /// is reporting an incomplete or failed response, so the stream is failed
    /// instead of completed. A writer that never started a dataset closes
    /// without writing anything.
    /// </summary>
    public void Close(params IFooterMessage[] footer)
    {
        if (closed)
            return;
        Require(footer == null || footer.Length == 0, failure == null ? "Incomplete/error stream." : "Incomplete/error stream. First refusal: " + failure);
        if (!started)
        {
            closed = true;
            return;
        }
        try
        {
            FinishGroup();
            Commit();
            encoder.Complete();
            closed = true;
            Console.WriteLine($"ARROW_EXTENSION rows={encoder.Rows} batches={encoder.Batches} profile={format.Profile}");
        }
        catch
        {
            Fail();
            throw;
        }
        finally
        {
            Dispose();
        }
    }

    public void Dispose()
    {
        if (disposed)
            return;
        disposed = true;
        encoder.Dispose();
    }

    /// <summary>Opens a declared group before any series. Late groups cannot be streamed safely.</summary>
    public void StartGroup(string groupId, params IAnnotation[] annotations)
    {
        Require(started && !inSeries, "Group must precede all series.");
        NoAnnotations(annotations);
        FinishGroup();
        Require(groups.TryGetValue(groupId, out var group), "Unknown group.");
        activeGroup = group!;
        activeGroup.Reset();
    }

    public void WriteGroupKeyValue(string id, string value)
    {
        Require(activeGroup != null, "Group not open.");
        var group = activeGroup!;
        Require(group.KeySlots.TryGetValue(id, out int i) && !string.IsNullOrEmpty(value), "Invalid group dimension.");
        Require(group.Keys[i] == null, "Duplicate group dimension.");
        group.Keys[i] = value;
    }

    private void FinishGroup()
    {
        if (activeGroup == null)
            return;
        Require(activeGroup.Keys.All(k => k != null), "Incomplete group key.");
        string key = GroupState.Key(activeGroup.Keys);
        Require(activeGroup.Records.TryAdd(key, (string?[])activeGroup.Values.Clone()), "Duplicate group key.");
        activeGroup = null;
    }

    private void CopyGroupAttributes()
    {
        foreach (var group in groups.Values)
        {
            string key = GroupState.Key(group.SeriesPositions.Select(i => dimensions[i]));
            if (!group.Records.TryGetValue(key, out var values))
                continue;
            for (int i = 0; i < values.Length; i++)
                attributes[group.RowAttributePositions[i]] = values[i];
        }
    }

    // Callbacks still outside the layout fail the stream.
    public void WriteComplexAttributeValue(IKeyValue keyValue) => Require(false, "Complex attributes unsupported.");

    public void WriteComplexMeasureValue(IKeyValue keyValue) => Require(false, "Complex measures unsupported.");

    public void WriteMeasureValue(string id, string value) => Require(false, "Multiple measures unsupported.");

    public void WriteObservation(string obsConceptValue, params IAnnotation[] annotations) => Require(false, "Measure-less observation unsupported.");

    public void WriteObservation(DateTime obsTime, string obsValue, TimeFormat timeFormat, params IAnnotation[] annotations) => Require(false, "DateTime overload unsupported.");
}


