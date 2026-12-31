// Direct writer callbacks, independent of the SQL fixture and HTTP host.
using System.Net;
using System.Net.Mime;
using System.Reflection;
using System.Xml;
using Apache.Arrow;
using Microsoft.Extensions.Configuration;
using Apache.Arrow.Ipc;
using Estat.Sdmxsource.Extension.Builder;
using Estat.Sdmxsource.Extension.Factory;
using Estat.Sdmxsource.Extension.Manager;
using Estat.Sdmxsource.Extension.Model;
using Nsiws.Arrow;
using Nsiws.Arrow.Core;
using Org.Sdmxsource.Sdmx.Api.Constants;
using Org.Sdmxsource.Sdmx.Api.Manager.Retrieval;
using Org.Sdmxsource.Sdmx.Api.Model.Data;
using Org.Sdmxsource.Sdmx.Api.Model.Data.Query;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.DataStructure;
using Org.Sdmxsource.Sdmx.SdmxObjects.Builder.Common;
using Org.Sdmxsource.Sdmx.SdmxObjects.Model.Mutable.DataStructure;
using Org.Sdmxsource.Sdmx.SdmxObjects.Model.Mutable.MetadataStructure;
using Org.Sdmxsource.Sdmx.Util.Objects.Reference;

const string Flow = "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=LITE_TEST:DF(1.0)";
const string Dsd = "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=LITE_TEST:DSD(1.0)";
byte[] eos = [255, 255, 255, 255, 0, 0, 0, 0];
var flow = Stub<IDataflowObject>(Flow);
var dsd = Stub<IDataStructureObject>(Dsd);
var layout = new Layout(Flow, Dsd, ["REF_AREA", "TIME_PERIOD"], [], [], [], new HashSet<string>(StringComparer.Ordinal) { "REF_AREA" });

static void Check(bool ok, string message)
{
    if (!ok)
        throw new Exception(message);
}
static void Throws<T>(Action action) where T : Exception
{
    try
    { action(); }
    catch (T) { return; }
    throw new Exception("Expected " + typeof(T).Name);
}
static T Stub<T>(string urn) where T : class
{
    var stub = DispatchProxy.Create<T, UrnProxy>();
    ((UrnProxy)(object)stub).Value = new Uri(urn);
    return stub;
}
ArrowWriter Start(MemoryStream stream, Profile profile, bool coded = false)
{
    var books = new Dictionary<string, Codebook>();
    if (coded)
        books["REF_AREA"] = new Codebook(["A"]);
    var writer = new ArrowWriter(stream, new ArrowFormat(profile, layout, books));
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("REF_AREA", "A");
    return writer;
}
bool Ends(byte[] data) => data.AsSpan().EndsWith(eos);

// Exact lexical content including very high precision, exponent and missing
// values, encoded as strings rather than silently rounded to decimal.
using (var stream = new MemoryStream())
{
    var values = new string?[] { "1E-30", "99999999999999999999999999999999.1234567890123", "NaN", "", null };
    using (var writer = Start(stream, Profile.TextDictionaryZstd, true))
    {
        for (int i = 0; i < values.Length; i++)
            writer.WriteObservation($"2020-01-0{i + 1}", values[i]!);
        writer.Close();
        long size = stream.Length;
        writer.Close();
        writer.Dispose();
        Check(stream.Length == size, "Close/Dispose appended data");
    }
    Check(Ends(stream.ToArray()), "Complete stream has no EOS");
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    Check(batch != null && batch.Length == values.Length, "Wrong lexical row count");
    var actual = (StringArray)batch!.Column(2);
    for (int i = 0; i < values.Length; i++)
        Check((actual.IsNull(i) ? null : actual.GetString(i)) == values[i], "Lexical value changed");
    Console.WriteLine("ARROW_WRITER_TEST lexical-roundtrip passed");
}
// Fail after at least one successfully emitted 32,768-row batch, then make
// sure neither a subsequent Close nor Dispose writes a successful EOS.
using (var stream = new MemoryStream())
{
    var writer = Start(stream, Profile.Decimal);
    for (int i = 0; i < 32769; i++)
        writer.WriteObservation(DateOnly.FromDateTime(new DateTime(1900, 1, 1)).AddDays(i).ToString("yyyy-MM-dd"), "1.25");
    Check(stream.Length > 100000, "Expected an already-emitted record batch");
    Throws<NotSupportedException>(() => writer.WriteObservation("1990-01-01", "0.00000000001"));
    long size = stream.Length;
    Throws<NotSupportedException>(() => writer.Close());
    writer.Dispose();
    writer.Dispose();
    Check(stream.Length == size && !Ends(stream.ToArray()) && stream.CanWrite, "Failed stream was completed");
    Console.WriteLine("ARROW_WRITER_TEST late-decimal-failure passed");
}
// Disposing a partially populated writer without Close is not success.
using (var stream = new MemoryStream())
{
    var writer = Start(stream, Profile.Decimal);
    writer.WriteObservation("2020-01-01", "42");
    long size = stream.Length;
    writer.Dispose();
    Check(stream.Length == size && !Ends(stream.ToArray()) && stream.CanWrite, "Abandoned stream was completed");
    Console.WriteLine("ARROW_WRITER_TEST abandoned-stream passed");
}
// Bad dictionary code must be rejected rather than silently converted to null.
using (var stream = new MemoryStream())
{
    var writer = Start(stream, Profile.DictionaryZstd, true);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("REF_AREA", "B");
    writer.WriteObservation("2020-01-01", "4");
    Throws<NotSupportedException>(() => writer.Close());
    long size = stream.Length;
    writer.Dispose();
    Check(stream.Length == size && !Ends(stream.ToArray()), "Unknown code completed stream");
    Console.WriteLine("ARROW_WRITER_TEST unknown-code passed");
}

