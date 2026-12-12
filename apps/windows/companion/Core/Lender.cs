using System.Diagnostics;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Companion;

/// <summary>
/// This PC lent to a space: the verbs its person set up here, run when a
/// session on the space asks with `aerie pc VERB`, under the space's Agents
/// may: Use a lent PC. What each verb runs is this machine's own: an
/// editor's or a game's command line, a build's, the editor's log file, the
/// port of the editor's local interface, and whether a picture of the
/// screen may be taken. {folder} in a command line is the
/// space's folder here, and what comes back speaks the space's paths
/// (/workspace/SPACE), so a session reads it as it reads its own tree.
/// </summary>
public sealed class Lender
{
    /// <summary>verb: what its setting is (a command line, a file, a port, a
    /// plain yes, or nothing: a stop, which comes with its start).</summary>
    public static readonly Dictionary<string, string> Verbs = new(StringComparer.Ordinal)
    {
        ["editor-start"] = "argv", ["editor-stop"] = "", ["game-start"] = "argv", ["game-stop"] = "",
        ["build"] = "argv", ["shot"] = "yes", ["log"] = "file", ["editor-call"] = "port",
    };
    const int TextMax = 256 << 10;
    const int BuildTimeout = 1800;

    readonly Dictionary<(string, string), Process> _procs = new();
    static readonly HttpClient Local = new() { Timeout = TimeSpan.FromSeconds(60) };

    /// <summary>The verbs a space's settings here lend: the ones set up and the
    /// stops beside the starts. A picture is of the whole screen, whatever is
    /// on it, so it is lent by name like the rest and comes with none of them.</summary>
    public static List<string> LentVerbs(JsonObject conf)
    {
        var outp = Verbs.Where(kv => kv.Value.Length > 0 && conf[kv.Key] is JsonNode n && !(n is JsonArray a && a.Count == 0)
                                     && (kv.Value != "yes" || Json.Truthy(n))).Select(kv => kv.Key).ToList();
        outp.AddRange(outp.Where(v => v.EndsWith("-start", StringComparison.Ordinal)).Select(v => v.Replace("-start", "-stop")).ToList());
        return outp.Distinct().OrderBy(v => v, StringComparer.Ordinal).ToList();
    }

    /// <summary>The folder written as the space's own path, in either slash.</summary>
    public static string ToProject(string text, string folder, string project)
    {
        if (string.IsNullOrEmpty(folder)) return text;
        var want = $"/workspace/{project}";
        var opts = OperatingSystem.IsWindows() ? RegexOptions.IgnoreCase : RegexOptions.None;
        foreach (var f in new HashSet<string> { folder, folder.Replace('\\', '/'), folder.Replace('/', '\\') })
            text = Regex.Replace(text, Regex.Escape(f.TrimEnd('\\', '/')) + @"([\\/][^\s""']*)?",
                                 m => want + m.Groups[1].Value.Replace('\\', '/'), opts);
        return text;
    }

    static List<string> Argv(JsonObject conf, string verb, string folder) =>
        (conf[verb] as JsonArray ?? new JsonArray()).Select(a => ((string?)a ?? "").Replace("{folder}", folder)).ToList();

    static string Tail(string text) => text.Length > TextMax ? text[^TextMax..] : text;

    static JsonObject Said(bool ok, string text) => new() { ["ok"] = ok, ["text"] = text };

