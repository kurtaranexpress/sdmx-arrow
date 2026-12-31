using System.Text.Json;
using Apache.Arrow;
using Apache.Arrow.Ipc;
using Apache.Arrow.Compression;
using Apache.Arrow.Types;

namespace Nsiws.Arrow.Core;

/// <summary>
/// Encodes flat SDMX rows into one Arrow IPC stream of bounded record batches.
/// </summary>
/// <remarks>
/// <para>
/// The encoder is request-local and has no host dependencies: the NSIWS
/// adapter (<c>ArrowWriter</c>) turns writer callbacks into rows, and this
/// class owns the Arrow schema, value conversion, dictionaries, compression
/// and IPC framing.
/// </para>
/// <para>Life cycle:</para>
/// <list type="number">
///   <item><see cref="Begin"/> writes the schema message.</item>
///   <item><see cref="PrepareMeasure"/> validates each OBS_VALUE, then
///   <see cref="AppendRow"/> buffers the row; every <see cref="BatchSize"/>
///   rows a record batch is written.</item>
///   <item><see cref="Complete"/> writes the last partial batch and the
///   end-of-stream marker.</item>
/// </list>
/// <para>
/// Fail-closed rule: any invalid call or failure aborts the encoder, which
/// suppresses all further writes to the transport. Only an explicit,
/// successful <see cref="Complete"/> emits the end-of-stream marker, so a
/// client can never mistake an interrupted stream for a complete one.
/// The caller owns, and must close, the output stream.
/// </para>
/// </remarks>
public sealed class ArrowEncoder : IDisposable
{
    /// <summary>Rows per record batch; the last batch may be smaller.</summary>
    public const int BatchSize = 32768;

    /// <summary>
    /// Characters of plain text after which a batch ends early. A note on a
    /// dataset or a series stands on every row, so rows alone do not limit the
    /// memory. Ordinary rows stay far below it (512 characters a row).
    /// </summary>
    public const long BatchText = 16 * 1024 * 1024;

    private static readonly Decimal128Type DecimalType = new(28, 10);

    private readonly CompletionStream stream;
    private readonly Profile profile;
    private readonly bool isText, isFloat64;

    // For each attribute column: true when it has a coded representation.
    // An empty coded value is written as null instead of an empty code.
    private readonly bool[] codedAttrs;

    private readonly Schema schema;
    private readonly Column[] dimCols, attrCols;

    // Created in Begin, then rebuilt after every batch (see Reset).
    private ArrowStreamWriter? writer;
    private Decimal128Array.Builder? numeric;
    private DoubleArray.Builder? dbl;
    private StringArray.Builder? text;

    private bool started, closed, failed, disposed;
    private int batchRows;
    private long batchText;

    /// <summary>Record batches written so far.</summary>
    public int Batches { get; private set; }

    /// <summary>Rows accepted so far.</summary>
    public long Rows { get; private set; }

    /// <summary>
    /// One dimension or attribute column: plain UTF-8 strings, or Int8
    /// dictionary indices when the column has a <see cref="Codebook"/>.
    /// </summary>
    private sealed class Column
    {
        readonly Codebook? book;
        readonly bool wide;
        StringArray.Builder strings=new();
        Int8Array.Builder indices=new();
        Int16Array.Builder indices16=new();
        Int32Array.Builder indices32=new();
        public Column(Codebook? book) { this.book=book; wide=book?.IsWide==true; }
        public IArrowType Type=>book==null?StringType.Default:book.ArrowType;
        /// <summary>Returns the characters of plain text it added; a code takes none.</summary>
        public int Append(string? value)
        {
            if(book==null) { if(value==null) strings.AppendNull(); else strings.Append(value); return value?.Length??0; }
            if(!wide) { if(value==null) indices.AppendNull(); else indices.Append(book.Index(value)); }
            else if(value==null)
            {
                switch(book.Width)
                {
                    case DictionaryIndexWidth.Int8: indices.AppendNull(); break;
                    case DictionaryIndexWidth.Int16: indices16.AppendNull(); break;
                    default: indices32.AppendNull(); break;
                }
            }
            else
            {
                int i=book.WideIndex(value);
                switch(book.Width)
                {
                    case DictionaryIndexWidth.Int8: indices.Append((sbyte)i); break;
                    case DictionaryIndexWidth.Int16: indices16.Append((short)i); break;
                    default: indices32.Append(i); break;
                }
            }
            return 0;
        }
        public IArrowArray Build()
        {
            if(book==null) return strings.Build();
            if(!wide) return book.Build(indices);
            return book.BuildWide(book.Width switch
            {
                DictionaryIndexWidth.Int8 => indices.Build(),
                DictionaryIndexWidth.Int16 => indices16.Build(),
                _ => (IArrowArray)indices32.Build(),
            });
        }
        public void Reset()
        {
            strings=new(); indices=new();
            if(wide) { indices16=new(); indices32=new(); }
        }
    }

