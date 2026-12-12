using System.Text.Json;
using System.Text.Json.Nodes;

namespace Companion;

/// <summary>
/// The app's own settings, in the file the companion before this one kept
/// (APPDATA\AerieOS\companion.json), so a machine set up with it keeps its
/// spaces and folders: which spaces this machine keeps and in which folders
/// ("picked"), the controller's address and its pin, what this PC lends
/// each space ("lend": {space: {verb: a command line, a file or a port}}),
/// and the tools each space opens in ("tools"). Not secret: the device
/// token is the credential store's.
/// </summary>
public sealed class Settings
{
    public string Url { get; set; } = "";
    public string Pin { get; set; } = "";
    public Dictionary<string, string> Picked { get; set; } = new(StringComparer.Ordinal);
    public Dictionary<string, JsonObject> Lend { get; set; } = new(StringComparer.Ordinal);
    public Dictionary<string, string> Tools { get; set; } = new(StringComparer.Ordinal);

    public static string Home()
    {
        var b = Environment.GetEnvironmentVariable("APPDATA");
        if (string.IsNullOrEmpty(b))
            b = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".config");
        var d = Path.Combine(b, "AerieOS");
        Directory.CreateDirectory(d);
        return d;
    }

    public static string FilePath() => Path.Combine(Home(), "companion.json");

    /// <summary>The sync's own records, apart from the folders kept in step.</summary>
    public static string DataDir() => Path.Combine(Home(), "data");

    public static Settings Load()
    {
        var s = new Settings();
        JsonObject? d = null;
        try
        {
            d = JsonNode.Parse(File.ReadAllText(FilePath())) as JsonObject;
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
        if (d == null) return s;
        s.Url = (string?)d["url"] ?? "";
        s.Pin = (string?)d["pin"] ?? "";
        if (d["picked"] is JsonObject p)
            foreach (var (k, v) in p) if (v is JsonValue jv && jv.TryGetValue(out string? f)) s.Picked[k] = f;
        if (d["lend"] is JsonObject l)
            foreach (var (k, v) in l) if (v is JsonObject o) s.Lend[k] = (JsonObject)o.DeepClone();
        if (d["tools"] is JsonObject t)
            foreach (var (k, v) in t) if (v is JsonValue jv && jv.TryGetValue(out string? f)) s.Tools[k] = f;
        return s;
    }

    public void Save()
    {
        var d = new JsonObject
        {
            ["url"] = Url,
            ["pin"] = Pin,
            ["picked"] = new JsonObject(Picked.Select(kv => KeyValuePair.Create(kv.Key, (JsonNode?)kv.Value))),
            ["lend"] = new JsonObject(Lend.Select(kv => KeyValuePair.Create(kv.Key, (JsonNode?)kv.Value.DeepClone()))),
            ["tools"] = new JsonObject(Tools.Select(kv => KeyValuePair.Create(kv.Key, (JsonNode?)kv.Value))),
        };
        var tmp = FilePath() + ".new";
        File.WriteAllText(tmp, d.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        File.Move(tmp, FilePath(), overwrite: true);
    }
}
