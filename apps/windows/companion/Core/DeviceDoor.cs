using System.Formats.Tar;
using System.Text.Json.Nodes;

namespace Companion;

/// <summary>
/// The door the sync speaks through, for a person's machine: the spaces to
/// hold are the ones picked here that the person may still read (read-only
/// where their access is read), and what comes down is cut to the paths
/// Windows can hold, the rest said (LeftOut).
/// </summary>
public sealed class DeviceDoor
{
    public Door Door { get; }
    public Dictionary<string, string> Picked { get; }
    public bool TooOld { get; set; }
    public Dictionary<string, string> Access { get; } = new(StringComparer.Ordinal);
    public Dictionary<string, Dictionary<string, string>> LeftOut { get; } = new(StringComparer.Ordinal);
    public string Error { get; private set; } = "";

    public DeviceDoor(string url, string token, string pin, Dictionary<string, string> picked)
    {
        Door = new Door(url, token, pin);
        foreach (var (k, v) in Update.Headers()) Door.Headers[k] = v;
        Picked = new Dictionary<string, string>(picked, StringComparer.Ordinal);
    }

    void Note(int st, JsonObject r)
    {
        if (st == 426)
        {
            TooOld = true;
            Error = (string?)r["error"] ?? "update the app";
        }
    }

    /// <summary>Which spaces this machine holds, each at its revision.</summary>
    public (int, JsonObject) Projects()
    {
        var (st, r) = Door.Call("projects", new JsonObject());
        Note(st, r);
        if (st != 200)
        {
            Error = (string?)r["error"] ?? $"the controller answered {st}";
            return (st, r);
        }
        var tooNew = Update.ControllerTooOld(r);
        if (tooNew.Length > 0)
        {
            Error = tooNew;
            return (409, new JsonObject { ["error"] = tooNew });
        }
        Error = "";
        var mine = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        foreach (var p in r["projects"] as JsonArray ?? new JsonArray())
            if (p is JsonObject o && (string?)o["project"] is string n) mine[n] = o;
        Access.Clear();
        var want = new JsonObject();
        var reads = new JsonObject();
        foreach (var n in Picked.Keys)
        {
            if (!mine.TryGetValue(n, out var row)) continue;
            var access = (string?)row["access"] ?? "";
            Access[n] = access;
            if (access == "rw") want[n] = (long?)row["rev"] ?? 0;
            else if (access == "r") reads[n] = (long?)row["rev"] ?? 0;
        }
        return (200, new JsonObject { ["mode"] = "sync", ["projects"] = want, ["reads"] = reads });
    }

    /// <summary>The sync's own verb, with what comes down cut to what Windows holds.</summary>
    public (int, JsonObject) Sync(JsonObject body, int timeout = 30)
    {
        var (st, r) = Door.Call("sync", body, timeout);
        Note(st, r);
        if (st != 200) return (st, r);
        var project = (string?)body["project"] ?? "";
        var key = r.ContainsKey("files") ? "files" : r.ContainsKey("changes") ? "changes" : "";
        if (key.Length == 0 || r[key] is not JsonArray rows) return (st, r);
        var paths = rows.OfType<JsonArray>().Select(a => (string?)a[0] ?? "").ToList();
        var (kept, left) = Names.Held(paths);
        if (key == "files") LeftOut[project] = left;
        else
        {
            if (!LeftOut.TryGetValue(project, out var had)) LeftOut[project] = had = new(StringComparer.Ordinal);
            foreach (var (k, v) in left) had[k] = v;
        }
        r[key] = new JsonArray(rows.OfType<JsonArray>().Where(a => kept.Contains((string?)a[0] ?? "")).Select(a => (JsonNode)a.DeepClone()).ToArray());
        return (st, r);
    }

    /// <summary>One more path left out of a space's copy, with why.</summary>
    public void LeaveOut(string project, string rel, string why)
    {
        if (!LeftOut.TryGetValue(project, out var had)) LeftOut[project] = had = new(StringComparer.Ordinal);
        had[rel] = why;
    }

    public (int, string) Fetch(string path, string dest, int timeout = 600)
    {
        var (code, why) = Door.Fetch(path, dest, timeout);
        if (code == 200 && path.StartsWith("sync-tar?", StringComparison.Ordinal)) DropUnheld(dest);
        return (code, why);
    }

    public (int, JsonObject) Upload(string path, string? src, int timeout = 600) => Door.Upload(path, src, timeout);

    static bool IsFile(TarEntry m) => m.EntryType is TarEntryType.RegularFile or TarEntryType.V7RegularFile;

    /// <summary>The first copy's archive, rewritten without the members Windows
    /// cannot hold and without anything but files and folders, a link above all.</summary>
    static void DropUnheld(string tarPath)
    {
        var names = new List<string>();
        var other = false;
        using (var f = File.OpenRead(tarPath))
        using (var t = new TarReader(f))
        {
            TarEntry? m;
            while ((m = t.GetNextEntry()) != null)
            {
                if (IsFile(m)) names.Add(m.Name);
                else if (m.EntryType != TarEntryType.Directory) other = true;
            }
        }
        var (kept, left) = Names.Held(names);
        if (left.Count == 0 && !other) return;
        var tmp = tarPath + ".held";
        using (var f = File.OpenRead(tarPath))
        using (var t = new TarReader(f))
        using (var o = File.Create(tmp))
        using (var w = new TarWriter(o, TarEntryFormat.Pax))
        {
            TarEntry? m;
            while ((m = t.GetNextEntry(copyData: true)) != null)
                if (m.EntryType == TarEntryType.Directory || (IsFile(m) && kept.Contains(m.Name))) w.WriteEntry(m);
        }
        File.Move(tmp, tarPath, overwrite: true);
    }
}
