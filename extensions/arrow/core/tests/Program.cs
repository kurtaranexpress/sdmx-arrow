// Core-only consumer: no host callback interfaces, database, or HTTP server.
using Apache.Arrow;
using Apache.Arrow.Ipc;
using Apache.Arrow.Compression;
using Nsiws.Arrow.Core;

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
byte[] eos = [255, 255, 255, 255, 0, 0, 0, 0];
var references = typeof(ArrowEncoder).Assembly.GetReferencedAssemblies();
Check(!references.Any(r => r.Name!.StartsWith("Estat.", StringComparison.OrdinalIgnoreCase) ||
    r.Name.StartsWith("Org.Sdmxsource", StringComparison.OrdinalIgnoreCase) ||
    r.Name.StartsWith("NSIWebService", StringComparison.OrdinalIgnoreCase) ||
    r.Name == "Nsiws.Arrow"), "Host dependency leaked into core");
const string flow = "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=LITE_TEST:DF(1.0)";
const string dsd = "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=LITE_TEST:DSD(1.0)";
var dims = new[] { "REF_AREA", "TIME_PERIOD" };
var layout = new Layout(flow, dsd, dims, [], ["OBS_STATUS", "NOTE"], ["OBS_STATUS", "NOTE"], ["REF_AREA", "OBS_STATUS"]);
dims[0] = "MUTATED";
Check(layout.Dimensions[0] == "REF_AREA", "Layout retained caller-owned array");
var codes = new[] { "A", "B" };
var books = new Dictionary<string, Codebook>
{
    ["REF_AREA"] = new(codes),
    ["OBS_STATUS"] = new(["A", "E"])
};
codes[0] = "MUTATED";
using (var stream = new MemoryStream())
{
    using (var encoder = new ArrowEncoder(stream, Profile.DictionaryZstd, layout, books))
    {
        encoder.Begin();
        // Cross one batch boundary with reusable caller buffers.
        string?[] row = ["A", "2020-01"], attrs = ["A", null];
        for (int i = 0; i < ArrowEncoder.BatchSize; i++)
            encoder.AppendRow(row, encoder.PrepareMeasure("1.25"), attrs);
        row[0] = "B";
        row[1] = "2020-02";
        attrs[0] = "";
        attrs[1] = "";
        encoder.AppendRow(row, encoder.PrepareMeasure(null), attrs);
        encoder.Complete();
        Check(encoder.Rows == ArrowEncoder.BatchSize + 1 && encoder.Batches == 2, "Wrong core counters");
        long size = stream.Length;
        encoder.Complete();
        encoder.Dispose();
        Check(stream.Length == size && stream.CanWrite, "Core closed or modified caller transport");
    }
    Check(stream.ToArray().AsSpan().EndsWith(eos), "Missing success EOS");
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new CompressionCodecFactory());
    using var first = reader.ReadNextRecordBatch();
    Check(first != null && first.Length == ArrowEncoder.BatchSize, "Wrong first batch");
    var area = (DictionaryArray)first!.Column(0);
    Check(((StringArray)area.Dictionary).GetString(0) == "A", "Dictionary mutated");
    Check(((Decimal128Array)first.Column(2)).GetValue(0) == 1.25m, "Numeric value changed");
    Check(first.Column(4).IsNull(0), "Missing note not null");
    using var last = reader.ReadNextRecordBatch();
    Check(last != null && last.Length == 1, "Wrong final batch");
    Check(last!.Column(2).IsNull(0) && last.Column(3).IsNull(0), "Missing measure/attribute not null");
    Check(((StringArray)last.Column(4)).GetString(0) == "", "Empty free text lost");
    Check(reader.ReadNextRecordBatch() == null, "Unexpected batch");
}
using (var stream = new MemoryStream())
{
    var encoder = new ArrowEncoder(stream, Profile.Decimal, layout, new Dictionary<string, Codebook>());
    encoder.Begin();
    encoder.AppendRow(["A", "2020-01"], encoder.PrepareMeasure("1"), [null, null]);
    Throws<NotSupportedException>(() => encoder.PrepareMeasure("0.00000000001"));
    long size = stream.Length;
    Throws<NotSupportedException>(() => encoder.Complete());
    encoder.Dispose();
    Check(stream.Length == size && !stream.ToArray().AsSpan().EndsWith(eos) && stream.CanWrite,
          "Core falsely completed an aborted stream");
}
// Zeros written beyond the tenth decimal do not change a number: a column
// decimal(38,12) publishes 1.500000000000, which decimal(28,10) holds exactly.
{
    (string Written, decimal Number)[] values = [("1.500000000000", 1.5m), ("0.00000000010", 0.0000000001m), ("-2.00000000000", -2m),
        ("123456789012345678.1234567891000000000000", 123456789012345678.1234567891m), ("0." + new string('0', 40), 0m), ("7", 7m)];
    using var stream = new MemoryStream();
    using (var encoder = new ArrowEncoder(stream, Profile.Decimal, layout, new Dictionary<string, Codebook>()))
    {
        encoder.Begin();
        foreach (var (written, _) in values)
            encoder.AppendRow(["A", "2020-01"], encoder.PrepareMeasure(written), [null, null]);
        encoder.Complete();
    }
    using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new CompressionCodecFactory());
    using var batch = reader.ReadNextRecordBatch();
    for (int i = 0; i < values.Length; i++)
        Check(((Decimal128Array)batch!.Column(2)).GetValue(i) == values[i].Number, $"Decimal value changed: {values[i].Written}");
}
Console.WriteLine("ARROW_CORE_TEST zeros beyond the scale passed");
Console.WriteLine("ARROW_CORE_TEST independent dependency, immutable layout, roundtrip, batch boundary, abort passed");

