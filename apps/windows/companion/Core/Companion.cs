using System.Text.Json.Nodes;

namespace Companion;

/// <summary>
/// One person's machine kept in step: the sync's loop, a long poll per space
/// that wakes it the moment the space moves, what this PC lends, and a look
/// for a newer app at start and once a day. Several spaces at once, each in
/// its own folder with its own record.
/// </summary>
public sealed class CompanionCore
{
    const int PollWait = 25;
    const int PollHeld = 10;        // seconds before a change the sync has not taken is asked for again
    static readonly TimeSpan UpdateEvery = TimeSpan.FromHours(24);

    public DeviceDoor Door { get; }
    public FolderSync Sync { get; }
    public Dictionary<string, string> Picked { get; }
    public Dictionary<string, JsonObject> Lend { get; }
    /// <summary>Who answers an ask to use this PC: the window, or nobody from a command line.</summary>
    public Func<JsonObject, bool>? Asker { get; set; }
    public List<string> LentLog { get; } = new();
    public JsonObject UpdateSaid { get; private set; } = new();
    public event Action<string>? Said;
    /// <summary>A bell ask that waits on this person, raised once each.</summary>
    public event Action<JsonObject>? Asked;

    readonly Lender _lender = new();
    readonly CancellationTokenSource _stop = new();
    readonly AutoResetEvent _look = new(false);

    public CompanionCore(string url, string token, Dictionary<string, string> picked, string dataDir, string pin = "",
                         Dictionary<string, JsonObject>? lend = null)
    {
        Directory.CreateDirectory(dataDir);
        Picked = new Dictionary<string, string>(picked, StringComparer.Ordinal);
        Lend = (lend ?? new()).Where(kv => Picked.ContainsKey(kv.Key)).ToDictionary(kv => kv.Key, kv => kv.Value, StringComparer.Ordinal);
        Door = new DeviceDoor(url, token, pin, Picked);
        Sync = new FolderSync(Door, dataDir, Picked) { Log = s => Said?.Invoke(s) };
        Door.Kept = Sync.Kept;
    }

    public void Start()
    {
        Sync.Start();
        Spawn("updates", Updates);
        Spawn("asks", Asks);
        if (Lend.Count > 0) Spawn("lending", Lending);
        foreach (var name in Picked.Keys) Spawn($"poll-{name}", () => Poll(name));
    }

    static void Spawn(string name, Action body) => new Thread(() => body()) { IsBackground = true, Name = name }.Start();

    public void Stop()
    {
        _stop.Cancel();
        Sync.Stop();
        _look.Set();
    }

    /// <summary>A long poll on the space, nudging the sync when it moves. Once
    /// it has nudged, it asks again when the sync has moved, or after PollHeld
    /// where the sync holds a change (one changed here too, a file it cannot
    /// write), so a held change is not asked for in a spin.</summary>
    void Poll(string name)
    {
        while (!_stop.IsCancellationRequested)
        {
            var rev = Sync.RevOf(name);
            var (st, r) = Door.Door.Call("sync", new JsonObject { ["action"] = "since", ["project"] = name, ["rev"] = rev, ["wait"] = PollWait }, PollWait + 15);
            if (st == 200 && ((r["changes"] is JsonArray a && a.Count > 0) || Json.Truthy(r["reset"])))
            {
                Sync.Nudge([name]);
                var end = Environment.TickCount64 + PollHeld * 1000;
                while (Sync.RevOf(name) == rev && Environment.TickCount64 < end && !_stop.Token.WaitHandle.WaitOne(200)) { }
            }
            else if (st != 200) _stop.Token.WaitHandle.WaitOne(10_000);
        }
    }