// The same flattened observations must produce the same IPC bytes when
// sent straight to the shared core or through the NSIWS callback adapter.
using (var adapterStream = new MemoryStream())
using (var coreStream = new MemoryStream())
{
    using (var writer = Start(adapterStream, Profile.Decimal))
    {
        writer.WriteObservation("2020-01", "1.25");
        writer.WriteObservation("2020-02", obsValue: null!);
        writer.Close();
    }
    using (var core = new ArrowEncoder(coreStream, Profile.Decimal, layout, new Dictionary<string, Codebook>()))
    {
        core.Begin();
        core.AppendRow(["A", "2020-01"], core.PrepareMeasure("1.25"), []);
        core.AppendRow(["A", "2020-02"], core.PrepareMeasure(null), []);
        core.Complete();
    }
    Check(adapterStream.ToArray().AsSpan().SequenceEqual(coreStream.ToArray()), "Adapter and shared core output differs");
    Console.WriteLine("ARROW_WRITER_TEST shared-core-byte-parity passed");
}

// Direct flattened slot adapter: checks must still fail closed on callback
// violations, not accidentally reuse values across observations or series.
var scopedLayout = new Layout(Flow, Dsd, ["TIME_PERIOD", "REF_AREA"], ["UNIT"], ["STATUS"],
    ["STATUS", "UNIT"], ["REF_AREA", "UNIT", "STATUS"]);
foreach (string scenario in new[]{"missing-key","duplicate-key","duplicate-series-attribute","wrong-level",
    "duplicate-observation-attribute","late-key","new-series-missing-key"})
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, scopedLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    if (scenario != "missing-key")
        writer.WriteSeriesKeyValue("REF_AREA", "A");
    switch (scenario)
    {
        case "missing-key":
            Throws<NotSupportedException>(() => writer.WriteObservation("2020", "1"));
            break;
        case "duplicate-key":
            Throws<NotSupportedException>(() => writer.WriteSeriesKeyValue("REF_AREA", "B"));
            break;
        case "duplicate-series-attribute":
            writer.WriteAttributeValue("UNIT", "A");
            Throws<NotSupportedException>(() => writer.WriteAttributeValue("UNIT", "A"));
            break;
        case "wrong-level":
            writer.WriteObservation("2020", "1");
            Throws<NotSupportedException>(() => writer.WriteAttributeValue("UNIT", "A"));
            break;
        case "duplicate-observation-attribute":
            writer.WriteObservation("2020", "1");
            writer.WriteAttributeValue("STATUS", "A");
            Throws<NotSupportedException>(() => writer.WriteAttributeValue("STATUS", "A"));
            break;
        case "late-key":
            writer.WriteObservation("2020", "1");
            Throws<NotSupportedException>(() => writer.WriteSeriesKeyValue("REF_AREA", "B"));
            break;
        case "new-series-missing-key":
            writer.WriteObservation("2020", "1");
            writer.StartSeries();
            Throws<NotSupportedException>(() => writer.WriteObservation("2021", "2"));
            break;
    }
    Throws<NotSupportedException>(() => writer.Close());
    Check(!Ends(stream.ToArray()), "Invalid " + scenario + " callback produced successful EOS");
}
Console.WriteLine("ARROW_WRITER_TEST direct-slot callback guards passed");

// Dataset attributes are constants for all rows but may be absent.
var datasetLayout = new Layout(Flow, Dsd, ["TIME_PERIOD", "REF_AREA"], ["SOURCE"], ["UNIT"], ["STATUS"],
    ["STATUS", "SOURCE", "UNIT"], []);
