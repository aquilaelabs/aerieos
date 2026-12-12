using System.Diagnostics;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Companion;

/// <summary>
/// The app kept current by its controller: a person's device, which nothing
/// pushes to, so the app asks. At start and once a day it asks its
/// controller's door what the controller holds of it (the apps verb), and
/// when that is newer it fetches the .exe, holds it to the controller's
/// sha256 and to the release's signed list of files under a key this copy
/// carries, and where this copy is signed holds the new one to the same
/// signer, and leaves it beside itself. The next start swaps it in.
/// Nothing rests on the controller's word alone: the version an update is
/// taken to be is the one in its file's name, which the signed list names
/// with its sha256, and a stable version's list is held to the release key's
/// own namespace, as the controller holds a stable tag.
/// </summary>
public static partial class Update
{
    public const int DoorSpoken = 1;      // the device door this app speaks (devices.DOOR)
    public const int NeedsDoor = 1;       // the oldest controller door this app works with
    static readonly string[] Namespaces = ["aerieos-release", "aerieos-dev"];

    public static Dictionary<string, string> Headers() =>
        new() { ["X-BB-Door"] = DoorSpoken.ToString(), ["X-BB-App"] = $"companion/{Version()}" };

    /// <summary>The release this copy was built for, or 0.0.0 for a build of a checkout.</summary>
    public static string Version()
    {
        var v = typeof(Update).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "";
        v = v.Split('+')[0];
        return v.Length > 0 && v != "1.0.0" ? v : "0.0.0";
    }

    public static string ControllerTooOld(JsonObject answer)
    {
        var said = answer["door"];
        int theirs;
        if (said == null) theirs = 1;
        else if (said is JsonValue jv && jv.TryGetValue(out int n)) theirs = n;
        else if (said is JsonValue js && js.TryGetValue(out string? s) && int.TryParse(s, out var m)) theirs = m;
        else theirs = 0;
        if (theirs >= NeedsDoor) return "";
        return $"the controller speaks door {theirs} and this companion needs {NeedsDoor} or newer: " +
               "update AerieOS on the controller, or use the companion it offers";
    }

    [GeneratedRegex(@"^v?(\d+)\.(\d+)\.(\d+)(?:-[a-z][a-z0-9]*\.(\d+))?")]
    private static partial Regex VersionShape();

    /// <summary>Where a version stands: X.Y.Z, then a dev build before the release it leads to and by its number.</summary>
    static (int, int, int, int, int) Parts(string? v)
    {
        var m = VersionShape().Match(v ?? "");
        if (!m.Success) return (0, 0, 0, 0, 0);
        var dev = m.Groups[4].Success;
        return (int.Parse(m.Groups[1].Value), int.Parse(m.Groups[2].Value), int.Parse(m.Groups[3].Value),
                dev ? 0 : 1, dev ? int.Parse(m.Groups[4].Value) : 0);
    }

    public static bool Newer(string? theirs, string mine) => Parts(theirs).CompareTo(Parts(mine)) > 0;

    [GeneratedRegex(@"^aerieos-companion-(\d+\.\d+\.\d+(?:-[a-z][a-z0-9]*\.\d+(?:-[0-9a-f]{7,40})?)?)\.exe$")]
    private static partial Regex FileShape();

    [GeneratedRegex(@"^v?\d+\.\d+\.\d+$")]
    private static partial Regex StableShape();

    /// <summary>The version a release's file of this app is, from its name
    /// (aerieos-companion-VERSION.exe), or "" for any other name.</summary>
    public static string NamedVersion(string? file)
    {
        var m = FileShape().Match(file ?? "");
        return m.Success ? m.Groups[1].Value : "";
    }

    /// <summary>Whether a version is a stable release's: X.Y.Z with nothing after.</summary>
    public static bool Stable(string? version) => StableShape().IsMatch(version ?? "");

    /// <summary>The file this copy runs as, or "" for a build of a checkout, which is never replaced.</summary>
    public static string RunningAs()
    {
        var me = Environment.ProcessPath ?? "";
        if (Version() == "0.0.0" || !me.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) return "";
        return Path.GetFileName(me).StartsWith("dotnet", StringComparison.OrdinalIgnoreCase) ? "" : me;
    }

    static string Sha256Of(string path)
    {
        using var f = File.OpenRead(path);
        return Convert.ToHexStringLower(SHA256.HashData(f));
    }

    /// <summary>The release signers this copy carries, as ssh-keygen's allowed signers lines.</summary>
    public static List<string> Signers()
    {
        using var s = typeof(Update).Assembly.GetManifestResourceStream("release-signers");
        if (s == null) return [];
        using var r = new StreamReader(s);
        return r.ReadToEnd().Split('\n').Select(l => l.TrimEnd('\r')).Where(l => l.Trim().Length > 0 && !l.TrimStart().StartsWith('#')).ToList();
    }