    /// <summary>What sessions ask of this PC, each run on its own thread.</summary>
    void Lending()
    {
        var lent = new JsonObject();
        foreach (var (p, c) in Lend)
        {
            var v = Lender.LentVerbs(c);
            if (v.Count > 0) lent[p] = new JsonArray(v.Select(x => (JsonNode)x).ToArray());
        }
        while (lent.Count > 0 && !_stop.IsCancellationRequested)
        {
            var (st, r) = Door.Door.Call("pc-work", new JsonObject { ["projects"] = lent.DeepClone(), ["wait"] = PollWait }, PollWait + 15);
            if (st != 200)
            {
                _stop.Token.WaitHandle.WaitOne(10_000);
                continue;
            }
            foreach (var req in (r["work"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
            {
                var one = (JsonObject)req.DeepClone();
                Spawn("lend-one", () => LendOne(one));
            }
        }
    }

    void LendOne(JsonObject req)
    {
        JsonObject outp;
        var project = (string?)req["project"] ?? "";
        if ((string?)req["mode"] == "ask" && !(Asker != null && Asker(req)))
            outp = new JsonObject { ["ok"] = false, ["refused"] = true,
                                    ["text"] = Asker != null ? "" : "this PC runs the companion without a window, so nobody was there to say yes" };
        else
        {
            try
            {
                outp = _lender.Run(req, Lend.GetValueOrDefault(project) ?? new JsonObject(), Picked.GetValueOrDefault(project) ?? "");
            }
            catch (Exception e)
            {
                outp = new JsonObject { ["ok"] = false, ["text"] = $"{e.GetType().Name}: {e.Message}" };
            }
        }
        var word = (bool?)outp["refused"] == true ? "refused" : (bool?)outp["ok"] == true ? "done" : "failed";
        lock (LentLog)
        {
            LentLog.Insert(0, $"{(string?)req["verb"]} for {project}: {word}");
            if (LentLog.Count > 20) LentLog.RemoveRange(20, LentLog.Count - 20);
        }
        outp["id"] = (string?)req["id"];
        Door.Door.Call("pc-result", outp, 120);
    }

    /// <summary>The bell's asks that wait on this person, looked at every
    /// fifteen seconds, each new one raised once. A controller without the
    /// verb, or a person with nothing to answer, raises none.</summary>
    void Asks()
    {
        var seen = new HashSet<long>();
        while (!_stop.IsCancellationRequested)
        {
            var (st, r) = Door.Door.Call("asks", new JsonObject());
            if (st == 200)
                foreach (var a in (r["asks"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
                    if ((long?)a["id"] is long id && seen.Add(id)) Asked?.Invoke((JsonObject)a.DeepClone());
            _stop.Token.WaitHandle.WaitOne(st == 200 ? 15_000 : 120_000);
        }
    }

    /// <summary>The person's answer to a bell ask: "" when it was taken, else why not.</summary>
    public string Answer(long id, bool allow)
    {
        var (st, r) = Door.Door.Call("ask", new JsonObject { ["id"] = id, ["allow"] = allow });
        return st == 200 ? "" : (string?)r["error"] ?? $"the controller answered {st}";
    }

    void Updates()
    {
        while (!_stop.IsCancellationRequested)
        {
            try
            {
                UpdateSaid = Update.Check(Door.Door);
            }
            catch (Exception e)
            {
                UpdateSaid = new JsonObject { ["said"] = $"the update check failed: {e.GetType().Name}: {e.Message}" };
            }
            if (UpdateSaid["pending"] != null) Said?.Invoke($"{(string?)UpdateSaid["pending"]} is fetched and starts next time");
            _look.WaitOne(UpdateEvery);
        }
    }

    /// <summary>Each space's state, what Windows could not hold, the door's own
    /// trouble, and an update waiting for a restart.</summary>
    public JsonObject Status()
    {
        var st = Sync.Status();
        if (Door.TooOld && UpdateSaid["pending"] == null)
        {
            Door.TooOld = false;
            _look.Set();
        }
        var projects = new JsonObject();
        foreach (var n in Picked.Keys)
        {
            var row = new JsonObject { ["ready"] = false, ["access"] = Door.Access.GetValueOrDefault(n) ?? "" };
            if (st.TryGetValue(n, out var s))
            {
                row["ready"] = s.Ready;
                row["rev"] = s.Rev;
                row["copying"] = s.Copying;
                row["pending"] = s.Pending;
                row["error"] = s.Error;
            }
            var left = new JsonObject();
            if (Door.LeftOut.TryGetValue(n, out var lo)) foreach (var (k, v) in lo) left[k] = v;
            row["left_out"] = left;
            projects[n] = row;
        }
        JsonArray lent;
        lock (LentLog) lent = new JsonArray(LentLog.Select(x => (JsonNode)x).ToArray());
        return new JsonObject { ["error"] = Door.Error, ["update"] = UpdateSaid.DeepClone(), ["lent"] = lent, ["projects"] = projects };
    }

    /// <summary>The conflict copies in the picked folders.</summary>
    public List<string> Conflicts()
    {
        var outp = new List<string>();
        foreach (var top in Picked.Values)
        {
            if (!Directory.Exists(top)) continue;
            try { outp.AddRange(Directory.EnumerateFiles(top, "*.conflict-*", SearchOption.AllDirectories)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
        return outp;
    }

    /// <summary>Trade the person's name and password, once, for a device token:
    /// {token, device, account, pin} or {error}. What the controller is held
    /// to is learned first (Door.Learn), on connections that carry nothing,
    /// and the one that carries the password is held to it.</summary>
    public static JsonObject SignIn(string url, string username, string password, string name, string pin = "")
    {
        var https = url.StartsWith("https://", StringComparison.OrdinalIgnoreCase);
        const string plain = "that address answers in plain HTTP, not HTTPS: use http:// in front of it (https:// is for an address behind nginx with a certificate)";
        if (pin.Length == 0)
        {
            try
            {
                pin = Companion.Door.Learn(url);
            }
            catch (System.Security.Authentication.AuthenticationException)
            {
                // No handshake at all, where any key would have been taken:
                // what answered does not speak TLS.
                return new JsonObject { ["error"] = plain };
            }
            catch (Exception e) when (e is IOException or System.Net.Sockets.SocketException or AggregateException)
            {
                var inner = e is AggregateException a ? a.InnerException ?? e : e;
                return new JsonObject { ["error"] = $"{inner.GetType().Name}: {inner.Message}" };
            }
            if (https && pin.Length == 0)
                return new JsonObject { ["error"] = "the controller's key could not be read, so nothing was sent to it" };
        }
        var door = new Door(url, "", pin);
        foreach (var (k, v) in Update.Headers()) door.Headers[k] = v;
        var (st, r) = door.Call("signin", new JsonObject { ["username"] = username, ["password"] = password, ["name"] = name, ["kind"] = "pc" });
        if (st != 200)
        {
            var said = (string?)r["error"] ?? $"the controller answered {st}";
            if (https && st == 0 && said.Contains("SSL", StringComparison.OrdinalIgnoreCase)) said = plain;
            return new JsonObject { ["error"] = said };
        }
        r["pin"] = pin;
        return r;
    }
}
