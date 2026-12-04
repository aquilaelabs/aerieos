using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Companion;

/// <summary>
/// Where the device token is kept: Windows' Credential Manager, under the
/// entry the companion before this one used ("AerieOS companion"), so a
/// machine signed in with it stays signed in; elsewhere a file only its
/// owner reads. The password is never kept: it is traded once for the token.
/// The record is {url, token, device, account}.
/// </summary>
public static class Creds
{
    const string Target = "AerieOS companion";

    static string FileOf() => Path.Combine(Settings.Home(), "device.json");

    public static JsonObject Load()
    {
        string? text = OperatingSystem.IsWindows() ? Win.Read(Target) : ReadFile();
        if (string.IsNullOrEmpty(text)) return new JsonObject();
        try
        {
            return JsonNode.Parse(text) as JsonObject ?? new JsonObject();
        }
        catch (JsonException)
        {
            return new JsonObject();
        }
    }

    public static void Save(JsonObject record)
    {
        var text = record.ToJsonString();
        if (OperatingSystem.IsWindows())
        {
            Win.Write(Target, text, (string?)record["account"] ?? "");
            return;
        }
        var tmp = FileOf() + ".new";
        using (var f = new FileStream(tmp, FileMode.Create, FileAccess.Write, FileShare.None))
        {
            if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(tmp, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            f.Write(Encoding.UTF8.GetBytes(text));
        }
        File.Move(tmp, FileOf(), overwrite: true);
    }

    public static void Forget()
    {
        if (OperatingSystem.IsWindows()) Win.Delete(Target);
        else try { File.Delete(FileOf()); } catch (IOException) { }
    }

    static string? ReadFile()
    {
        try { return File.ReadAllText(FileOf()); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }

    /// <summary>Credential Manager through advapi32, as the Python app used it.</summary>
    static class Win
    {
        const int CredTypeGeneric = 1, CredPersistLocalMachine = 2;

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct Credential
        {
            public int Flags;
            public int Type;
            public string TargetName;
            public string? Comment;
            public long LastWritten;
            public int CredentialBlobSize;
            public IntPtr CredentialBlob;
            public int Persist;
            public int AttributeCount;
            public IntPtr Attributes;
            public string? TargetAlias;
            public string? UserName;
        }

        [DllImport("advapi32.dll", EntryPoint = "CredWriteW", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredWrite(ref Credential cred, int flags);

        [DllImport("advapi32.dll", EntryPoint = "CredReadW", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredRead(string target, int type, int flags, out IntPtr cred);

        [DllImport("advapi32.dll", EntryPoint = "CredDeleteW", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredDelete(string target, int type, int flags);

        [DllImport("advapi32.dll")]
        static extern void CredFree(IntPtr buffer);

        public static void Write(string target, string text, string user)
        {
            var blob = Encoding.UTF8.GetBytes(text);
            var mem = Marshal.AllocHGlobal(blob.Length);
            try
            {
                Marshal.Copy(blob, 0, mem, blob.Length);
                var c = new Credential
                {
                    Type = CredTypeGeneric, TargetName = target, Persist = CredPersistLocalMachine,
                    CredentialBlobSize = blob.Length, CredentialBlob = mem, UserName = user,
                };
                if (!CredWrite(ref c, 0))
                    throw new IOException("could not keep the token in Windows' credential store", Marshal.GetLastWin32Error());
            }
            finally
            {
                Marshal.FreeHGlobal(mem);
            }
        }

        public static string? Read(string target)
        {
            if (!CredRead(target, CredTypeGeneric, 0, out var p)) return null;
            try
            {
                var c = Marshal.PtrToStructure<Credential>(p);
                var blob = new byte[c.CredentialBlobSize];
                Marshal.Copy(c.CredentialBlob, blob, 0, blob.Length);
                return Encoding.UTF8.GetString(blob);
            }
            finally
            {
                CredFree(p);
            }
        }

        public static void Delete(string target) => CredDelete(target, CredTypeGeneric, 0);
    }
}