foreach (var profile in Enum.GetValues<Profile>())
{
    foreach (bool includeSource in new[] { true, false })
    {
        using var stream = new MemoryStream();
        using var writer = new ArrowWriter(stream, new ArrowFormat(profile, datasetLayout, new Dictionary<string, Codebook>()));
        writer.StartDataset(flow, dsd, null!);
        if (includeSource) writer.WriteAttributeValue("SOURCE", "published");
        writer.StartSeries();
        writer.WriteSeriesKeyValue("REF_AREA", "A");
        writer.WriteAttributeValue("UNIT", "one");
        writer.WriteObservation("2020", "1");
        writer.WriteAttributeValue("STATUS", "P");
        writer.WriteObservation("2021", "2");
        writer.StartSeries();
        writer.WriteSeriesKeyValue("REF_AREA", "B");
        writer.WriteObservation("2020", "3");
        writer.Close();
        Check(Ends(stream.ToArray()), "Dataset stream has no EOS");
        using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
        using var batch = reader.ReadNextRecordBatch();
        Check(batch != null && batch.Length == 3, "Dataset row count");
        var source = (StringArray)batch!.Column(4);
        var unit = (StringArray)batch.Column(5);
        var status = (StringArray)batch.Column(3);
        for (int i = 0; i < 3; i++)
            Check((source.IsNull(i) ? null : source.GetString(i)) == (includeSource ? "published" : null), "Dataset value did not persist");
        Check(unit.GetString(0) == "one" && unit.GetString(1) == "one" && unit.IsNull(2), "Series attribute leaked");
        Check(status.GetString(0) == "P" && status.IsNull(1) && status.IsNull(2), "Observation attribute leaked");
    }
}
foreach (string scenario in new[] { "before-dataset", "duplicate", "late", "wrong-level" })
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, datasetLayout, new Dictionary<string, Codebook>()));
    if (scenario != "before-dataset") writer.StartDataset(flow, dsd, null!);
    if (scenario == "duplicate") writer.WriteAttributeValue("SOURCE", "published");
    if (scenario == "late") writer.StartSeries();
    Throws<NotSupportedException>(() => writer.WriteAttributeValue(scenario == "wrong-level" ? "UNIT" : "SOURCE", "forbidden"));
    Throws<NotSupportedException>(() => writer.Close());
    Check(!Ends(stream.ToArray()), "Invalid dataset callback completed stream");
}
Console.WriteLine("ARROW_WRITER_TEST dataset-attributes passed");

// Two group types with independent dimensional keys. Verify that missing
// groups stay null, multiple matching groups do not overwrite each other,
// and dataset/series/observation values retain their independent scopes.
var groupLayout = new Layout(Flow, Dsd, ["TIME_PERIOD", "REF_AREA", "INDICATOR"], ["SOURCE"],
    [new GroupLayout("AREA", ["REF_AREA"], ["AREA_STATUS"]),
     new GroupLayout("AREA_INDICATOR", ["REF_AREA", "INDICATOR"], ["DETAIL"]),
     new GroupLayout("DECLARED_ONLY", ["INDICATOR"], [])],
    ["UNIT"], ["STATUS"], ["AREA_STATUS", "DETAIL", "UNIT", "STATUS", "SOURCE"], []);