// ---- Float64 profiles: hosts that store the measure as a double ----
// Synthetic values in the shape such hosts write: 15 significant digits,
// exponent notation, NaN. Each must come back as the same decimal number.
{
    string[] exact = ["12.3456789012345", "1.23456789012345", "0.000123456789012345", "1E-05", "-2.5e+20",
                      "123456789012345", "0", "-0", "7", "0.1", "100.50", "NaN"];
    string[] refused = ["0.12345678901234567", "0.30000000000000001", "9007199254740993", "Infinity", "-Infinity", "1e400", "", ".", "1,5", "0x10", " 1"];
    foreach (var profile in new[] { Profile.Float64, Profile.Float64DictionaryZstd })
    {
        using var stream = new MemoryStream();
        using (var encoder = new ArrowEncoder(stream, profile, layout, Profiles.UsesDictionary(profile) ? books : new Dictionary<string, Codebook>()))
        {
            encoder.Begin();
            foreach (var v in exact)
                encoder.AppendRow(["A", "2020-01"], encoder.PrepareMeasure(v), ["A", null]);
            encoder.AppendRow(["B", "2020-02"], encoder.PrepareMeasure(null), [null, null]);
            encoder.Complete();
        }
        using var reader = new ArrowStreamReader(stream.ToArray().AsMemory(), new CompressionCodecFactory());
        Check(reader.Schema.GetFieldByName("OBS_VALUE").DataType is Apache.Arrow.Types.DoubleType, "Float64 schema");
        Check(reader.Schema.Metadata["sdmx.arrow.profile"] == profile.ToString(), "Float64 profile metadata");
        using var batch = reader.ReadNextRecordBatch();
        var values = (DoubleArray)batch!.Column(2);
        for (int i = 0; i < exact.Length; i++)
        {
            double d = values.GetValue(i)!.Value;
            bool same = exact[i] == "NaN" ? double.IsNaN(d)
                : decimal.Parse(d.ToString("R", System.Globalization.CultureInfo.InvariantCulture), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture)
                  == decimal.Parse(exact[i], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture);
            Check(same, $"Float64 value changed: {exact[i]}");
        }
        Check(values.IsNull(exact.Length), "Float64 missing value not null");
    }
    foreach (var v in refused)
    {
        using var stream = new MemoryStream();
        var encoder = new ArrowEncoder(stream, Profile.Float64, layout, new Dictionary<string, Codebook>());
        encoder.Begin();
        Throws<NotSupportedException>(() => encoder.PrepareMeasure(v));
        Throws<NotSupportedException>(() => encoder.Complete());
        encoder.Dispose();
        Check(!stream.ToArray().AsSpan().EndsWith(eos), $"Refused float64 value completed the stream: {v}");
    }
    // The decimal profiles keep their contract: 15-digit doubles are refused there.
    {
        using var stream = new MemoryStream();
        var encoder = new ArrowEncoder(stream, Profile.Decimal, layout, new Dictionary<string, Codebook>());
        encoder.Begin();
        Throws<NotSupportedException>(() => encoder.PrepareMeasure("12.3456789012345"));
        encoder.Dispose();
    }
    Check(Profiles.Mime(Profile.Float64).EndsWith(";profile=sdmx-float64") &&
          Profiles.Mime(Profile.Float64DictionaryZstd).EndsWith(";profile=sdmx-float64-dict-zstd") &&
          Profiles.Mime(Profile.Float64WideDictionaryZstd).EndsWith(";profile=sdmx-float64-wide-dict-zstd") &&
          Profiles.UsesWideDictionary(Profile.Float64WideDictionaryZstd) && !Profiles.UsesDictionary(Profile.Float64) &&
          Profiles.UsesZstd(Profile.Float64DictionaryZstd) && !Profiles.UsesZstd(Profile.Float64), "Float64 profile capabilities");
    Check((int)Profile.TextWideDictionaryZstd == 6 && (int)Profile.Float64 == 7, "Profile ordinals moved");
}
Console.WriteLine("ARROW_CORE_TEST float64 exact values, NaN, null, refusals, decimal contract kept passed");