    /// <summary>Why the file with that sha is not one the release's signed list
    /// names under a key this copy carries, or "": the list's signature checked
    /// here with the system's own ssh-keygen, never on the controller's word.
    /// A stable version's file is held to the release key's namespace alone.</summary>
    public static string Proven(JsonObject? proof, string name, string sha)
    {
        var keys = Signers();
        if (keys.Count == 0) return "this copy carries no release signer to check the update with";
        var sums = (string?)proof?["sums"];
        var sig = (string?)proof?["sig"];
        if (string.IsNullOrEmpty(sums) || string.IsNullOrEmpty(sig)) return "the controller sent no signed list of the release's files";
        var d = Directory.CreateTempSubdirectory("companion-proof-");
        try
        {
            var allowed = Path.Combine(d.FullName, "signers");
            var sigf = Path.Combine(d.FullName, "SHA256SUMS.sig");
            File.WriteAllText(allowed, string.Join("\n", keys) + "\n");
            File.WriteAllBytes(sigf, Convert.FromBase64String(sig));
            var by = "";
            foreach (var ns in Namespaces)
            {
                var psi = new ProcessStartInfo("ssh-keygen") { RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
                foreach (var a in new[] { "-Y", "verify", "-f", allowed, "-I", ns, "-n", ns, "-s", sigf }) psi.ArgumentList.Add(a);
                using var p = Process.Start(psi)!;
                p.StandardInput.Write(sums);
                p.StandardInput.Close();
                p.StandardOutput.ReadToEnd();
                p.StandardError.ReadToEnd();
                if (!p.WaitForExit(30_000)) { p.Kill(); continue; }
                if (p.ExitCode == 0) { by = ns; break; }
            }
            if (by.Length == 0) return "the release's list of files is signed by no key this copy carries";
            if (by != Namespaces[0] && Stable(NamedVersion(name)))
                return "the list of a stable release's files is signed by the key dev builds are signed with";
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or IOException or FormatException)
        {
            return "this PC has no ssh-keygen to check the update's signature with (Windows' OpenSSH Client)";
        }
        finally
        {
            try { d.Delete(true); } catch (IOException) { }
        }
        foreach (var line in sums.Split('\n'))
        {
            var parts = line.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length == 2 && parts[1].TrimStart('*') == name)
                return parts[0].Equals(sha, StringComparison.OrdinalIgnoreCase) ? "" : $"{name} is not in the release's signed list as it was fetched";
        }
        return $"{name} is not in the release's signed list as it was fetched";
    }

    /// <summary>Whether Windows trusts the file's Authenticode signature; null off Windows.</summary>
    public static bool? Signed(string path) => OperatingSystem.IsWindows() ? Trust.Verify(path) : null;

    /// <summary>Who signed the file: the subject of its Authenticode
    /// signature's certificate, or "" for a file with none, off Windows, or
    /// where it cannot be read.</summary>
    public static string Signer(string path)
    {
        if (!OperatingSystem.IsWindows()) return "";
        try
        {
#pragma warning disable SYSLIB0057
            using var cert = System.Security.Cryptography.X509Certificates.X509Certificate.CreateFromSignedFile(path);
#pragma warning restore SYSLIB0057
            return cert.Subject;
        }
        catch (Exception e) when (e is CryptographicException or IOException or UnauthorizedAccessException)
        {
            return "";
        }
    }

    /// <summary>Whether the update is signed as this copy is: a copy with no
    /// signature Windows trusts asks nothing; a signed one takes only a file
    /// Windows trusts too, signed by the very subject that signed it.</summary>
    public static bool SameSigner(string me, string next)
    {
        if (Signed(me) != true) return true;
        var mine = Signer(me);
        return Signed(next) == true && mine.Length > 0 && Signer(next) == mine;
    }

