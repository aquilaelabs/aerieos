using System.Text.RegularExpressions;

namespace Companion;

/// <summary>
/// Windows' rules for a file's name, which a space made on Linux need not
/// keep: a name Windows cannot hold is left out of the copy and said, rather
/// than failing the sync on every tick. Windows refuses the device names
/// (CON, PRN, AUX, NUL, COM1-9, LPT1-9, with or without an extension), a
/// name ending in a dot or a space, and the characters &lt; &gt; : " | ? * and
/// the control characters; and it holds Foo and foo as one file, so of two
/// paths that differ only by case the first in sorted order is kept.
/// </summary>
public static partial class Names
{
    static readonly HashSet<string> Reserved = new(StringComparer.Ordinal)
    {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    };

    [GeneratedRegex(@"[<>:""|?*\x00-\x1f\\]")]
    private static partial Regex BadChars();

    /// <summary>Why Windows cannot hold one part of a path, or "".</summary>
    public static string PartWhy(string part)
    {
        if (Reserved.Contains(part.Split('.')[0].ToUpperInvariant()))
            return $"{part} is a name Windows keeps for a device";
        if (part.EndsWith('.') || part.EndsWith(' '))
            return $"{part} ends in a dot or a space, which Windows drops";
        if (BadChars().IsMatch(part))
            return $"{part} has a character Windows refuses in a name";
        return "";
    }

    public static string PathWhy(string rel)
    {
        foreach (var part in rel.Split('/'))
        {
            var why = PartWhy(part);
            if (why.Length > 0) return why;
        }
        return "";
    }

    /// <summary>Of a space's paths: the ones kept, and the ones left out with why.</summary>
    public static (HashSet<string> Kept, Dictionary<string, string> Out) Held(IEnumerable<string> paths)
    {
        var kept = new HashSet<string>(StringComparer.Ordinal);
        var left = new Dictionary<string, string>(StringComparer.Ordinal);
        var seen = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var rel in paths.OrderBy(p => p, StringComparer.Ordinal))
        {
            var why = PathWhy(rel);
            if (why.Length > 0)
            {
                left[rel] = why;
                continue;
            }
            var low = rel.ToLowerInvariant();
            if (seen.TryGetValue(low, out var first))
            {
                left[rel] = $"Windows holds it and {first} as one file: only {first} is kept";
                continue;
            }
            seen[low] = rel;
            kept.Add(rel);
        }
        return (kept, left);
    }
}
