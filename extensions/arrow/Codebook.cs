// Immutable request-local Arrow dictionaries sourced from the actual DSD.
// No guessed code universe and no late dictionary replacement.
using Nsiws.Arrow.Core;
using Org.Sdmxsource.Sdmx.Api.Constants;
using Org.Sdmxsource.Sdmx.Api.Manager.Retrieval;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.Base;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.Codelist;
using Org.Sdmxsource.Sdmx.Api.Model.Objects.DataStructure;

namespace Nsiws.Arrow;

internal static class CodebookLoader
{
    public static IReadOnlyDictionary<string, Codebook> Load(IDataStructureObject dsd, ISdmxObjectRetrievalManager manager, bool wide = false)
    {
        var fields = dsd.GetDimensions(SdmxStructureEnumType.Dimension, SdmxStructureEnumType.MeasureDimension)
            .Cast<IComponent>().Concat(dsd.AttributeList.Attributes.Cast<IComponent>());
        var result = new Dictionary<string, Codebook>(StringComparer.Ordinal);
        foreach (var component in fields)
        {
            if (component.Id == "TIME_PERIOD")
                continue;
            if (!component.HasCodedRepresentation())
                continue;
            var cl = manager.GetIdentifiableObject<ICodelistObject>(component.Representation.Representation);
            if (cl == null)
                throw new NotSupportedException("Missing declared codelist.");
            var codes = cl.Items.Select(c => c.Id).Order(StringComparer.Ordinal).ToArray();
            if (codes.Any(string.IsNullOrEmpty))
                throw new NotSupportedException("Missing code.");
            // Larger or empty domains fall back to UTF-8; never truncate codelists.
            // The wide policy (negotiated separately) allows Int16/Int32 indices.
            if (wide && codes.Length is > 0 and <= Codebook.MaxWideCodes)
                result.Add(component.Id, Codebook.ForWideProfile(codes));
            else if (!wide && codes.Length is > 0 and <= 128)
                result.Add(component.Id, new Codebook(codes));
        }
        return result;
    }
}