foreach (var profile in Enum.GetValues<Profile>())
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(profile, groupLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    writer.WriteAttributeValue("SOURCE", "published");
    writer.StartGroup("AREA");
    writer.WriteGroupKeyValue("REF_AREA", "A");
    writer.WriteAttributeValue("AREA_STATUS", "A-status");
    writer.StartGroup("AREA");
    writer.WriteGroupKeyValue("REF_AREA", "B");
    writer.WriteAttributeValue("AREA_STATUS", "B-status");
    writer.StartGroup("AREA_INDICATOR");
    writer.WriteGroupKeyValue("INDICATOR", "X");
    writer.WriteGroupKeyValue("REF_AREA", "A");
    writer.WriteAttributeValue("DETAIL", "AX-detail");
    writer.StartGroup("DECLARED_ONLY");
    writer.WriteGroupKeyValue("INDICATOR", "X");
    foreach (var (area, indicator) in new[] { ("A", "X"), ("B", "X"), ("C", "Y") })
    {
        writer.StartSeries();
        writer.WriteSeriesKeyValue("INDICATOR", indicator);
        writer.WriteSeriesKeyValue("REF_AREA", area);
        if (area == "A") writer.WriteAttributeValue("UNIT", "one");
        writer.WriteObservation("2020", "1");
        if (area == "A") writer.WriteAttributeValue("STATUS", "P");
        writer.WriteObservation("2021", "2");
    }
    writer.Close();
    Check(Ends(stream.ToArray()), "Group stream has no EOS");
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    Check(batch != null && batch.Length == 6, "Group row count");
    var areaStatus = (StringArray)batch!.Column(4);
    var detail = (StringArray)batch.Column(5);
    var unit = (StringArray)batch.Column(6);
    var status = (StringArray)batch.Column(7);
    var source = (StringArray)batch.Column(8);
    string?[] expected = ["A-status", "A-status", "B-status", "B-status", null, null];
    for (int i = 0; i < 6; i++)
    {
        Check((areaStatus.IsNull(i) ? null : areaStatus.GetString(i)) == expected[i], "Wrong group join");
        Check((detail.IsNull(i) ? null : detail.GetString(i)) == (i < 2 ? "AX-detail" : null), "Wrong composite group join");
        Check((unit.IsNull(i) ? null : unit.GetString(i)) == (i < 2 ? "one" : null), "Series leaked");
        Check((status.IsNull(i) ? null : status.GetString(i)) == (i == 0 ? "P" : null), "Observation leaked");
        Check(source.GetString(i) == "published", "Dataset value lost");
    }
}
foreach (string scenario in new[] { "unknown", "late", "incomplete", "duplicate-dimension", "duplicate-group", "wrong-attribute" })
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, groupLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    switch (scenario)
    {
        case "unknown":
            Throws<NotSupportedException>(() => writer.StartGroup("MISSING"));
            break;
        case "late":
            writer.StartSeries();
            Throws<NotSupportedException>(() => writer.StartGroup("AREA"));
            break;
        case "incomplete":
            writer.StartGroup("AREA_INDICATOR");
            writer.WriteGroupKeyValue("REF_AREA", "A");
            Throws<NotSupportedException>(() => writer.StartSeries());
            break;
        case "duplicate-dimension":
            writer.StartGroup("AREA");
            writer.WriteGroupKeyValue("REF_AREA", "A");
            Throws<NotSupportedException>(() => writer.WriteGroupKeyValue("REF_AREA", "A"));
            break;
        case "duplicate-group":
            writer.StartGroup("AREA");
            writer.WriteGroupKeyValue("REF_AREA", "A");
            writer.StartGroup("AREA");
            writer.WriteGroupKeyValue("REF_AREA", "A");
            Throws<NotSupportedException>(() => writer.StartSeries());
            break;
        case "wrong-attribute":
            writer.StartGroup("AREA");
            Throws<NotSupportedException>(() => writer.WriteAttributeValue("DETAIL", "no"));
            break;
    }
    Throws<NotSupportedException>(() => writer.Close());
    Check(!Ends(stream.ToArray()), "Invalid group callback completed stream");
}
Console.WriteLine("ARROW_WRITER_TEST group-attributes passed");

// No time dimension: the host names the observation concept explicitly.
// Series callbacks may arrive in any DSD order; all other dimensions
// must be present exactly once. The previous row cannot fill a missing key.
var flatLayout = new Layout(Flow, Dsd, ["REF_AREA", "REF_DATE", "INDICATOR"],
    [], [], [], ["STATUS"], ["STATUS"], ["REF_AREA"], "AllDimensions");
foreach (var profile in Enum.GetValues<Profile>())
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(profile, flatLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    foreach (var area in new[] { "A", "B" })
    {
        writer.StartSeries();
        writer.WriteSeriesKeyValue("INDICATOR", "I");
        writer.WriteSeriesKeyValue("REF_AREA", area);
        writer.WriteObservation("REF_DATE", "2020", "1.25");
        if (area == "A") writer.WriteAttributeValue("STATUS", "P");
        writer.WriteObservation("REF_DATE", "2021", "2");
    }
    writer.Close();
    Check(Ends(stream.ToArray()), "Flat stream missing EOS");
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    Check(batch != null && batch.Length == 4, "Unexpected flat row count");
    var areas = (StringArray)batch!.Column(0);
    var dates = (StringArray)batch.Column(1);
    var indications = (StringArray)batch.Column(2);
    var status = (StringArray)batch.Column(4);
    for (int i = 0; i < 4; i++)
    {
        Check(areas.GetString(i) == (i < 2 ? "A" : "B"), "Flat series key changed");
        Check(dates.GetString(i) == (i % 2 == 0 ? "2020" : "2021"), "Flat observation key changed");
        Check(indications.GetString(i) == "I", "Flat dimension changed");
        Check((status.IsNull(i) ? null : status.GetString(i)) == (i == 0 ? "P" : null), "Flat attribute leaked");
    }
}
foreach (string scenario in new[] { "missing", "unknown", "duplicate-observation-key", "implicit", "changed-concept" })
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, flatLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("REF_AREA", "A");
    if (scenario != "missing") writer.WriteSeriesKeyValue("INDICATOR", "I");
    switch (scenario)
    {
        case "missing":
            Throws<NotSupportedException>(() => writer.WriteObservation("REF_DATE", "2020", "1"));
            break;
        case "unknown":
            Throws<NotSupportedException>(() => writer.WriteObservation("UNKNOWN", "2020", "1"));
            break;
        case "duplicate-observation-key":
            Throws<NotSupportedException>(() => writer.WriteObservation("REF_AREA", "A", "1"));
            break;
        case "implicit":
            Throws<NotSupportedException>(() => writer.WriteObservation("2020", "1"));
            break;
        case "changed-concept":
            writer.WriteObservation("REF_DATE", "2020", "1");
            Throws<NotSupportedException>(() => writer.WriteObservation("REF_AREA", "B", "2"));
            break;
    }
    Throws<NotSupportedException>(() => writer.Close());
    Check(!Ends(stream.ToArray()), "Invalid flat callback produced EOS");
}
Console.WriteLine("ARROW_WRITER_TEST no-time-flat passed");

