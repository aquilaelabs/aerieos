using System.Formats.Tar;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Companion;

/// <summary>What a file was when the two copies last agreed, or is now:
/// its size, its time (ns since 1970), its mode (0 where the system keeps
/// none) and a relative link's target ("" for a file).</summary>
public readonly record struct Entry(long Size, long MtimeNs, int Mode, string Link);

/// <summary>One kept space: its record (the revision this copy caught up to
/// and every file as it was when the two last agreed), kept in the data
/// folder, as the node agent keeps it, so the two read each other's.</summary>
public sealed class SyncProject
{
    public string Name { get; }
    public string RecordPath { get; }
    public bool ReadOnly { get; set; }
    public long Rev { get; set; }
    public bool Ready { get; set; }
    public Dictionary<string, (string Sha, Entry E)> Files { get; set; } = new(StringComparer.Ordinal);
    public Dictionary<string, Entry?> Moving { get; set; } = new(StringComparer.Ordinal);
    public double PulledAt { get; set; }
    public bool Hinted { get; set; }
    public int Copying { get; set; }
    public string Error { get; set; } = "";

    public SyncProject(string name, string recordPath, bool ro)
    {
        Name = name;
        RecordPath = recordPath;
        ReadOnly = ro;
        try
        {
            if (JsonNode.Parse(File.ReadAllText(recordPath)) is JsonObject d)
            {
                Rev = (long?)d["rev"] ?? 0;
                Ready = Json.Truthy(d["ready"]);
                if (d["files"] is JsonObject fs)
                    foreach (var (rel, row) in fs)
                        if (row is JsonArray a && a.Count >= 5)
                            Files[rel] = ((string?)a[0] ?? "", new Entry((long?)a[1] ?? 0, (long?)a[2] ?? 0, (int?)a[3] ?? 0, (string?)a[4] ?? ""));
            }
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException or InvalidOperationException or FormatException) { }
    }

    public void Save()
    {
        var files = new JsonObject();
        foreach (var (rel, (sha, e)) in Files)
            files[rel] = new JsonArray(sha, e.Size, e.MtimeNs, e.Mode, e.Link);
        var d = new JsonObject { ["rev"] = Rev, ["ready"] = Ready, ["files"] = files };
        var tmp = RecordPath + ".new";
        File.WriteAllText(tmp, d.ToJsonString());
        File.Move(tmp, RecordPath, overwrite: true);
    }
}

/// <summary>
/// A folder on this machine kept in step with a space, both ways, by the
/// node agent's own sync spoken through the device door: the space's
/// files as they were when the two last agreed; a file whose size, time or
/// mode differs was changed here and, once it has held still for a tick,
/// goes up naming the hash it was changed from; what the controller has
/// that is newer comes down. When the controller had already taken another
/// version, it keeps that one and ours beside it as a conflict copy, and
/// the one it kept is fetched here so the two copies agree again.
/// </summary>
public sealed class FolderSync
{
    static readonly HashSet<string> SkipDirs = new(StringComparer.Ordinal)
    {
        "node_modules", ".gradle", "__pycache__", ".venv", "venv", ".next", ".cache", ".bb-map",
        ".pytest_cache", ".mypy_cache", ".ruff_cache",
    };
    static readonly string[] SkipUnder = [".claude/worktrees"];
    public const string Tmp = ".bbsync-";
    const long MaxFile = 512L * 1024 * 1024;
    const int GoneEach = 500;
    const double PullEvery = 120.0;
    const double AskEvery = 30.0;

    readonly DeviceDoor _door;
    readonly string _dataDir;
    readonly object _lock = new();
    readonly AutoResetEvent _wake = new(false);
    double _askedAt = -1e9;
    Thread? _thread;
    volatile bool _stopped;

    public Dictionary<string, string> Picked { get; }
    public Dictionary<string, SyncProject> Projects { get; } = new(StringComparer.Ordinal);
    public Action<string>? Log { get; set; }

    public FolderSync(DeviceDoor door, string dataDir, Dictionary<string, string> picked)
    {
        _door = door;
        _dataDir = dataDir;
        Picked = new Dictionary<string, string>(picked, StringComparer.Ordinal);
    }

