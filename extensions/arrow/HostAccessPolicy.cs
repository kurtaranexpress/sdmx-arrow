// Version 1 is an explicit, public-only deployment mode. Lack of host
// authorization alone cannot prove that every mapped dataset and code is public.
// Never offer Arrow on a host with rule authorization or policy enabled,
// unknown settings, or without the operator's public-only confirmation.
// There is no access-control override in the release candidate.
using System.Xml.Linq;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Configuration.Json;

namespace Nsiws.Arrow;

internal sealed record HostAccessDecision(bool ArrowAllowed, string Reason);

/// <summary>The host settings that decide whether Arrow may be offered.</summary>
internal sealed record HostSettings(IConfiguration Configuration, IReadOnlyDictionary<string, string> AppSettings, string? LoadError)
{
    /// <summary>
    /// Mirrors NSIWebServiceCore start-up: WebHost defaults (appsettings files,
    /// environment, command line), then every config/*.json, then environment
    /// variables again; legacy appSettings from the file the host points
    /// System.Configuration at (APP_CONFIG_FILE, normally config/app.config).
    /// </summary>
    public static HostSettings Load(string baseDirectory, string? appConfigFile, string[] commandLine, string environmentName)
    {
        try
        {
            var configDirectory = Path.Combine(baseDirectory, "config");
            if (!Directory.Exists(configDirectory))
                throw new DirectoryNotFoundException("Host config directory missing.");
            if (string.IsNullOrWhiteSpace(appConfigFile) || !File.Exists(appConfigFile))
                throw new FileNotFoundException("Host appSettings file missing.");
            var builder = new ConfigurationBuilder()
                .AddJsonFile(Path.Combine(Directory.GetCurrentDirectory(), "appsettings.json"), optional: true)
                .AddJsonFile(Path.Combine(Directory.GetCurrentDirectory(), $"appsettings.{environmentName}.json"), optional: true)
                .AddEnvironmentVariables()
                .AddCommandLine(commandLine);
            foreach (var json in new DirectoryInfo(configDirectory).GetFiles("*.json"))
                builder.AddJsonFile(json.FullName, optional: false);
            builder.AddEnvironmentVariables();
            return new HostSettings(builder.Build(), ReadAppSettings(appConfigFile), null);
        }
        catch (Exception e)
        {
            return new HostSettings(new ConfigurationBuilder().Build(), new Dictionary<string, string>(), e.GetType().Name);
        }
    }

    public static HostSettings LoadFromRunningHost(IConfiguration running)
    {
        try
        {
            var appConfig = AppDomain.CurrentDomain.GetData("APP_CONFIG_FILE") as string;
            // Only the pinned host's explicit config/app.config is qualified.
            // Never infer a permissive default from a different .dll.config.
            var expected = Path.Combine(AppContext.BaseDirectory, "config", "app.config");
            if (string.IsNullOrWhiteSpace(appConfig) ||
               !string.Equals(Path.GetFullPath(appConfig), Path.GetFullPath(expected),
                   OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal))
                throw new InvalidDataException("Unexpected APP_CONFIG_FILE.");
            var environment = Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT") ?? "Production";
            var args = Environment.GetCommandLineArgs().Skip(1).ToArray();
            // The exact startup contract is the normal NSIWS host launch;
            // an alternative host environment via command-line is unqualified.
            if (args.Any(arg => arg.StartsWith("--environment", StringComparison.OrdinalIgnoreCase) ||
                             arg.StartsWith("/environment", StringComparison.OrdinalIgnoreCase)))
                throw new InvalidDataException("Host environment override unqualified.");
            return Load(AppContext.BaseDirectory, appConfig, args, environment)
                .InUse(running, System.Configuration.ConfigurationManager.AppSettings[HostAccessPolicy.PolicyModuleKey]);
        }
        catch (Exception e)
        {
            return new HostSettings(new ConfigurationBuilder().Build(), new Dictionary<string, string>(), e.GetType().Name);
        }
    }

    /// <summary>
    /// The files can be newer than what the host runs with: the decision is made
    /// at the first data request, and the host sets up its access controls once,
    /// at start-up. A control that still runs must keep Arrow closed, whatever
    /// the files say by now. The host reloads appsettings files while it runs,
    /// so a value from there does not tell how it was started.
    /// </summary>
    internal HostSettings InUse(IConfiguration running, string? runningPolicyModule)
    {
        if (LoadError != null)
            return this;
        if (running is IConfigurationRoot root &&
            root.Providers.LastOrDefault(p => p.TryGet(HostAccessPolicy.AuthorizationKey, out _))
                is JsonConfigurationProvider { Source.ReloadOnChange: true })
            return this with { LoadError = "authorization-enabled-in-reloaded-file" };
        return AppSettings.GetValueOrDefault(HostAccessPolicy.PolicyModuleKey) == runningPolicyModule
            && new[] { HostAccessPolicy.AuthorizationKey, HostAccessPolicy.PublicDataOnlyKey }.All(key => Configuration[key] == running[key])
                ? this : this with { LoadError = "changed-since-start-restart-host" };
    }