// Without a time dimension the host sends an attribute of some dimensions after
// every observation. A database null in the measure arrives as an empty text.
var flatSeriesLayout = new Layout(Flow, Dsd, ["REF_AREA", "REF_DATE"], [], [], ["UNIT_MULT"], ["STATUS"], ["UNIT_MULT", "STATUS"], [], "AllDimensions");
foreach (var profile in Enum.GetValues<Profile>())
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(profile, flatSeriesLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("REF_AREA", "A");
    writer.WriteObservation("REF_DATE", "2020", "1.25");
    writer.WriteAttributeValue("UNIT_MULT", "3");
    writer.WriteAttributeValue("STATUS", "P");
    writer.WriteObservation("REF_DATE", "2021", "");
    writer.WriteAttributeValue("UNIT_MULT", "6");
    writer.Close();
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    var multiplier = (StringArray)batch!.Column(3);
    var status = (StringArray)batch.Column(4);
    Check(batch.Length == 2 && multiplier.GetString(0) == "3" && multiplier.GetString(1) == "6" &&
        status.GetString(0) == "P" && status.IsNull(1), "Flat attribute of some dimensions");
    Check(Profiles.IsText(profile) ? ((StringArray)batch.Column(2)).GetString(1) == "" : batch.Column(2).IsNull(1), "Database null");
}
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, flatSeriesLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    Throws<NotSupportedException>(() => writer.WriteAttributeValue("UNIT_MULT", "3"));
    try { writer.Close(); Check(false, "Refused stream was closed"); }
    catch (NotSupportedException e) { Check(e.Message.EndsWith("First refusal: Attribute is not declared at this level."), "The reason is lost"); }
}
Console.WriteLine("ARROW_WRITER_TEST no-time-attributes-and-database-null passed");

// A named observation axis other than time: TIME_PERIOD belongs to the
// series key, and the implicit observation callback fills REF_AREA.
var regroupedLayout = new Layout(Flow, Dsd, ["REF_AREA", "TIME_PERIOD", "INDICATOR"],
    [], [], [], ["STATUS"], ["STATUS"], ["REF_AREA"], "REF_AREA");
foreach (var profile in Enum.GetValues<Profile>())
{
    using var stream = new MemoryStream();
    using var writer = new ArrowWriter(stream, new ArrowFormat(profile, regroupedLayout, new Dictionary<string, Codebook>()));
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("TIME_PERIOD", "2020");
    writer.WriteSeriesKeyValue("INDICATOR", "I");
    writer.WriteObservation("A", "1");
    writer.WriteAttributeValue("STATUS", "P");
    writer.WriteObservation("B", "2");
    writer.Close();
    Check(Ends(stream.ToArray()), "Regrouped stream missing EOS");
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new Apache.Arrow.Compression.CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    Check(batch != null && batch.Length == 2, "Regrouped row count");
    var areas = (StringArray)batch!.Column(0);
    var times = (StringArray)batch.Column(1);
    var status = (StringArray)batch.Column(4);
    Check(areas.GetString(0) == "A" && areas.GetString(1) == "B", "Regrouped observation dimension");
    Check(times.GetString(0) == "2020" && times.GetString(1) == "2020", "Regrouped time dimension");
    Check(status.GetString(0) == "P" && status.IsNull(1), "Regrouped attribute leaked");
}
using (var stream = new MemoryStream())
using (var writer = new ArrowWriter(stream, new ArrowFormat(Profile.Text, regroupedLayout, new Dictionary<string, Codebook>())))
{
    writer.StartDataset(flow, dsd, null!);
    writer.StartSeries();
    writer.WriteSeriesKeyValue("TIME_PERIOD", "2020");
    writer.WriteSeriesKeyValue("INDICATOR", "I");
    Throws<NotSupportedException>(() => writer.WriteObservation("TIME_PERIOD", "2020", "1"));
    Throws<NotSupportedException>(() => writer.Close());
    Check(!Ends(stream.ToArray()), "Wrong regrouped axis produced EOS");
}
Console.WriteLine("ARROW_WRITER_TEST regrouped-axis passed");