    /// <summary>
    /// Prepares the schema. Nothing is written until <see cref="Begin"/>.
    /// </summary>
    /// <param name="output">Transport stream; not owned or closed by the encoder.</param>
    /// <param name="profile">Output profile; decides value type, compression and dictionaries.</param>
    /// <param name="layout">Column layout of the stream.</param>
    /// <param name="books">Dictionaries by column id; must be empty unless the profile uses dictionaries.</param>
    public ArrowEncoder(Stream output, Profile profile, Layout layout, IReadOnlyDictionary<string, Codebook> books)
    {
        ArgumentNullException.ThrowIfNull(output);
        ArgumentNullException.ThrowIfNull(layout);
        ArgumentNullException.ThrowIfNull(books);
        _ = Profiles.Mime(profile); // reject unknown profile
        if (books.Count > 0 && !Profiles.UsesDictionary(profile))
            throw new ArgumentException("Dictionaries require a dictionary profile.");
        if (books.Keys.Any(k => k == "TIME_PERIOD" || !layout.Coded.Contains(k)))
            throw new ArgumentException("Unexpected dictionary.");

        // A v1 profile never carries a wide dictionary and vice versa.
        if (books.Values.Any(b => b.IsWide != Profiles.UsesWideDictionary(profile)))
            throw new ArgumentException("Dictionary policy does not match the negotiated profile.");

        stream = new CompletionStream(output);
        this.profile = profile;
        isText = Profiles.IsText(profile);
        isFloat64 = Profiles.IsFloat64(profile);
        dimCols = layout.Dimensions.Select(d => new Column(books.GetValueOrDefault(d))).ToArray();
        attrCols = layout.Attributes.Select(d => new Column(books.GetValueOrDefault(d))).ToArray();
        codedAttrs = layout.Attributes.Select(layout.Coded.Contains).ToArray();

        // Schema metadata is part of the v1 output contract
        // (doc/spec/SDMX-ARROW-FLAT-V1.md): keys and values must not change.
        var b = new Schema.Builder().Metadata("sdmx.dataflow", layout.Flow).Metadata("sdmx.dsd", layout.Dsd)
            .Metadata("sdmx.layout", "sdmx-flat-v1")
            .Metadata("sdmx.series_attributes", JsonSerializer.Serialize(layout.SeriesAttributes))
            .Metadata("sdmx.observation_attributes", JsonSerializer.Serialize(layout.ObservationAttributes))
            .Metadata("sdmx.arrow.profile", profile.ToString());
        if (Profiles.UsesWideDictionary(profile))
            b.Metadata("sdmx.arrow.dictionary_policy", "wide-v2");

        // New metadata is emitted only for layouts previously refused by v1.
        if (layout.DimensionAtObservation != "TIME_PERIOD")
            b.Metadata("sdmx.dimension_at_observation", layout.DimensionAtObservation);

        if (layout.DatasetAttributes.Count != 0)
            b.Metadata("sdmx.dataset_attributes", JsonSerializer.Serialize(layout.DatasetAttributes));

        if (layout.Groups.Count != 0)
            b.Metadata("sdmx.groups", JsonSerializer.Serialize(layout.Groups.Select(g =>
                new { id = g.Id, dimensions = g.Dimensions, attributes = g.Attributes })));

        // Columns: dimensions (non-nullable), OBS_VALUE, attributes (nullable).
        for (int i = 0; i < dimCols.Length; i++)
            b.Field(new Field(layout.Dimensions[i], dimCols[i].Type, false));
        b.Field(new Field("OBS_VALUE", isText ? StringType.Default : isFloat64 ? DoubleType.Default : DecimalType, true));
        for (int i = 0; i < attrCols.Length; i++)
            b.Field(new Field(layout.Attributes[i], attrCols[i].Type, true));
        schema = b.Build();
    }

    /// <summary>
    /// Marks the encoder as failed and suppresses every later write, so no
    /// end-of-stream marker can follow. Safe to call more than once.
    /// </summary>
    public void Abort() { failed = true; stream.SuppressWrites(); }

    /// <summary>Guards every public operation; aborts before throwing.</summary>
    private void Require(bool condition, string message)
    {
        if (!condition || failed || closed || disposed)
        {
            Abort();
            throw new NotSupportedException(message);
        }
    }

