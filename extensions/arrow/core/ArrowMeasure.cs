using System.Globalization;

namespace Nsiws.Arrow.Core;

// Validated once at ingestion. The caller cannot insert an unvalidated decimal
// or accidentally round a lexical value.
public readonly struct ArrowMeasure
{
    internal readonly bool IsText;
    internal readonly string? Text;
    internal readonly decimal? Number;
    private ArrowMeasure(bool isText, string? text, decimal? number)
    { IsText = isText; Text = text; Number = number; }

    internal static ArrowMeasure FromLexical(Profile profile, string? value)
    {
        if (Profiles.IsText(profile))
            return new(true, value, null);
        if (value == null)
            return new(false, null, null);
        if (!TryExactDecimal(value, out var result))
            throw new NotSupportedException("Value is not exactly representable in decimal(28,10); use text profile.");
        return new(false, null, result);
    }

    // Only exact non-exponent decimal(28,10); TryParse alone may round.
    static bool TryExactDecimal(string value, out decimal result)
    {
        result = 0;
        var v = value.AsSpan();
        if (v.Length == 0)
            return false;
        if (v[0] == '+' || v[0] == '-')
            v = v[1..];
        int dot = v.IndexOf('.');
        var integer = dot < 0 ? v : v[..dot];
        var frac = dot < 0 ? ReadOnlySpan<char>.Empty : v[(dot + 1)..];
        if (integer.IsEmpty && frac.IsEmpty)
            return false;
        foreach (char c in integer)
            if (c < '0' || c > '9')
                return false;
        foreach (char c in frac)
            if (c < '0' || c > '9')
                return false;
        while (!integer.IsEmpty && integer[0] == '0')
            integer = integer[1..];
        while (!frac.IsEmpty && frac[^1] == '0')
            frac = frac[..^1];
        if (integer.Length > 18 || frac.Length > 10)
            return false;
        return decimal.TryParse(value, NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture, out result);
    }
}