// v1 is explicitly restricted to already-public deployments. Missing,
// contradictory or malformed controls and any prior bypass flag must fail closed.
{
    static HostSettings Settings(Dictionary<string, string?> json, Dictionary<string, string>? app = null) =>
        new(new ConfigurationBuilder().AddInMemoryCollection(json).Build(),
            app ?? new Dictionary<string, string>(), null);
    var openJson = new Dictionary<string, string?> { ["authorization:enabled"] = "false", [HostAccessPolicy.PublicDataOnlyKey] = "true" };
    var openApp = new Dictionary<string, string> { ["estat.sri.ws.policymodule"] = "false", ["estat.nsi.ws.config.auth"] = "true" };
    Check(HostAccessPolicy.Evaluate(Settings(openJson, openApp)) == new HostAccessDecision(true, "confirmed-public-data-only"), "Explicit public-only host must offer Arrow");
    Check(!HostAccessPolicy.Evaluate(Settings(new(), openApp)).ArrowAllowed, "Missing authorization flag must hide Arrow");
    Check(!HostAccessPolicy.Evaluate(Settings(openJson)).ArrowAllowed, "Missing policy flag must hide Arrow");
    Check(!HostAccessPolicy.Evaluate(Settings(new() { ["authorization:enabled"] = "false" }, openApp)).ArrowAllowed, "Missing public confirmation must hide Arrow");
    Check(!HostAccessPolicy.Evaluate(Settings(new() { ["authorization:enabled"] = "false", [HostAccessPolicy.PublicDataOnlyKey] = "false" }, openApp)).ArrowAllowed, "Unconfirmed host must hide Arrow");
    foreach (var value in new[] { "true", "yes", "" })
    {
        Check(!HostAccessPolicy.Evaluate(Settings(new() { ["authorization:enabled"] = value, [HostAccessPolicy.PublicDataOnlyKey] = "true", ["arrowExtension:allowWithAccessControl"] = "true" }, openApp)).ArrowAllowed, "Active or invalid authorization must never be overridden");
        Check(!HostAccessPolicy.Evaluate(Settings(openJson, new() { ["estat.sri.ws.policymodule"] = value })).ArrowAllowed, "Active or invalid policy must hide Arrow");
    }
    var both = HostAccessPolicy.Evaluate(Settings(new() { ["authorization:enabled"] = "true", [HostAccessPolicy.PublicDataOnlyKey] = "true", ["arrowExtension:allowWithAccessControl"] = "true" }, new() { ["estat.sri.ws.policymodule"] = "true" }));
    Check(both == new HostAccessDecision(false, "rule-authorization+policy-module"), "Both controls, no opt-in bypass");
    var broken = HostAccessPolicy.Evaluate(new HostSettings(new ConfigurationBuilder().Build(), new Dictionary<string, string>(), "IOException"));
    Check(!broken.ArrowAllowed && broken.Reason == "host-settings-unreadable:IOException", "Unreadable settings must hide Arrow");
    // What the host was started with counts, not only what the files say by now.
    var changed = new HostAccessDecision(false, "host-settings-unreadable:changed-since-start-restart-host");
    IConfiguration Started(Dictionary<string, string?> json) => new ConfigurationBuilder().AddInMemoryCollection(json).Build();
    HostAccessDecision Now(Dictionary<string, string?> started, string? policy) => HostAccessPolicy.Evaluate(Settings(openJson, openApp).InUse(Started(started), policy));
    Check(Now(openJson, "false").ArrowAllowed, "The same settings in the files and in the host");
    foreach (var policy in new[] { "true", null })
        Check(Now(openJson, policy) == changed, "A policy module that still runs must hide Arrow");
    Check(Now(new(openJson) { ["authorization:enabled"] = "true" }, "false") == changed, "Rule authorization that still runs must hide Arrow");
    Check(Now(new() { ["authorization:enabled"] = "false" }, "false") == changed, "A confirmation written after the start needs a restart");
    var reloaded = Directory.CreateTempSubdirectory("arrow-policy-");
    try
    {
        File.WriteAllText(Path.Combine(reloaded.FullName, "appsettings.json"), """{"authorization":{"enabled":"false"},"arrowExtension":{"publicDataOnly":"true"}}""");
        IConfiguration From(bool reload) => new ConfigurationBuilder().AddJsonFile(Path.Combine(reloaded.FullName, "appsettings.json"), false, reload).Build();
        HostAccessDecision With(IConfiguration running) => HostAccessPolicy.Evaluate(Settings(openJson, openApp).InUse(running, "false"));
        Check(With(From(false)).ArrowAllowed, "A file read once");
        Check(With(From(true)) == new HostAccessDecision(false, "host-settings-unreadable:authorization-enabled-in-reloaded-file"), "A reloaded file does not tell how the host was started");
    }
    finally { reloaded.Delete(true); }
    Console.WriteLine("ARROW_WRITER_TEST public-only-access-policy passed");
}
{
    var root = Directory.CreateTempSubdirectory("arrow-host-");
    try
    {
        var config = Directory.CreateDirectory(Path.Combine(root.FullName, "config"));
        var auth = Path.Combine(config.FullName, "authorization.sdmxri.json");
        File.WriteAllText(auth, """{"authorization":{"enabled":true},"arrowExtension":{"publicDataOnly":true}}""");
        var external = Path.Combine(config.FullName, "extra.xml");
        File.WriteAllText(external, """<appSettings><add key="estat.sri.ws.policymodule" value="true"/></appSettings>""");
        var app = Path.Combine(config.FullName, "app.config");
        File.WriteAllText(app, """<configuration><appSettings file="extra.xml"><add key="estat.sri.ws.policymodule" value="false"/><add key="gone" value="1"/><remove key="gone"/></appSettings></configuration>""");
        var loaded = HostSettings.Load(root.FullName, app, [], "Production");
        Check(loaded.LoadError == null && loaded.AppSettings["estat.sri.ws.policymodule"] == "true" && !loaded.AppSettings.ContainsKey("gone"), "External appSettings must merge");
        Check(HostAccessPolicy.Evaluate(loaded).Reason == "rule-authorization+policy-module", "Both host controls must be found");
        File.Delete(external);
        Check(!HostAccessPolicy.Evaluate(HostSettings.Load(root.FullName, app, [], "Production")).ArrowAllowed, "Missing external appSettings must hide Arrow");
        File.WriteAllText(external, """<appSettings><add key="estat.sri.ws.policymodule" value="false"/></appSettings>""");
        File.WriteAllText(app, """<configuration><appSettings configSource="extra.xml"/></configuration>""");
        Check(HostSettings.ReadAppSettings(app)["estat.sri.ws.policymodule"] == "false", "configSource must replace section");
        var prior = Environment.GetEnvironmentVariable("authorization__enabled");
        Environment.SetEnvironmentVariable("authorization__enabled", "false");
        try
        {
            Check(HostAccessPolicy.Evaluate(HostSettings.Load(root.FullName, app, [], "Production")).ArrowAllowed, "Explicit effective disabled rules and policy");
            File.WriteAllText(Path.Combine(config.FullName, "broken.json"), "{");
            Check(!HostAccessPolicy.Evaluate(HostSettings.Load(root.FullName, app, [], "Production")).ArrowAllowed, "Malformed JSON must hide Arrow");
            Check(!HostAccessPolicy.Evaluate(HostSettings.Load(root.FullName, null, [], "Production")).ArrowAllowed, "Missing appSettings must hide Arrow");
        }
        finally { Environment.SetEnvironmentVariable("authorization__enabled", prior); }
    }
    finally { root.Delete(recursive: true); }
    Console.WriteLine("ARROW_WRITER_TEST access-policy-host-sources passed");
}
{
    var hidden = new ArrowFormatFactory(() => new HostAccessDecision(false, "rule-authorization"));
    Check(!hidden.GetAvailableDataFormats().Any(), "Hidden Arrow must not be advertised");
    var getFormats = typeof(ArrowFormatFactory).GetMethod(nameof(ArrowFormatFactory.GetDataFormats))!;
    var request = DispatchProxy.Create(getFormats.GetParameters()[0].ParameterType, typeof(ThrowingProxy));
    Check(!((IEnumerable<object>)getFormats.Invoke(hidden, [request])!).Any(), "Hidden Arrow must not touch the request");
    Check(new ArrowFormatFactory(() => new HostAccessDecision(true, "confirmed-public-data-only")).GetAvailableDataFormats().Count() == Enum.GetValues<Profile>().Length,
        "Confirmed public host must advertise every profile");
    Console.WriteLine("ARROW_WRITER_TEST access-policy-factory passed");
}
{
    // Negotiation through the host's own resolver. It keeps the first of equal
    // matches, and before that it exchanges the first format of all with its
    // default. The order of the plug-ins is the order the file system lists the
    // DLLs in, so the answer must be the same wherever Arrow stands.
    const string arrow = Profiles.MediaType;
    var dataStructure = NegotiationStructure();
    var dataflow = new DataflowMutableCore { AgencyId = "LITE_TEST", Id = "DF", Version = "1.0", DataStructureRef = dataStructure.AsReference };
    dataflow.AddName("en", "Fictional");
    var query = DispatchProxy.Create<IDataQuery, QueryProxy>();
    ((QueryProxy)(object)query).Dataflow = dataflow.ImmutableInstance;
    ((QueryProxy)(object)query).DataStructure = dataStructure;
    var arrowFormats = new ArrowFormatFactory(() => new HostAccessDecision(true, "confirmed-public-data-only"));
    IDataWriterPluginContract stockXml = new FixedFormats("application/vnd.sdmx.genericdata+xml;version=2.1");
    IDataWriterPluginContract stockJson = new FixedFormats("application/vnd.sdmx.data+json;version=1.0", "application/vnd.sdmx.data+json;version=2.0");
    IDataWriterPluginContract[][] orders =
    [
        [arrowFormats, stockXml, stockJson], [stockXml, stockJson, arrowFormats],
        [stockJson, arrowFormats, stockXml], [stockXml, arrowFormats, stockJson],
    ];
    (string Accept, string Expected)[] cases =
    [
        (arrow, arrow),
        (arrow + ";profile=none", arrow),
        (arrow + ", application/vnd.sdmx.data+json;version=2.0;q=0.5", arrow),
        (arrow + ";q=0.5, " + arrow + ";profile=sdmx-dict-zstd", arrow + ";profile=sdmx-dict-zstd"),
        (arrow + ", " + arrow + ";profile=sdmx-zstd;q=0.5", arrow),
        .. Enum.GetValues<Profile>().Select(p => (Profiles.Mime(p), Profiles.Mime(p))),
        ("application/vnd.sdmx.data+json;version=2.0", "application/vnd.sdmx.data+json;version=2.0"),
    ];
    foreach (var version in new[] { RestApiVersion.V1, RestApiVersion.V2 })
    {
        for (int order = 0; order < orders.Length; order++)
        {
            var resolver = new FormatResolverManager([], orders[order], new SortedAcceptHeadersBuilder());
            string Negotiate(string accept) => resolver.GetDataFormat(new WebHeaderCollection { { HttpRequestHeader.Accept, accept } },
                DispatchProxy.Create<ISdmxObjectRetrievalManager, CodelistProxy>(), query, version).ResponseContentHeader.MediaType.ToString().Replace("; ", ";");
            foreach (var (accept, expected) in cases)
            {
                var actual = Negotiate(accept);
                Check(actual == expected, $"REST {version}, plug-in order {order}: Accept '{accept}' was answered with '{actual}'");
            }
            var any = Negotiate("*/*");
            Check(!any.StartsWith(arrow, StringComparison.Ordinal), $"REST {version}, plug-in order {order}: Arrow must stay opt-in, not '{any}'");
        }
    }
    Console.WriteLine("ARROW_WRITER_TEST negotiation-independent-of-plugin-order passed");
}

