// Only this assembly is scanned by NSIWS. The implementation and Arrow
// packages live in a separate load context with shared SDMX host contracts.
using System.Reflection;
using System.Runtime.Loader;
using System.Xml;
using Estat.Sdmxsource.Extension.Factory;
using Estat.Sdmxsource.Extension.Model;
using Org.Sdmxsource.Sdmx.Api.Constants;
using Org.Sdmxsource.Sdmx.Api.Engine;
using Org.Sdmxsource.Sdmx.Api.Factory;
using Org.Sdmxsource.Sdmx.Api.Model.Data;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.DataStructure;
using Org.Sdmxsource.Util;
using Microsoft.Extensions.Configuration;

namespace Nsiws.Arrow.Bootstrap;

internal sealed class ArrowLoadContext : AssemblyLoadContext
{
    private readonly string directory;
    private readonly Dictionary<string, string> privateAssemblies;

    internal ArrowLoadContext(string directory) : base("NSIWS.Arrow.Private", isCollectible: false)
    {
        this.directory = Path.GetFullPath(directory);
        privateAssemblies = Directory.EnumerateFiles(this.directory, "*.dll")
            .ToDictionary(path => AssemblyName.GetAssemblyName(path).Name!,
                          path => Path.GetFullPath(path), StringComparer.OrdinalIgnoreCase);
    }

    protected override Assembly? Load(AssemblyName name)
    {
        // No copies of contract assemblies are deployed here. Default fallback
        // shares exactly the host SDMX interfaces and framework assemblies.
        if (name.Name == null || !privateAssemblies.TryGetValue(name.Name, out var path))
            return null;
        var result = LoadFromAssemblyPath(path);
        Console.WriteLine($"ARROW_EXTENSION private_load={result.GetName().Name}");
        return result;
    }

    internal Assembly LoadImplementation() =>
        LoadFromAssemblyPath(Path.Combine(directory, "Nsiws.Arrow.dll"));
}

internal static class Implementation
{
    private static readonly Lazy<Assembly> Module = new(() =>
    {
        var parent = Path.GetDirectoryName(typeof(Implementation).Assembly.Location)
                     ?? throw new InvalidOperationException("Arrow plugin path unavailable.");
        var context = new ArrowLoadContext(Path.Combine(parent, "Nsiws.Arrow.Private"));
        return context.LoadImplementation();
    });

    internal static T Create<T>(string className, params object[] arguments) where T : class =>
        (T)(Activator.CreateInstance(Module.Value.GetType("Nsiws.Arrow." + className, throwOnError: true)!, arguments)
            ?? throw new InvalidOperationException("Arrow factory unavailable."));
}

/// <param name="configuration">The host's own configuration, supplied by its container.</param>
public sealed class IsolatedArrowFormatFactory(IConfiguration configuration) : IDataWriterPluginContract
{
    private readonly Lazy<IDataWriterPluginContract> inner =
        new(() => Implementation.Create<IDataWriterPluginContract>("ArrowFormatFactory", configuration));

    public IEnumerable<string> GetAvailableDataFormats() => inner.Value.GetAvailableDataFormats();
    public IEnumerable<IRestResponse<IDataFormat>> GetDataFormats(IRestDataRequest request) =>
        inner.Value.GetDataFormats(request);
    public IDataFormat GetDataFormat(ISoapRequest<DataType> request, XmlWriter writer) =>
        inner.Value.GetDataFormat(request, writer);
}

public sealed class IsolatedArrowWriterFactory : IDataWriterFactory
{
    private readonly Lazy<IDataWriterFactory> inner =
        new(() => Implementation.Create<IDataWriterFactory>("ArrowWriterFactory"));

    public IDataWriterEngine GetDataWriterEngine(IDataFormat format, Stream stream) =>
        inner.Value.GetDataWriterEngine(format, stream);
}
