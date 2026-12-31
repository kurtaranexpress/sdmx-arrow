using System.Globalization;

namespace Nsiws.Arrow.Core;

// Validated once at ingestion. The caller cannot insert an unvalidated decimal
// or accidentally round a lexical value.
public readonly struct ArrowMeasure
{
    internal readonly bool IsText;
    internal readonly string? Text;
    internal readonly decimal? Number;
    internal readonly double? Double;
    internal readonly bool IsFloat64;
    private ArrowMeasure(bool isText, string? text, decimal? number, double? dbl = null, bool isFloat64 = false)
    { IsText = isText; Text = text; Number = number; Double = dbl; IsFloat64 = isFloat64; }

    internal static ArrowMeasure FromLexical(Profile profile, string? value)
    {
        if (Profiles.IsText(profile))
            return new(true, value, null);
        if (Profiles.IsFloat64(profile))
        {
            if (value == null)
                return new(false, null, null, null, true);
            if (!TryExactDouble(value, out double d))
                throw new NotSupportedException("Value is not exactly representable as float64; use a text profile.");
            return new(false, null, null, d, true);
        }
        if (value == null)
            return new(false, null, null);
        if (!TryExactDecimal(value, out var result))
            throw new NotSupportedException("Value is not exactly representable in decimal(28,10); use a float64 or text profile.");
        return new(false, null, result);
    }

    /// <summary>
    /// Accepts a value when the float64 it parses to denotes the same decimal
    /// number as the text: the shortest round-trip spelling of the double, read
    /// back as a decimal, equals the value. Every value with at most 15
    /// significant digits passes (hosts that store doubles write such values);
    /// a value a double would round, such as 0.12345678901234567, is refused.
    /// NaN is kept as NaN; infinities and malformed text are refused.
    /// </summary>
    internal static bool TryExactDouble(string value, out double result)
    {
        result = 0;
        if (value == "NaN")
        {
            result = double.NaN;
            return true;
        }
        if (!double.TryParse(value, NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint | NumberStyles.AllowExponent,
                CultureInfo.InvariantCulture, out result) || !double.IsFinite(result))
            return false;
        return Canonical(value) is { } a && a == Canonical(result.ToString("R", CultureInfo.InvariantCulture));
    }

    // "-0012.3400e1" -> "-1234e-1": sign, significant digits, exponent. Null when malformed.
    static string? Canonical(string value)
    {
        var v = value.AsSpan();
        bool negative = false;
        if (v.Length > 0 && (v[0] == '+' || v[0] == '-'))
        {
            negative = v[0] == '-';
            v = v[1..];
        }
        int exponent = 0;
        int e = v.IndexOfAny('e', 'E');
        if (e >= 0)
        {
            if (!int.TryParse(v[(e + 1)..], NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out exponent))
                return null;
            v = v[..e];
        }
        int dot = v.IndexOf('.');
        var integer = dot < 0 ? v : v[..dot];
        var frac = dot < 0 ? ReadOnlySpan<char>.Empty : v[(dot + 1)..];
        if (integer.IsEmpty && frac.IsEmpty)
            return null;
        var digits = new System.Text.StringBuilder(integer.Length + frac.Length);
        foreach (char c in integer)
        {
            if (c < '0' || c > '9') return null;
            digits.Append(c);
        }
        foreach (char c in frac)
        {
            if (c < '0' || c > '9') return null;
            digits.Append(c);
        }
        exponent -= frac.Length;
        string d = digits.ToString().TrimStart('0');
        if (d.Length == 0)
            return "0";
        int trimmed = d.Length;
        d = d.TrimEnd('0');
        exponent += trimmed - d.Length;
        return (negative ? "-" : "") + d + "e" + exponent.ToString(CultureInfo.InvariantCulture);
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
        if (!decimal.TryParse(value, NumberStyles.AllowLeadingSign | NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture, out result))
            return false;
        // Only zeros can stand beyond the tenth decimal here. The Arrow builder
        // refuses them all the same, so take them off.
        result = decimal.Round(result, 10);
        return true;
    }
}