    /// <summary>One request: {ok, text, picture?}.</summary>
    public JsonObject Run(JsonObject req, JsonObject conf, string folder)
    {
        var verb = (string?)req["verb"] ?? "";
        var project = (string?)req["project"] ?? "";
        if (!LentVerbs(conf).Contains(verb)) return Said(false, $"{verb} is not set up for {project} on this PC");
        if (verb is "editor-start" or "game-start")
        {
            var key = (project, verb.Split('-')[0]);
            if (_procs.TryGetValue(key, out var running) && !running.HasExited) return Said(true, $"the {key.Item2} is running already");
            var argv = Argv(conf, verb, folder);
            var psi = new ProcessStartInfo(argv[0]) { UseShellExecute = false, WorkingDirectory = folder };
            foreach (var a in argv.Skip(1)) psi.ArgumentList.Add(a);
            var p = Process.Start(psi)!;
            _procs[key] = p;
            return Said(true, $"started the {key.Item2} (pid {p.Id})");
        }
        if (verb is "editor-stop" or "game-stop")
        {
            var key = (project, verb.Split('-')[0]);
            if (!_procs.Remove(key, out var p) || p.HasExited) return Said(true, "it was not running from here");
            p.Kill(entireProcessTree: true);
            p.WaitForExit(20_000);
            return Said(true, "stopped");
        }
        if (verb == "build")
        {
            var argv = Argv(conf, verb, folder);
            var psi = new ProcessStartInfo(argv[0]) { UseShellExecute = false, WorkingDirectory = folder, RedirectStandardOutput = true, RedirectStandardError = true };
            foreach (var a in argv.Skip(1)) psi.ArgumentList.Add(a);
            Process p;
            try { p = Process.Start(psi)!; }
            catch (System.ComponentModel.Win32Exception e) { return Said(false, $"the build did not start: {e.Message}"); }
            var outTask = p.StandardOutput.ReadToEndAsync();
            var errTask = p.StandardError.ReadToEndAsync();
            if (!p.WaitForExit(BuildTimeout * 1000))
            {
                p.Kill(entireProcessTree: true);
                return Said(false, $"the build ran past {BuildTimeout / 60} minutes and was stopped");
            }
            var text = ToProject(Tail(outTask.Result + errTask.Result), folder, project);
            return Said(p.ExitCode == 0, text + $"\n(exit {p.ExitCode})");
        }
        if (verb == "log")
        {
            var path = ((string?)conf["log"] ?? "").Replace("{folder}", folder);
            try
            {
                using var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
                f.Seek(Math.Max(0, f.Length - TextMax), SeekOrigin.Begin);
                using var r = new StreamReader(f, Encoding.UTF8);
                return Said(true, ToProject(r.ReadToEnd(), folder, project));
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                return Said(false, $"the log could not be read: {e.Message}");
            }
        }
        if (verb == "editor-call")
        {
            var a = req["args"] as JsonObject ?? new JsonObject();
            var port = (int?)conf["editor-call"] ?? 0;
            var url = $"http://127.0.0.1:{port}{(string?)a["path"] ?? "/"}";
            var rq = new HttpRequestMessage(new HttpMethod((string?)a["method"] ?? "GET"), url);
            if ((string?)a["body"] is string body && body.Length > 0) rq.Content = new StringContent(body, Encoding.UTF8, "application/json");
            try
            {
                using var r = Local.Send(rq);
                var text = Tail(r.Content.ReadAsStringAsync().GetAwaiter().GetResult());
                return r.IsSuccessStatusCode ? Said(true, ToProject(text, folder, project)) : Said(false, $"{(int)r.StatusCode}: {text}");
            }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
            {
                return Said(false, $"the editor's interface did not answer: {e.Message}");
            }
        }
        if (verb == "shot") return Shot();
        return Said(false, $"no such verb: {verb}");
    }

    /// <summary>A picture of the screen as a PNG: PowerShell's own on Windows,
    /// ImageMagick's import elsewhere where there is one.</summary>
    public static JsonObject Shot()
    {
        var tmp = Path.Combine(Path.GetTempPath(), $"bbshot-{DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()}.png");
        try
        {
            ProcessStartInfo psi;
            if (OperatingSystem.IsWindows())
            {
                var ps = "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;" +
                         "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;" +
                         "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;" +
                         "$g=[System.Drawing.Graphics]::FromImage($i);" +
                         "$g.CopyFromScreen($b.Left,$b.Top,0,0,$i.Size);" +
                         $"$i.Save('{tmp}',[System.Drawing.Imaging.ImageFormat]::Png)";
                psi = new ProcessStartInfo("powershell") { CreateNoWindow = true };
                foreach (var a in new[] { "-NoProfile", "-NonInteractive", "-Command", ps }) psi.ArgumentList.Add(a);
            }
            else
            {
                psi = new ProcessStartInfo("import");
                foreach (var a in new[] { "-window", "root", tmp }) psi.ArgumentList.Add(a);
            }
            psi.UseShellExecute = false;
            psi.RedirectStandardOutput = psi.RedirectStandardError = true;
            using (var p = Process.Start(psi)!)
                if (!p.WaitForExit(60_000)) p.Kill();
            var data = File.ReadAllBytes(tmp);
            return new JsonObject { ["ok"] = true, ["text"] = "a picture of the screen", ["picture"] = Convert.ToBase64String(data) };
        }
        catch (Exception e) when (e is IOException or System.ComponentModel.Win32Exception or UnauthorizedAccessException)
        {
            return Said(false, $"the picture was not taken: {e.Message}");
        }
        finally
        {
            try { File.Delete(tmp); } catch (IOException) { }
        }
    }
}