// ---- Wide dictionary policy (v2, separately negotiated profiles) ----
static string[] CodeList(int n)=>Enumerable.Range(0,n).Select(i=>"C"+i.ToString("D7")).Order(StringComparer.Ordinal).ToArray();
string? wideOut=Environment.GetEnvironmentVariable("ARROW_WIDE_OUT");
if(wideOut!=null) Directory.CreateDirectory(wideOut);

// Cardinality boundaries choose the documented index width.
foreach(var (n,width) in new[]{(1,DictionaryIndexWidth.Int8),(128,DictionaryIndexWidth.Int8),(129,DictionaryIndexWidth.Int16),
                               (32768,DictionaryIndexWidth.Int16),(32769,DictionaryIndexWidth.Int32)})
{
    var wideCodes=CodeList(n);
    var book=Codebook.ForWideProfile(wideCodes);
    Check(book.IsWide && book.Width==width && book.Count==n,$"Wrong width for {n} codes");
    var wideLayout=new Layout(flow,dsd,["REF_AREA","TIME_PERIOD"],["UNIT"],["OBS_STATUS"],["OBS_STATUS","UNIT"],["REF_AREA","OBS_STATUS"]);
    var wideBooks=new Dictionary<string,Codebook>{["REF_AREA"]=book,["OBS_STATUS"]=Codebook.ForWideProfile(["A","E"])};
    using var stream=new MemoryStream();
    // First, last and middle codes, across a batch boundary; null and empty coded attributes.
    var sample=new[]{wideCodes[0],wideCodes[^1],wideCodes[n/2]};
    using(var encoder=new ArrowEncoder(stream,Profile.WideDictionaryZstd,wideLayout,wideBooks))
    {
        encoder.Begin();
        for(int i=0;i<ArrowEncoder.BatchSize+2;i++)
            encoder.AppendRow([sample[i%3],"2020-01"],encoder.PrepareMeasure(i%5==0?null:"1.5"),[i%4==0?null:i%4==1?"":"E","kg"]);
        encoder.Complete();
        Check(encoder.Batches==2,"Wide batches");
    }
    var bytes=stream.ToArray();
    Check(bytes.AsSpan().EndsWith(eos),"Wide stream missing EOS");
    if(wideOut!=null) File.WriteAllBytes(Path.Combine(wideOut,$"wide-{n}.arrows"),bytes);
    using var reader=new ArrowStreamReader(bytes.AsMemory(),new CompressionCodecFactory());
    Check(reader.Schema.Metadata["sdmx.arrow.profile"]=="WideDictionaryZstd" &&
          reader.Schema.Metadata["sdmx.arrow.dictionary_policy"]=="wide-v2","Wide metadata");
    int seen=0;
    // The reader shares one dictionary across batches: keep every batch alive
    // until the whole readback is done, then dispose them together.
    var readBatches=new List<RecordBatch>();
    while(reader.ReadNextRecordBatch() is { } next) readBatches.Add(next);
    foreach(var batch in readBatches)
    {
        {
            var area=(DictionaryArray)batch.Column(0);
            var expectedIndex=width switch { DictionaryIndexWidth.Int8=>typeof(Int8Array), DictionaryIndexWidth.Int16=>typeof(Int16Array), _=>typeof(Int32Array) };
            Check(area.Indices.GetType()==expectedIndex,$"Index array type for {n}");
            var dict=(StringArray)area.Dictionary;
            Check(dict.Length==n && dict.GetString(0)==wideCodes[0] && dict.GetString(n-1)==wideCodes[^1],"Complete ordinal dictionary");
            var status=(DictionaryArray)batch.Column(3);
            for(int r=0;r<batch.Length;r++,seen++)
            {
                long idx=area.Indices switch { Int8Array a=>a.GetValue(r)!.Value, Int16Array a=>a.GetValue(r)!.Value, Int32Array a=>a.GetValue(r)!.Value, _=>-1 };
                Check(dict.GetString((int)idx)==sample[seen%3],"Wide code roundtrip");
                bool nullStatus=seen%4 is 0 or 1; // null and empty coded attribute both become null
                Check(status.IsNull(r)==nullStatus,"Coded attribute null semantics");
                Check(((StringArray)batch.Column(4)).GetString(r)=="kg","Plain UTF-8 attribute");
                Check(batch.Column(2).IsNull(r)==(seen%5==0),"Measure null");
            }
        }
    }
    foreach(var batch in readBatches) batch.Dispose();
    Check(seen==ArrowEncoder.BatchSize+2,"Wide row count");
}
Console.WriteLine("ARROW_CORE_TEST wide widths 1/128/129/32768/32769, roundtrip, nulls, batches passed");