    /// <summary>Ask the controller what it holds of this app and fetch it when
    /// newer: {current | pending | said}.</summary>
    public static JsonObject Check(Door door)
    {
        var me = RunningAs();
        var (st, r) = door.Call("apps", new JsonObject());
        if (st != 200) return new JsonObject { ["said"] = $"could not ask the controller for updates ({(string?)r["error"] ?? st.ToString()})" };
        var app = (r["apps"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().FirstOrDefault(a => (string?)a["name"] == "companion");
        if (app == null) return new JsonObject { ["said"] = "this controller does not offer the companion: it is not updated from here" };
        var mine = Version();
        var theirs = (string?)app["version"] ?? "";
        if (!Newer(theirs, mine)) return new JsonObject { ["current"] = mine };
        if (me.Length == 0) return new JsonObject { ["said"] = $"{theirs} is out; this copy is a build of a checkout, which is never replaced" };
        var f = (app["files"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().FirstOrDefault(x => ((string?)x["file"] ?? "").EndsWith(".exe", StringComparison.Ordinal));
        if (f == null) return new JsonObject { ["said"] = $"{theirs} is out, but not as an .exe" };
        var file = (string?)f["file"] ?? "";
        // The version is the file's own, which the signed list names: what
        // the controller says beside it is not what is compared.
        var named = NamedVersion(file);
        if (!Newer(named, mine))
            return new JsonObject { ["said"] = $"the controller says {theirs} is out, and the file it offers is {(named.Length == 0 ? "not one of this app" : "no newer than this copy")}: not fetched" };
        var dest = me + ".new";
        var (code, _) = door.Fetch("app-file?app=companion&file=" + Uri.EscapeDataString(file), dest);
        if (code != 200) return new JsonObject { ["said"] = $"the update did not download ({code})" };
        var sha = Sha256Of(dest);
        if (sha != (string?)f["sha256"])
        {
            File.Delete(dest);
            return new JsonObject { ["said"] = "the update did not match the controller's sha256: not kept" };
        }
        var why = Proven(r["proof"] as JsonObject, file, sha);
        if (why.Length > 0)
        {
            File.Delete(dest);
            return new JsonObject { ["said"] = $"{why}: the update is not kept" };
        }
        if (!SameSigner(me, dest))
        {
            File.Delete(dest);
            return new JsonObject { ["said"] = "the update is not signed by the signer of this copy: not kept" };
        }
        File.WriteAllText(dest + ".sha256", sha + "\n");
        return new JsonObject { ["pending"] = named };
    }

    /// <summary>At start: a fetched update swapped in for this copy and started
    /// in its place. True when it was, and this copy should end.</summary>
    public static bool ApplyPending(string[] args)
    {
        var me = RunningAs();
        if (me.Length == 0) return false;
        string old = me + ".old", next = me + ".new";
        try { File.Delete(old); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        if (!File.Exists(next)) return false;
        string want;
        try { want = File.ReadAllText(next + ".sha256").Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries)[0]; }
        catch (Exception e) when (e is IOException or IndexOutOfRangeException) { want = ""; }
        if (want.Length == 0 || Sha256Of(next) != want)
        {
            foreach (var p in new[] { next, next + ".sha256" }) try { File.Delete(p); } catch (IOException) { }
            return false;
        }
        // A running .exe may be renamed on Windows though not replaced, so
        // this copy steps aside and the new one takes its name.
        File.Move(me, old);
        File.Move(next, me);
        File.Delete(next + ".sha256");
        var psi = new ProcessStartInfo(me) { UseShellExecute = false };
        foreach (var a in args) psi.ArgumentList.Add(a);
        Process.Start(psi);
        return true;
    }

    /// <summary>WinVerifyTrust, as the Python app asked it.</summary>
    static class Trust
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct FileInfo
        {
            public int cbStruct;
            public string pcwszFilePath;
            public IntPtr hFile;
            public IntPtr pgKnownSubject;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct TrustData
        {
            public int cbStruct;
            public IntPtr pPolicyCallbackData, pSIPClientData;
            public int dwUIChoice, fdwRevocationChecks, dwUnionChoice;
            public IntPtr pFile;
            public int dwStateAction;
            public IntPtr hWVTStateData, pwszURLReference;
            public int dwProvFlags, dwUIContext;
        }

        [DllImport("wintrust.dll", CharSet = CharSet.Unicode)]
        static extern int WinVerifyTrust(IntPtr hwnd, ref Guid action, ref TrustData data);

        public static bool Verify(string path)
        {
            var action = new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE");
            var fi = new FileInfo { cbStruct = Marshal.SizeOf<FileInfo>(), pcwszFilePath = path };
            var pfi = Marshal.AllocHGlobal(Marshal.SizeOf<FileInfo>());
            try
            {
                Marshal.StructureToPtr(fi, pfi, false);
                var td = new TrustData { cbStruct = Marshal.SizeOf<TrustData>(), dwUIChoice = 2, dwUnionChoice = 1, pFile = pfi };
                return WinVerifyTrust(IntPtr.Zero, ref action, ref td) == 0;
            }
            finally
            {
                Marshal.DestroyStructure<FileInfo>(pfi);
                Marshal.FreeHGlobal(pfi);
            }
        }
    }
}