    static double Now() => Environment.TickCount64 / 1000.0;

    public void Start()
    {
        if (_thread != null) return;
        _thread = new Thread(Run) { IsBackground = true, Name = "sync" };
        _thread.Start();
    }

    public void Stop()
    {
        _stopped = true;
        _wake.Set();
    }

    /// <summary>A long poll said these spaces moved.</summary>
    public void Nudge(IEnumerable<string> moved)
    {
        lock (_lock)
            foreach (var n in moved)
                if (Projects.TryGetValue(n, out var p)) p.Hinted = true;
        _wake.Set();
    }

    /// <summary>The revision a space's copy has caught up to, 0 before its first copy.</summary>
    public long RevOf(string name)
    {
        lock (_lock) return Projects.TryGetValue(name, out var p) && p.Ready ? p.Rev : 0;
    }

    /// <summary>The paths a space's copy holds: its records and what waits to
    /// go up. Asked by the door on the sync's own thread.</summary>
    public IEnumerable<string> Kept(string name)
    {
        SyncProject? p;
        lock (_lock) Projects.TryGetValue(name, out p);
        return p == null ? new List<string>() : p.Files.Keys.Concat(p.Moving.Keys).ToList();
    }

    public Dictionary<string, (bool Ready, long Rev, int Copying, int Pending, string Error)> Status()
    {
        lock (_lock)
            return Projects.ToDictionary(kv => kv.Key, kv => (kv.Value.Ready, kv.Value.Rev, kv.Value.Copying, kv.Value.Moving.Count, kv.Value.Error));
    }

    void Run()
    {
        while (!_stopped)
        {
            try
            {
                Step();
            }
            catch (Exception e)
            {
                Log?.Invoke($"sync: {e.GetType().Name}: {e.Message}");
                _wake.WaitOne(5000);
            }
            _wake.WaitOne(1000);
        }
    }

    string RecordDir()
    {
        var d = Path.Combine(_dataDir, "sync");
        Directory.CreateDirectory(d);
        return d;
    }

    string RecordOf(string name) => Path.Combine(RecordDir(), name.Replace("/", "%") + ".json");

    public string Top(string name) => Picked.TryGetValue(name, out var f) ? f : Path.Combine(_dataDir, name);

    public void Step()
    {
        var now = Now();
        if (now - _askedAt > AskEvery)
        {
            var (st, r) = _door.Projects();
            if (st != 200) return;
            _askedAt = now;
            var want = (r["projects"] as JsonObject)?.ToDictionary(kv => kv.Key, kv => (long?)kv.Value ?? 0) ?? new();
            var reads = (r["reads"] as JsonObject)?.ToDictionary(kv => kv.Key, kv => (long?)kv.Value ?? 0) ?? new();
            var all = new Dictionary<string, long>(StringComparer.Ordinal);
            foreach (var (n, v) in reads) if (!want.ContainsKey(n)) all[n] = v;
            foreach (var (n, v) in want) all[n] = v;
            lock (_lock)
            {
                foreach (var name in all.Keys)
                {
                    if (!Projects.ContainsKey(name))
                    {
                        Projects[name] = new SyncProject(name, RecordOf(name), !want.ContainsKey(name));
                        Log?.Invoke($"sync: {name} is kept in {Top(name)}" + (want.ContainsKey(name) ? "" : ", read-only"));
                    }
                    Projects[name].ReadOnly = !want.ContainsKey(name);
                }
                foreach (var name in Projects.Keys.ToList())
                    if (!all.ContainsKey(name)) Projects.Remove(name);
                foreach (var (name, rev) in all)
                    if (rev != Projects[name].Rev) Projects[name].Hinted = true;
            }
        }
        List<SyncProject> list;
        lock (_lock) list = Projects.Values.ToList();
        foreach (var p in list) One(p);
    }