// Budget, invalid codelists and fail-closed unknown codes.
Throws<NotSupportedException>(()=>Codebook.ForWideProfile([]));
Throws<NotSupportedException>(()=>Codebook.ForWideProfile(CodeList(Codebook.MaxWideCodes+1)));
Check(Codebook.ForWideProfile(CodeList(Codebook.MaxWideCodes)).Width==DictionaryIndexWidth.Int32,"Budget edge");
Throws<ArgumentException>(()=>Codebook.ForWideProfile(["A",""]));
Throws<ArgumentException>(()=>Codebook.ForWideProfile(["A","A"]));
{
    var wideLayout=new Layout(flow,dsd,["REF_AREA","TIME_PERIOD"],[],[],[],["REF_AREA"]);
    // Profile and dictionary policy must agree, both ways.
    Throws<ArgumentException>(()=>new ArrowEncoder(new MemoryStream(),Profile.DictionaryZstd,wideLayout,
        new Dictionary<string,Codebook>{["REF_AREA"]=Codebook.ForWideProfile(CodeList(200))}));
    Throws<ArgumentException>(()=>new ArrowEncoder(new MemoryStream(),Profile.WideDictionaryZstd,wideLayout,
        new Dictionary<string,Codebook>{["REF_AREA"]=new(["A"])}));
    using var stream=new MemoryStream();
    var encoder=new ArrowEncoder(stream,Profile.TextWideDictionaryZstd,wideLayout,
        new Dictionary<string,Codebook>{["REF_AREA"]=Codebook.ForWideProfile(CodeList(300))});
    encoder.Begin();
    encoder.AppendRow([CodeList(300)[7],"2020"],encoder.PrepareMeasure("1E-30"),[]);
    Throws<NotSupportedException>(()=>encoder.AppendRow(["UNKNOWN","2020"],encoder.PrepareMeasure("1"),[]));
    long size=stream.Length;
    Throws<NotSupportedException>(()=>encoder.Complete());
    encoder.Dispose();
    Check(stream.Length==size && !stream.ToArray().AsSpan().EndsWith(eos),"Unknown wide code completed stream");
}
Check(Profiles.Mime(Profile.WideDictionaryZstd).EndsWith(";profile=sdmx-wide-dict-zstd") &&
      Profiles.Mime(Profile.TextWideDictionaryZstd).EndsWith(";profile=sdmx-text-wide-dict-zstd") &&
      Profiles.Mime(Profile.DictionaryZstd).EndsWith(";profile=sdmx-dict-zstd"),"Profile media types");
{
    // A long note on a series or a dataset stands on every row; memory must not follow its length.
    string note=new('n',4000); var notes=Enumerable.Range(0,8).Select(i=>"NOTE_"+i).ToArray();
    using var stream=new MemoryStream(); int rows=10_000;
    using(var encoder=new ArrowEncoder(stream,Profile.Zstd,new Layout(flow,dsd,["REF_AREA","TIME_PERIOD"],notes,[],notes,[]),new Dictionary<string,Codebook>()))
    {
        encoder.Begin(); var values=notes.Select(_=>(string?)note).ToArray();
        for(int i=0;i<rows;i++) encoder.AppendRow(["A",i.ToString()],encoder.PrepareMeasure("1"),values);
        encoder.Complete();
    }
    stream.Position=0; using var reader=new ArrowStreamReader(stream,new CompressionCodecFactory()); int seen=0,largest=0;
    while(reader.ReadNextRecordBatch() is { } batch)
        using(batch) { seen+=batch.Length; largest=Math.Max(largest,batch.Length); Check(((StringArray)batch.Column(5)).GetString(batch.Length-1)==note,"Long note"); }
    Check(seen==rows && largest is > 500 and < 550,$"Batches of long text: {seen} rows, at most {largest}");
    Console.WriteLine("ARROW_CORE_TEST batches of long text are smaller passed");
}
Console.WriteLine("ARROW_CORE_TEST wide budget, invalid codelists, policy mismatch, unknown code, media types passed");

