// The Arrow library may perform writes during cleanup. Only explicit,
// successful Close is allowed to emit the stream termination marker.
// This does not own/close the ASP.NET response stream.
namespace Nsiws.Arrow.Core;

internal sealed class CompletionStream(Stream inner) : Stream
{
    private bool suppressed;
    public void SuppressWrites() => suppressed = true;
    public override bool CanRead => false;
    public override bool CanSeek => false;
    public override bool CanWrite => inner.CanWrite;
    public override long Length => throw new NotSupportedException();
    public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
    public override int Read(byte[] buffer, int offset, int count) => throw new NotSupportedException();
    public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
    public override void SetLength(long value) => throw new NotSupportedException();
    public override void Write(byte[] buffer, int offset, int count) { if (!suppressed) inner.Write(buffer, offset, count); }
    public override void Write(ReadOnlySpan<byte> buffer) { if (!suppressed) inner.Write(buffer); }
    public override void WriteByte(byte value) { if (!suppressed) inner.WriteByte(value); }
    public override Task WriteAsync(byte[] buffer, int offset, int count, CancellationToken cancellationToken) =>
        suppressed ? Task.CompletedTask : inner.WriteAsync(buffer, offset, count, cancellationToken);
    public override ValueTask WriteAsync(ReadOnlyMemory<byte> buffer, CancellationToken cancellationToken = default) =>
        suppressed ? ValueTask.CompletedTask : inner.WriteAsync(buffer, cancellationToken);
    public override void Flush() { if (!suppressed) inner.Flush(); }
    public override Task FlushAsync(CancellationToken cancellationToken) =>
        suppressed ? Task.CompletedTask : inner.FlushAsync(cancellationToken);
}