    /// <summary>Writes the schema message. Must be called exactly once, before any row.</summary>
    public void Begin()
    {
        Require(!started, "Encoder already started.");
        started = true;
        var options = new IpcOptions();
        if (Profiles.UsesZstd(profile))
        {
            options.CompressionCodec = CompressionCodecType.Zstd;
            options.CompressionCodecFactory = new CompressionCodecFactory();
        }
        try
        {
            writer = new ArrowStreamWriter(stream, schema, leaveOpen: true, options: options);
            Reset();
            writer.WriteStart();
        }
        catch
        {
            Abort();
            throw;
        }
    }

    /// <summary>
    /// Validates one OBS_VALUE for this profile. Decimal profiles accept only
    /// values exactly representable as decimal(28,10); nothing is rounded.
    /// </summary>
    /// <exception cref="NotSupportedException">The value is not exactly representable; the encoder is aborted.</exception>
    public ArrowMeasure PrepareMeasure(string? value)
    {
        Require(started, "Encoder not started.");
        try
        {
            return ArrowMeasure.FromLexical(profile, value);
        }
        catch
        {
            Abort();
            throw;
        }
    }

    /// <summary>
    /// Buffers one row and writes a record batch when <see cref="BatchSize"/> rows are buffered.
    /// </summary>
    /// <remarks>
    /// Spans follow the layout order. The caller may reuse the input buffers
    /// immediately: they are never retained.
    /// </remarks>
    public void AppendRow(ReadOnlySpan<string?> dimensions, ArrowMeasure measure, ReadOnlySpan<string?> attributes)
    {
        Require(started && dimensions.Length == dimCols.Length && attributes.Length == attrCols.Length &&
                measure.IsText == isText && measure.IsFloat64 == isFloat64, "Invalid observation shape or measure profile.");
        try
        {
            for (int i = 0; i < dimCols.Length; i++)
            {
                Require(!string.IsNullOrEmpty(dimensions[i]), "Missing dimension.");
                batchText += dimCols[i].Append(dimensions[i]);
            }

            if (isText)
            {
                if (measure.Text == null)
                    text!.AppendNull();
                else
                    text!.Append(measure.Text);
            }
            else if (isFloat64)
            {
                if (measure.Double.HasValue)
                    dbl!.Append(measure.Double.Value);
                else
                    dbl!.AppendNull();
            }
            else
            {
                if (measure.Number.HasValue)
                    numeric!.Append(measure.Number.Value);
                else
                    numeric!.AppendNull();
            }

            for (int i = 0; i < attrCols.Length; i++)
                batchText += attrCols[i].Append(codedAttrs[i] && string.IsNullOrEmpty(attributes[i]) ? null : attributes[i]);

            Rows++;
            batchText += measure.Text?.Length ?? 0;
            if (++batchRows == BatchSize || batchText >= BatchText)
                Flush();
        }
        catch
        {
            Abort();
            throw;
        }
    }

    /// <summary>Starts a new, empty batch with fresh builders.</summary>
    private void Reset()
    {
        foreach (var c in dimCols.Concat(attrCols))
            c.Reset();
        if (isText)
            text = new();
        else if (isFloat64)
            dbl = new();
        else
            numeric = new(DecimalType);
        batchRows = 0;
        batchText = 0;
    }

    /// <summary>
    /// Writes the buffered rows as one record batch. The arrays are disposed
    /// whether or not the write succeeds.
    /// </summary>
    private void Flush()
    {
        if (batchRows == 0)
            return;
        var arrays = new List<IArrowArray>(dimCols.Length + attrCols.Length + 1);
        RecordBatch? batch = null;
        try
        {
            foreach (var c in dimCols)
                arrays.Add(c.Build());
            arrays.Add(isText ? text!.Build() : isFloat64 ? dbl!.Build() : numeric!.Build());
            foreach (var c in attrCols)
                arrays.Add(c.Build());
            batch = new RecordBatch(schema, arrays, batchRows);
            writer!.WriteRecordBatch(batch);
            Batches++;
            Reset();
        }
        finally
        {
            // The batch owns its arrays once created; before that, release them one by one.
            if (batch != null)
                batch.Dispose();
            else
                foreach (var array in arrays)
                    array.Dispose();
        }
    }

    /// <summary>
    /// Writes the last batch and the end-of-stream marker, then disposes the
    /// encoder. A second call does nothing.
    /// </summary>
    public void Complete()
    {
        if (closed)
            return;
        Require(started, "Encoder not started.");
        try
        {
            Flush();
            writer!.WriteEnd();
            closed = true;
        }
        catch
        {
            Abort();
            throw;
        }
        finally
        {
            Dispose();
        }
    }

    /// <summary>
    /// Releases the Arrow writer. Writes are suppressed first, so cleanup
    /// inside the Arrow library cannot emit an end-of-stream marker.
    /// </summary>
    public void Dispose()
    {
        if (disposed)
            return;
        disposed = true;
        stream.SuppressWrites();
        writer?.Dispose();
        writer = null;
    }
}