// Size/CPU comparison: a 5,000-code dimension under v1 (UTF-8 fallback) vs wide (Int16).
// Indicative only: synthetic, in-memory, single process.
{
    var big=CodeList(5000);
    var benchLayout=new Layout(flow,dsd,["REF_AREA","TIME_PERIOD"],[],["OBS_STATUS"],["OBS_STATUS"],["REF_AREA","OBS_STATUS"]);
    var status=new[]{"A","E"};
    foreach(var round in Enumerable.Range(0,3))
    foreach(var profile in new[]{Profile.DictionaryZstd,Profile.WideDictionaryZstd})
    {
        bool w=Profiles.UsesWideDictionary(profile);
        var benchBooks=w
            ? new Dictionary<string,Codebook>{["REF_AREA"]=Codebook.ForWideProfile(big),["OBS_STATUS"]=Codebook.ForWideProfile(status)}
            : new Dictionary<string,Codebook>{["OBS_STATUS"]=new(status)}; // v1: 5,000 codes stay UTF-8
        using var stream=new MemoryStream();
        var sw=System.Diagnostics.Stopwatch.StartNew();
        using(var encoder=new ArrowEncoder(stream,profile,benchLayout,benchBooks))
        {
            encoder.Begin();
            string?[] row=new string?[2], attrs=new string?[1];
            for(int i=0;i<400_000;i++)
            {
                row[0]=big[(i/40)%big.Length]; row[1]="2020-"+(i%40).ToString("D2"); attrs[0]=status[i%7==0?1:0];
                encoder.AppendRow(row,encoder.PrepareMeasure("123.4567"),attrs);
            }
            encoder.Complete();
        }
        Console.WriteLine($"ARROW_WIDE_BENCH round={round} profile={profile} rows=400000 codes=5000 bytes={stream.Length} ms={sw.Elapsed.TotalMilliseconds:F1}");
    }
}