static IDataStructureObject NegotiationStructure()
{
    var concept = new StructureReferenceImpl("LITE_TEST", "CS", "1.0", SdmxStructureEnumType.Concept, "C");
    var result = new DataStructureMutableCore { AgencyId = "LITE_TEST", Id = "DSD", Version = "1.0" };
    result.AddName("en", "Fictional");
    result.AddDimension(new DimensionMutableCore { Id = "REF_AREA", ConceptRef = concept });
    result.AddDimension(new DimensionMutableCore { Id = "TIME_PERIOD", ConceptRef = concept, TimeDimension = true });
    result.AddPrimaryMeasure(concept);
    var status = new AttributeMutableCore { Id = "OBS_STATUS", ConceptRef = concept, AttachmentLevel = AttributeAttachmentLevel.Observation, Usage = UsageType.Optional, PrimaryMeasureReference = "OBS_VALUE" };
    result.AddAttribute(status);
    return result.ImmutableInstance;
}

public class UrnProxy : DispatchProxy
{
    public Uri Value { get; set; } = null!;
    protected override object? Invoke(MethodInfo? method, object?[]? args) =>
        method?.Name == "get_Urn" ? Value : throw new NotSupportedException(method?.Name);
}

public class ThrowingProxy : DispatchProxy
{
    protected override object? Invoke(MethodInfo? method, object?[]? args) => throw new NotSupportedException(method?.Name);
}



