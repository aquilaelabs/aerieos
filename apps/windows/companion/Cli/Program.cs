using System.Text.Json.Nodes;
using Companion;

// The companion from a command line:
//   companion signin URL USER       sign this machine in (the password once, from
//                                   AERIE_COMPANION_PASSWORD or asked)
//   companion add SPACE FOLDER      keep a space in a folder here
//   companion remove SPACE          stop keeping it (its folder stays)
//   companion run [--once]          keep them in step; --once stops when each is copied
//   companion update                fetch a newer app from the controller, for the next start
//   companion lend SPACE VERB [-- COMMAND LINE | FILE | PORT | yes]
//                                   lend a verb to a space's sessions ({folder} is its
//                                   folder; shot, a picture of the whole screen, takes
//                                   yes); no value takes it back
//   companion signout               forget this machine's token here

static void Say(string msg) => Console.WriteLine($"companion: {msg}");

static int SignIn(string url, string user)
{
    var password = Environment.GetEnvironmentVariable("AERIE_COMPANION_PASSWORD");
    if (password == null)
    {
        Console.Write($"{user}'s AerieOS password: ");
        password = Console.ReadLine() ?? "";
    }
    var r = CompanionCore.SignIn(url, user, password, Environment.MachineName is { Length: > 0 } m ? m : "a PC");
    if (r["error"] != null)
    {
        Say((string?)r["error"] ?? "");
        return 1;
    }
    Creds.Save(new JsonObject
    {
        ["url"] = url.TrimEnd('/'), ["token"] = (string?)r["token"], ["device"] = (string?)r["device"]?["id"], ["account"] = (string?)r["account"],
    });
    var s = Settings.Load();
    s.Url = url.TrimEnd('/');
    s.Pin = (string?)r["pin"] ?? "";
    s.Save();
    Say($"signed in as {(string?)r["account"]} on {(string?)r["device"]?["name"]}" + (s.Pin.Length > 0 ? $", held to {s.Pin[..Math.Min(23, s.Pin.Length)]}" : ""));
    return 0;
}

static CompanionCore? Make()
{
    var c = Creds.Load();
    var s = Settings.Load();
    if (string.IsNullOrEmpty((string?)c["token"]))
    {
        Say("not signed in: companion signin URL USER");
        return null;
    }
    if (s.Picked.Count == 0)
    {
        Say("no space picked: companion add SPACE FOLDER");
        return null;
    }
    var core = new CompanionCore((string?)c["url"] ?? s.Url, (string?)c["token"] ?? "", s.Picked, Settings.DataDir(), s.Pin, s.Lend);
    core.Said += Say;
    return core;
}

static int Run(bool once, int timeout = 600)
{
    var core = Make();
    if (core == null) return 1;
    core.Start();
    var end = DateTime.UtcNow.AddSeconds(timeout);
    var lastError = "";
    while (true)
    {
        Thread.Sleep(1000);
        var st = core.Status();
        var err = (string?)st["error"] ?? "";
        if (err.Length > 0 && err != lastError) Say(err);
        lastError = err;
        var projects = (st["projects"] as JsonObject)!;
        if (once && projects.Count > 0 && projects.All(kv => (bool?)kv.Value?["ready"] == true))
        {
            Say("in step: " + string.Join(", ", projects.Select(kv => kv.Key).OrderBy(k => k, StringComparer.Ordinal)));
            core.Stop();
            return 0;
        }
        if (once && DateTime.UtcNow > end)
        {
            Say("not in step before the time ran out");
            return 1;
        }
    }
}

if (Update.ApplyPending(args)) return 0;
if (args.Length == 0)
{
    Console.WriteLine("companion signin URL USER | add SPACE FOLDER | remove SPACE | run [--once] | update | lend SPACE VERB [-- VALUE] | signout");
    return 2;
}
var cmd = args[0];
var rest = args[1..];
switch (cmd)
{
    case "signin" when rest.Length >= 2:
        return SignIn(rest[0], rest[1]);
    case "add" when rest.Length == 2:
    {
        var s = Settings.Load();
        s.Picked[rest[0]] = Path.GetFullPath(rest[1]);
        s.Save();
        Say($"{rest[0]} is kept in {s.Picked[rest[0]]}");
        return 0;
    }
    case "remove" when rest.Length == 1:
    {
        var s = Settings.Load();
        s.Picked.Remove(rest[0]);
        s.Save();
        return 0;
    }
    case "run":
        return Run(rest.Contains("--once"));
    case "lend" when rest.Length >= 2:
    {
        var (project, verb) = (rest[0], rest[1]);
        var value = rest.Skip(2).Where(a => a != "--").ToList();
        if (!Lender.Verbs.TryGetValue(verb, out var kind) || kind.Length == 0)
        {
            Say($"lend one of {string.Join(", ", Lender.Verbs.Where(kv => kv.Value.Length > 0).Select(kv => kv.Key))} (the stops come with the starts)");
            return 2;
        }
        var s = Settings.Load();
        if (!s.Lend.TryGetValue(project, out var conf)) s.Lend[project] = conf = new JsonObject();
        if (value.Count == 0 || (kind == "yes" && value[0].ToLowerInvariant() is not ("yes" or "on" or "true" or "1"))) conf.Remove(verb);
        else conf[verb] = kind == "argv" ? new JsonArray(value.Select(v => (JsonNode)v).ToArray()) : kind == "port" ? int.Parse(value[0]) : kind == "yes" ? true : value[0];
        if (conf.Count == 0) s.Lend.Remove(project);
        s.Save();
        var lent = Lender.LentVerbs(conf);
        Say($"{project} is lent: {(lent.Count > 0 ? string.Join(", ", lent) : "nothing")}");
        return 0;
    }
    case "update":
    {
        var c = Creds.Load();
        if (string.IsNullOrEmpty((string?)c["token"]))
        {
            Say("not signed in: companion signin URL USER");
            return 1;
        }
        var door = new Door((string?)c["url"] ?? "", (string?)c["token"] ?? "", Settings.Load().Pin);
        foreach (var (k, v) in Update.Headers()) door.Headers[k] = v;
        var got = Update.Check(door);
        Say(got["pending"] != null ? $"{(string?)got["pending"]} is fetched and starts next time"
            : got["current"] != null ? $"{(string?)got["current"]} is the newest this controller holds" : (string?)got["said"] ?? "");
        return 0;
    }
    case "signout":
        Creds.Forget();
        Say("this machine's token is forgotten here; Disconnect it on the Devices list to end it at the controller too");
        return 0;
}
Console.WriteLine("companion signin URL USER | add SPACE FOLDER | remove SPACE | run [--once] | update | lend SPACE VERB [-- VALUE] | signout");
return 2;