    void One(SyncProject p)
    {
        var top = Top(p.Name);
        var started = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;
        if (!p.Ready)
        {
            FirstCopy(p, top);
            if (!p.Ready)
            {
                Say(p, top, started);
                return;
            }
        }
        if (!p.ReadOnly) Push(p, top);
        if (p.Hinted || Now() - p.PulledAt > PullEvery) Pull(p, top);
        Say(p, top, started);
    }

    /// <summary>This space's state, in a file inside it a session's aerie reads.</summary>
    void Say(SyncProject p, string top, double started)
    {
        if (!Directory.Exists(top)) return;
        var git = Path.Combine(top, ".git");
        var f = Path.Combine(Directory.Exists(git) ? git : top, ".bbsync-state");
        try
        {
            var d = new JsonObject { ["rev"] = p.Rev, ["pending"] = p.Moving.Count, ["started"] = started, ["ready"] = p.Ready, ["error"] = p.Error };
            File.WriteAllText(f + ".new", d.ToJsonString());
            File.Move(f + ".new", f, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    // -- what is synced ----------------------------------------------------------

    public static bool RelHeld(string rel) =>
        rel.Length > 0 && !rel.Contains('\0') && !rel.StartsWith('/') && rel.Split('/').All(x => x is not ("" or "." or ".."));

    /// <summary>The first folder on the way from top down to rel that is a
    /// link here (a junction too), or "": what is written or removed at a
    /// path goes where the path says only when every folder above it is a
    /// real one.</summary>
    public static string LinkAbove(string top, string rel)
    {
        var cur = top;
        var parts = rel.Split('/');
        for (var i = 0; i < parts.Length - 1; i++)
        {
            cur = Path.Combine(cur, parts[i]);
            var dir = new DirectoryInfo(cur);
            if ((dir.Exists ? dir.LinkTarget : new FileInfo(cur).LinkTarget) != null) return cur;
        }
        return "";
    }

    /// <summary>Refuse a path that is not inside the tree, by its spelling or
    /// by a link on its way.</summary>
    public static void HeldHere(string top, string rel)
    {
        if (!RelHeld(rel)) throw new IOException($"{rel} is not a path inside the tree");
        var link = LinkAbove(top, rel);
        if (link.Length > 0) throw new IOException($"{rel}: {link} is a link, so nothing is written or removed under it");
    }

    public static bool Skipped(string rel)
    {
        if (!RelHeld(rel)) return true;
        var parts = rel.Split('/');
        if (parts.Take(parts.Length - 1).Any(SkipDirs.Contains) || SkipDirs.Contains(parts[^1])) return true;
        if (SkipUnder.Any(u => rel == u || rel.StartsWith(u + "/", StringComparison.Ordinal))) return true;
        if (parts[^1].StartsWith(Tmp, StringComparison.Ordinal)) return true;
        return parts.Contains(".git") && parts[^1].EndsWith(".lock", StringComparison.Ordinal);
    }

    static long MtimeNs(FileSystemInfo i) => (i.LastWriteTimeUtc - DateTime.UnixEpoch).Ticks * 100;

    public static Entry? EntryOf(string path)
    {
        FileSystemInfo info = new FileInfo(path);
        if (!info.Exists)
        {
            var di = new DirectoryInfo(path);
            if (!di.Exists || di.LinkTarget == null) return null;
            info = di;
        }
        if (info.LinkTarget is string t)
            return Path.IsPathRooted(t) ? null : new Entry(0, MtimeNs(info), 0x1FF, t.Replace('\\', '/'));
        var fi = (FileInfo)info;
        if (fi.Length > MaxFile) return null;
        var mode = OperatingSystem.IsWindows() ? 0 : (int)File.GetUnixFileMode(path) & 0xFFF;
        return new Entry(fi.Length, MtimeNs(fi), mode, "");
    }

    public static string ShaFile(string path)
    {
        using var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        return Convert.ToHexStringLower(SHA256.HashData(f));
    }

    public static string LinkSha(string target) => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes("link:" + target)));

    /// <summary>{rel: entry} for everything synced under root.</summary>
    public static Dictionary<string, Entry> Walk(string root)
    {
        var outp = new Dictionary<string, Entry>(StringComparer.Ordinal);
        if (!Directory.Exists(root)) return outp;
        var stack = new Stack<(string Dir, string Rel)>();
        stack.Push((root, ""));
        while (stack.Count > 0)
        {
            var (dir, rd) = stack.Pop();
            IEnumerable<FileSystemInfo> items;
            try { items = new DirectoryInfo(dir).EnumerateFileSystemInfos().ToList(); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { continue; }
            foreach (var x in items)
            {
                var rel = rd + x.Name;
                if (x is DirectoryInfo d && d.LinkTarget == null)
                {
                    if (!Skipped(rel + "/_")) stack.Push((d.FullName, rel + "/"));
                    continue;
                }
                if (Skipped(rel)) continue;
                var e = EntryOf(x.FullName);
                if (e != null) outp[rel] = e.Value;
            }
        }
        return outp;
    }

    // -- down ----------------------------------------------------------------------

    static void MkDirs(string top, string relDir)
    {
        Directory.CreateDirectory(relDir.Length == 0 ? top : Path.Combine(top, relDir.Replace('/', Path.DirectorySeparatorChar)));
    }

    static string Local(string top, string rel) => Path.Combine(top, rel.Replace('/', Path.DirectorySeparatorChar));

    string Fetch(SyncProject p, string top, string rel, int mode)
    {
        HeldHere(top, rel);
        var cut = rel.LastIndexOf('/');
        var d = cut < 0 ? "" : rel[..cut];
        var name = cut < 0 ? rel : rel[(cut + 1)..];
        MkDirs(top, d);
        var tmp = Local(top, (d.Length > 0 ? d + "/" : "") + Tmp + name);
        var q = $"sync-file?project={Uri.EscapeDataString(p.Name)}&path={Uri.EscapeDataString(rel)}";
        var (code, why) = _door.Fetch(q, tmp);
        if (code != 200)
        {
            try { File.Delete(tmp); } catch (IOException) { }
            throw new IOException(code != 0 ? $"{rel}: the controller answered {code}" : $"{rel} was not fetched: {why}");
        }
        var got = ShaFile(tmp);
        if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(tmp, (UnixFileMode)(mode == 0 ? 0x1A4 : mode));
        var dest = Local(top, rel);
        if (Directory.Exists(dest))
        {
            File.Delete(tmp);
            throw new IOException($"{rel} is a directory here");
        }
        File.Move(tmp, dest, overwrite: true);
        return got;
    }

    /// <summary>No link is made on a person's machine: where the controller
    /// has one, nothing is kept at its path here (a file it took the place
    /// of goes), and the path is said among what was left out. A link is the
    /// one thing in a tree that can point out of it, and Windows seldom lets
    /// an app make one.</summary>
    void NoLink(SyncProject p, string top, string rel)
    {
        HeldHere(top, rel);
        var dest = Local(top, rel);
        if (File.Exists(dest) || new FileInfo(dest).LinkTarget != null) File.Delete(dest);
        _door.LeaveOut(p.Name, rel, $"{rel} is a link, which this app does not make");
    }

    static void Agree(SyncProject p, string top, string rel, string sha)
    {
        var e = EntryOf(Local(top, rel));
        if (e == null) p.Files.Remove(rel);
        else p.Files[rel] = (sha, e.Value);
    }

    void FirstCopy(SyncProject p, string top)
    {
        var (st, r) = _door.Sync(new JsonObject { ["action"] = "state", ["project"] = p.Name }, 300);
        if (st != 200)
        {
            p.Error = (string?)r["error"] ?? $"the controller answered {st}";
            return;
        }
        var rows = r["files"] as JsonArray ?? new JsonArray();
        p.Copying = rows.Count;
        var here = Walk(top);
        p.Files = new(StringComparer.Ordinal);
        if (here.Count == 0 && rows.Count > 0)
        {
            try
            {
                Unpack(p, top);
            }
            catch (Exception e) when (e is IOException or InvalidDataException or FormatException or UnauthorizedAccessException)
            {
                Log?.Invoke($"sync: {p.Name}: the whole-space download failed ({e.Message}); fetching file by file");
            }
            here = Walk(top);
            foreach (var (rel, e) in here)
            {
                try { p.Files[rel] = (e.Link.Length > 0 ? LinkSha(e.Link) : ShaFile(Local(top, rel)), e); }
                catch (IOException) { }
            }
        }
        foreach (var row in rows)
        {
            if (row is not JsonArray a || a.Count < 6) continue;
            var rel = (string?)a[0] ?? "";
            var sha = (string?)a[1] ?? "";
            var mode = (int?)a[3] ?? 0;
            var link = (string?)a[4] ?? "";
            if (Skipped(rel) || p.Files.ContainsKey(rel))
            {
                p.Copying--;
                continue;
            }
            here.TryGetValue(rel, out var e);
            var has = here.ContainsKey(rel);
            try
            {
                if (link.Length > 0)
                {
                    if (!has) { NoLink(p, top, rel); Agree(p, top, rel, sha); }
                    else if (e.Link == link) p.Files[rel] = (sha, e);
                    else if (p.ReadOnly) { NoLink(p, top, rel); Agree(p, top, rel, sha); }
                }
                else if (!has) Agree(p, top, rel, Fetch(p, top, rel, mode));
                else if (e.Link.Length == 0 && ShaFile(Local(top, rel)) == sha) p.Files[rel] = (sha, e);
                else if (p.ReadOnly) Agree(p, top, rel, Fetch(p, top, rel, mode));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                p.Error = ex.Message.Length > 200 ? ex.Message[..200] : ex.Message;
                return;
            }
            p.Copying--;
        }
        p.Rev = (long?)r["rev"] ?? 0;
        p.Ready = true;
        p.Error = "";
        p.Copying = 0;
        p.PulledAt = Now();
        p.Save();
        Log?.Invoke($"sync: {p.Name} copied ({rows.Count} files at revision {p.Rev})");
    }

    void Unpack(SyncProject p, string top)
    {
        var tmp = Path.Combine(RecordDir(), "." + p.Name.Replace("/", "%") + ".tar");
        try
        {
            var (code, why) = _door.Fetch($"sync-tar?project={Uri.EscapeDataString(p.Name)}", tmp, 3600);
            if (code != 200) throw new IOException($"the controller answered {code} {why}");
            MkDirs(top, "");
            using var f = File.OpenRead(tmp);
            using var tar = new TarReader(f);
            TarEntry? m;
            while ((m = tar.GetNextEntry()) != null)
            {
                var name = m.Name.TrimEnd('/');
                if (name.StartsWith('/') || name.Split('/').Contains("..") || Skipped(name)) continue;
                // Files and folders only: a link in the archive is not made
                // here, and nothing is laid out under one that is here.
                if (LinkAbove(top, name + "/_").Length > 0) continue;
                if (m.EntryType == TarEntryType.Directory)
                {
                    MkDirs(top, name);
                    continue;
                }
                if (m.EntryType is not (TarEntryType.RegularFile or TarEntryType.V7RegularFile)) continue;
                var cut = name.LastIndexOf('/');
                var d = cut < 0 ? "" : name[..cut];
                MkDirs(top, d);
                var dest = Local(top, name);
                var part = Local(top, (d.Length > 0 ? d + "/" : "") + Tmp + Path.GetFileName(dest));
                using (var o = new FileStream(part, FileMode.Create, FileAccess.Write, FileShare.None))
                    m.DataStream?.CopyTo(o);
                if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(part, (UnixFileMode)((int)m.Mode & 0xFFF) == 0 ? (UnixFileMode)0x1A4 : (UnixFileMode)((int)m.Mode & 0xFFF));
                File.Move(part, dest, overwrite: true);
            }
        }
        finally
        {
            try { File.Delete(tmp); } catch (IOException) { }
        }
    }

    void Pull(SyncProject p, string top)
    {
        p.Hinted = false;
        var (st, r) = _door.Sync(new JsonObject { ["action"] = "since", ["project"] = p.Name, ["rev"] = p.Rev }, 60);
        if (st != 200)
        {
            p.Error = (string?)r["error"] ?? $"the controller answered {st}";
            return;
        }
        p.PulledAt = Now();
        if (Json.Truthy(r["reset"]))
        {
            p.Ready = false;
            p.Save();
            return;
        }
        var held = new List<string>();
        var moved = false;
        foreach (var row in r["changes"] as JsonArray ?? new JsonArray())
        {
            if (row is not JsonArray a || a.Count < 6) continue;
            var rel = (string?)a[0] ?? "";
            var sha = (string?)a[1] ?? "";
            var mode = (int?)a[3] ?? 0;
            var link = (string?)a[4] ?? "";
            var gone = Json.Truthy(a[5]);
            if (Skipped(rel)) continue;
            var path = Local(top, rel);
            var e = EntryOf(path);
            var hasRec = p.Files.TryGetValue(rel, out var rec);
            var clean = (e == null && !hasRec) || (hasRec && e != null && rec.E == e.Value);
            if (!clean && !p.ReadOnly)
            {
                held.Add(rel);
                continue;
            }
            if (!gone && hasRec && rec.Sha == sha && e != null) continue;
            moved = true;
            try
            {
                if (gone)
                {
                    if (e != null)
                    {
                        HeldHere(top, rel);
                        File.Delete(path);
                    }
                    p.Files.Remove(rel);
                }
                else if (link.Length > 0)
                {
                    NoLink(p, top, rel);
                    Agree(p, top, rel, sha);
                }
                else Agree(p, top, rel, Fetch(p, top, rel, mode));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                p.Error = ex.Message.Length > 200 ? ex.Message[..200] : ex.Message;
                held.Add(rel);
            }
        }
        if (held.Count == 0)
        {
            var rev = (long?)r["rev"] ?? p.Rev;
            moved |= p.Rev != rev;
            p.Rev = rev;
            p.Error = "";
        }
        else p.Hinted = true;
        if (moved) p.Save();
    }

    // -- up ------------------------------------------------------------------------

    void Push(SyncProject p, string top)
    {
        var now = Walk(top);
        var looked = new Dictionary<string, Entry?>(StringComparer.Ordinal);
        foreach (var rel in p.Files.Keys) if (!now.ContainsKey(rel)) looked[rel] = null;
        foreach (var (rel, e) in now) looked[rel] = e;
        var moved = new Dictionary<string, Entry?>(StringComparer.Ordinal);
        foreach (var (rel, e) in looked)
        {
            var hasRec = p.Files.TryGetValue(rel, out var rec);
            if (e == null) { if (hasRec) moved[rel] = null; }
            else if (!hasRec || rec.E != e.Value) moved[rel] = e;
        }
        // A file still being written goes on the next tick: what was seen
        // moving last time must be seen the same now.
        var ready = moved.Where(kv => p.Moving.TryGetValue(kv.Key, out var was) && Nullable.Equals(was, kv.Value))
                         .ToDictionary(kv => kv.Key, kv => kv.Value, StringComparer.Ordinal);
        p.Moving = moved.Where(kv => !ready.ContainsKey(kv.Key)).ToDictionary(kv => kv.Key, kv => kv.Value, StringComparer.Ordinal);
        var changed = false;
        var gone = ready.Where(kv => kv.Value == null && p.Files.ContainsKey(kv.Key)).OrderBy(kv => kv.Key, StringComparer.Ordinal).ToList();
        if (gone.Count > 1)
        {
            changed = PutGone(p, top, gone.Select(kv => kv.Key).ToList());
            foreach (var kv in gone) ready.Remove(kv.Key);
        }
        foreach (var (rel, e) in ready.OrderBy(kv => kv.Key, StringComparer.Ordinal))
        {
            var hasRec = p.Files.TryGetValue(rel, out var rec);
            var basis = hasRec ? rec.Sha : "";
            string sha;
            try
            {
                sha = e == null ? "" : e.Value.Link.Length > 0 ? LinkSha(e.Value.Link) : ShaFile(Local(top, rel));
            }
            catch (IOException) { continue; }
            if (hasRec && e != null && sha == rec.Sha && e.Value.Mode == rec.E.Mode)
            {
                p.Files[rel] = (sha, e.Value);     // touched, not changed
                changed = true;
                continue;
            }
            bool sent;
            try
            {
                sent = Put(p, top, rel, e, basis, sha);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                p.Error = $"{rel}: {ex.Message}";
                sent = false;
            }
            if (sent) changed = true;
            else p.Moving[rel] = e;
        }
        if (changed) p.Save();
    }

    bool Put(SyncProject p, string top, string rel, Entry? e, string basis, string sha)
    {
        var q = new StringBuilder($"sync-put?project={Uri.EscapeDataString(p.Name)}&path={Uri.EscapeDataString(rel)}&base={Uri.EscapeDataString(basis)}");
        if (e == null) q.Append("&gone=1");
        else if (e.Value.Link.Length > 0) q.Append("&link=").Append(Uri.EscapeDataString(e.Value.Link));
        else if (e.Value.Mode != 0) q.Append("&mode=").Append(e.Value.Mode);
        var src = e == null || e.Value.Link.Length > 0 ? null : Local(top, rel);
        var (code, r) = _door.Upload(q.ToString(), src);
        return Took(p, top, rel, e, sha, code, r);
    }

    bool PutGone(SyncProject p, string top, List<string> gone)
    {
        var changed = false;
        for (var i = 0; i < gone.Count; i += GoneEach)
        {
            var chunk = gone.Skip(i).Take(GoneEach).ToList();
            var paths = new JsonArray(chunk.Select(rel => (JsonNode)new JsonArray(rel, p.Files[rel].Sha)).ToArray());
            var (code, r) = _door.Sync(new JsonObject { ["action"] = "gone", ["project"] = p.Name, ["paths"] = paths }, 300);
            if (code == 200 && r["results"] is JsonArray res && res.Count == chunk.Count)
            {
                for (var k = 0; k < chunk.Count; k++)
                {
                    var x = res[k] as JsonObject ?? new JsonObject();
                    if (Took(p, top, chunk[k], null, "", (int?)x["code"] ?? 0, x)) changed = true;
                    else p.Moving[chunk[k]] = null;
                }
            }
            else if (code is 200 or 400)
            {
                foreach (var rel in chunk)
                    if (Put(p, top, rel, null, p.Files[rel].Sha, "")) changed = true;
                    else p.Moving[rel] = null;
            }
            else
            {
                foreach (var rel in chunk)
                    if (Took(p, top, rel, null, "", code, r)) changed = true;
                    else p.Moving[rel] = null;
            }
        }
        return changed;
    }

    /// <summary>The controller's answer to one change sent up, taken. Whether it went.</summary>
    bool Took(SyncProject p, string top, string rel, Entry? e, string sha, int code, JsonObject r)
    {
        var path = Local(top, rel);
        if (code != 200)
        {
            var said = $"{rel}: {(string?)r["error"] ?? code.ToString()}";
            p.Error = said.Length > 200 ? said[..200] : said;
            return false;
        }
        if (Json.Truthy(r["conflict"]))
        {
            Log?.Invoke($"sync: {p.Name}/{rel} was changed on both sides; ours is kept as {(string?)r["kept_as"] ?? "(deleted here)"}");
            var cur = (string?)r["sha"] ?? "";
            try
            {
                if (cur.Length == 0)
                {
                    if (File.Exists(path))
                    {
                        HeldHere(top, rel);
                        File.Delete(path);
                    }
                    p.Files.Remove(rel);
                }
                else if ((string?)r["link"] is string link && link.Length > 0)
                {
                    NoLink(p, top, rel);
                    Agree(p, top, rel, cur);
                }
                else Agree(p, top, rel, Fetch(p, top, rel, e?.Mode ?? 0x1A4));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                p.Error = ex.Message;
            }
            p.Hinted = true;
            return true;
        }
        if (e == null) p.Files.Remove(rel);
        else p.Files[rel] = (sha, e.Value);
        p.Error = "";
        if (r["rev"] is JsonValue v && v.TryGetValue(out long rev))
        {
            if (rev == p.Rev + 1) p.Rev = rev;
            else if (rev > p.Rev) p.Hinted = true;
        }
        return true;
    }
}