/// <summary>A data query of which negotiation reads the structure and nothing else.</summary>
public class QueryProxy : DispatchProxy
{
    public IDataflowObject Dataflow { get; set; } = null!;
    public IDataStructureObject DataStructure { get; set; } = null!;
    protected override object? Invoke(MethodInfo? method, object?[]? args) => method?.Name switch
    {
        "get_Dataflow" => Dataflow,
        "get_DataStructure" => DataStructure,
        "get_IncludeHistory" => false,
        "get_AsOfDate" or "get_DimensionAtObservation" => null,
        _ => throw new NotSupportedException(method?.Name),
    };
}

/// <summary>The fixture has no coded component, so no codelist may be asked for.</summary>
public class CodelistProxy : ThrowingProxy;

/// <summary>Stands for a stock plug-in: offers the given media types.</summary>
public sealed class FixedFormats(params string[] mediaTypes) : IDataWriterPluginContract
{
    public IEnumerable<string> GetAvailableDataFormats() => mediaTypes;
    public IEnumerable<IRestResponse<IDataFormat>> GetDataFormats(IRestDataRequest request) => mediaTypes.Select(type =>
        new RestResponse<IDataFormat>(new Lazy<IDataFormat>(() => new ArrowFormat(Profile.Decimal, new Layout("f", "d", ["A", "TIME_PERIOD"], [], [], [], new HashSet<string>()), new Dictionary<string, Codebook>())),
            new ResponseContentHeader(new ContentType(type), new Lazy<string>(() => null!))));
    public IDataFormat GetDataFormat(ISoapRequest<DataType> request, XmlWriter writer) => null!;
}