    /// <summary>
    /// appSettings with add/remove/clear in document order, honouring
    /// configSource (replaces the section) and file (merged over it).
    /// </summary>
    internal static IReadOnlyDictionary<string, string> ReadAppSettings(string? path)
    {
        var result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
            throw new FileNotFoundException("Host appSettings file missing.");
        var root = XDocument.Load(path).Root;
        if (root?.Name != "configuration")
            throw new InvalidDataException("Unexpected host configuration root.");
        var section = root.Element("appSettings")
                      ?? throw new InvalidDataException("Host appSettings section missing.");
        var directory = Path.GetDirectoryName(Path.GetFullPath(path))!;
        var source = (string?)section.Attribute("configSource");
        if (!string.IsNullOrEmpty(source))
        {
            if (section.HasElements || section.Attribute("file") != null)
                throw new InvalidDataException("Conflicting appSettings configSource.");
            section = XDocument.Load(Path.Combine(directory, source)).Root
                      ?? throw new InvalidDataException("Empty appSettings configSource.");
        }
        if (section.Name != "appSettings")
            throw new InvalidDataException("Unexpected appSettings root.");
        Apply(section, result);
        var file = (string?)section.Attribute("file");
        if (!string.IsNullOrEmpty(file))
        {
            var external = XDocument.Load(Path.Combine(directory, file)).Root;
            if (external?.Name != "appSettings")
                throw new InvalidDataException("Invalid external appSettings.");
            Apply(external, result);
        }
        return result;
    }

    private static void Apply(XElement section, Dictionary<string, string> values)
    {
        foreach (var element in section.Elements())
        {
            var key = (string?)element.Attribute("key");
            switch (element.Name.LocalName)
            {
                case "add" when key != null:
                    values[key] = (string?)element.Attribute("value") ?? "";
                    break;
                case "remove" when key != null:
                    values.Remove(key);
                    break;
                case "clear":
                    values.Clear();
                    break;
                default:
                    throw new InvalidDataException("Unexpected appSettings element.");
            }
        }
    }
}

internal static class HostAccessPolicy
{
    // Explicit operator assertion: all mapped data, including unused codes in
    // dictionaries, are already public. Not an authentication bypass or ACL.
    internal const string PublicDataOnlyKey = "arrowExtension:publicDataOnly";
    internal const string AuthorizationKey = "authorization:enabled";
    internal const string PolicyModuleKey = "estat.sri.ws.policymodule";

    private static readonly Lock Gate = new();
    private static HostAccessDecision? current;

    /// <summary>Decided once, at the first data request, and kept until the host restarts.</summary>
    public static HostAccessDecision Decide(IConfiguration running)
    {
        lock (Gate)
        {
            if (current == null)
            {
                current = Evaluate(HostSettings.LoadFromRunningHost(running));
                Console.WriteLine($"ARROW_EXTENSION access_policy={(current.ArrowAllowed ? "offered" : "not-offered")} reason={current.Reason}");
            }
            return current;
        }
    }

    internal static HostAccessDecision Evaluate(HostSettings settings)
    {
        if (settings.LoadError != null)
            return new(false, "host-settings-unreadable:" + settings.LoadError);

        var authorization = settings.Configuration[AuthorizationKey];
        if (!bool.TryParse(authorization?.Trim(), out var rulesEnabled))
            return new(false, authorization == null ? "authorization-enabled-missing" : "authorization-enabled-unparsable");

        if (!settings.AppSettings.TryGetValue(PolicyModuleKey, out var policy))
            return new(false, "policy-module-missing");
        if (!bool.TryParse(policy.Trim(), out var policyEnabled))
            return new(false, "policy-module-unparsable");

        var controls = new List<string>();
        if (rulesEnabled)
            controls.Add("rule-authorization");
        if (policyEnabled)
            controls.Add("policy-module");
        if (controls.Count > 0)
            return new(false, string.Join('+', controls));

        var confirmation = settings.Configuration[PublicDataOnlyKey];
        if (!bool.TryParse(confirmation?.Trim(), out var confirmed) || !confirmed)
            return new(false, "public-data-confirmation-required");

        return new(true, "confirmed-public-data-only");
    }
}
