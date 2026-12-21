using Apache.Arrow;
using Apache.Arrow.Types;

namespace Nsiws.Arrow.Core;

// Index width chosen once per field from its codelist cardinality.
public enum DictionaryIndexWidth { Int8 = 8, Int16 = 16, Int32 = 32 }

public sealed class Codebook
{
    // v1 policy: signed Int8, 1..128 codes. Unchanged wire contract.
    internal static readonly DictionaryType Type = new(Int8Type.Default,StringType.Default,false);
    static readonly DictionaryType Int16Dictionary = new(Int16Type.Default,StringType.Default,false);
    static readonly DictionaryType Int32Dictionary = new(Int32Type.Default,StringType.Default,false);

    /// <summary>
    /// Explicit cardinality budget for the wide policy. Larger codelists are not
    /// dictionary-encoded (the adapter falls back to UTF-8, never truncates).
    /// </summary>
    public const int MaxWideCodes = 1 << 20;

    readonly string[] codes;
    readonly Dictionary<string,sbyte>? indices;     // v1 only
    readonly Dictionary<string,int>? wideIndices;   // wide only
    readonly ArrowBuffer wideOffsets, wideValues;   // wide only: immutable, shared by all batches

    /// <summary>True for the separately negotiated wide-dictionary policy.</summary>
    public bool IsWide { get; }
    public DictionaryIndexWidth Width { get; }
    public int Count => codes.Length;
    internal DictionaryType ArrowType => Width switch
    {
        DictionaryIndexWidth.Int8 => Type,
        DictionaryIndexWidth.Int16 => Int16Dictionary,
        _ => Int32Dictionary,
    };

    /// <summary>v1 dictionary: exactly as before (Int8, 1..128 codes).</summary>
    public Codebook(string[] codes)
    {
        // Int8 indices are deliberately restricted to 0..127 in this profile.
        if(codes.Length is <1 or >128) throw new NotSupportedException("Dictionary cardinality must be 1..128.");
        if(codes.Any(string.IsNullOrEmpty)) throw new ArgumentException("Empty code.");
        this.codes=(string[])codes.Clone();
        indices=codes.Select((value,i)=>(value,i)).ToDictionary(x=>x.value,x=>(sbyte)x.i,StringComparer.Ordinal);
        Width=DictionaryIndexWidth.Int8;
        wideOffsets=ArrowBuffer.Empty; wideValues=ArrowBuffer.Empty;
    }

    Codebook(string[] codes,DictionaryIndexWidth width)
    {
        this.codes=codes;
        wideIndices=new Dictionary<string,int>(codes.Length,StringComparer.Ordinal);
        for(int i=0;i<codes.Length;i++)
            if(!wideIndices.TryAdd(codes[i],i)) throw new ArgumentException("Duplicate code.");
        IsWide=true; Width=width;
        // Encode the dictionary values once. Each batch wraps the same managed
        // memory, so the identical dictionary costs nothing per batch.
        var offsets=new int[codes.Length+1];
        var bytes=new List<byte>(codes.Length*8);
        for(int i=0;i<codes.Length;i++)
        {
            bytes.AddRange(System.Text.Encoding.UTF8.GetBytes(codes[i]));
            offsets[i+1]=bytes.Count;
        }
        var offsetBytes=new byte[offsets.Length*sizeof(int)];
        Buffer.BlockCopy(offsets,0,offsetBytes,0,offsetBytes.Length);
        wideOffsets=new ArrowBuffer(offsetBytes);
        wideValues=new ArrowBuffer(bytes.ToArray());
    }

    /// <summary>
    /// Wide policy: Int8 for 1..128 codes, Int16 for 129..32768, Int32 up to
    /// <see cref="MaxWideCodes"/>. Caller supplies codes in dictionary order.
    /// </summary>
    public static Codebook ForWideProfile(string[] codes)
    {
        ArgumentNullException.ThrowIfNull(codes);
        if(codes.Length is <1 or >MaxWideCodes) throw new NotSupportedException("Wide dictionary cardinality must be 1.."+MaxWideCodes+".");
        if(codes.Any(string.IsNullOrEmpty)) throw new ArgumentException("Empty code.");
        return new Codebook((string[])codes.Clone(),WidthFor(codes.Length));
    }

    public static DictionaryIndexWidth WidthFor(int count) => count switch
    {
        <= 128 => DictionaryIndexWidth.Int8,
        <= 32768 => DictionaryIndexWidth.Int16,
        _ => DictionaryIndexWidth.Int32,
    };

    internal sbyte Index(string value) => indices!.TryGetValue(value,out var i)?i:
        throw new NotSupportedException("Observation code is absent from the declared DSD codelist.");

    internal int WideIndex(string value) => wideIndices!.TryGetValue(value,out var i)?i:
        throw new NotSupportedException("Observation code is absent from the declared DSD codelist.");

    internal DictionaryArray Build(Int8Array.Builder indicesBuilder)
    {
        // .NET 23 writes dictionary batches only once. Every batch carries
        // the identical complete dictionary (stable indices, even unused).
        var builder = new StringArray.Builder();
        foreach (var code in codes)
            builder.Append(code);
        return new DictionaryArray(Type, indicesBuilder.Build(), builder.Build());
    }

    internal DictionaryArray BuildWide(IArrowArray indexArray) =>
        new(ArrowType,indexArray,new StringArray(codes.Length,wideOffsets,wideValues,ArrowBuffer.Empty));
}
