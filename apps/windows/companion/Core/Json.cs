using System.Text.Json.Nodes;

namespace Companion;

/// <summary>The controller's answers as python writes them: a flag may be a
/// boolean or a number (a database's 0 and 1), and a number may come as either
/// kind of JSON number.</summary>
public static class Json
{
    public static bool Truthy(JsonNode? n)
    {
        if (n is not JsonValue v) return false;
        if (v.TryGetValue(out bool b)) return b;
        if (v.TryGetValue(out long l)) return l != 0;
        if (v.TryGetValue(out double d)) return d != 0;
        if (v.TryGetValue(out string? s)) return s.Length > 0;
        return false;
    }
}
