using System.Net;
using System.Net.Http.Headers;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Companion;

/// <summary>
/// The controller's device door (/api/v1/device/VERB) with this machine's
/// token, as the node agent's controller.py speaks to its own door: a call
/// answers (status, body), status 0 meaning no answer at all, and TLS is held
/// to a pin. A pin is "ca" (the name's certificate, by the system's
/// authorities), "sha256//" and the base64 of the sha256 of the key's public
/// half (the controller's key, whatever certificate is over it), or
/// "sha256:" and the hex of the certificate's own sha256 (the form from
/// before); "" takes what is met and says it (SeenKey, SeenPin), which the
/// companion never does over https: its sign-in learns a pin first (Learn).
/// </summary>
public sealed class Door
{
    public const string CaPin = "ca";
    public const string KeyPin = "sha256//";

    public string Url { get; }
    public string Token { get; }
    public string Pin { get; }
    public string SeenKey { get; private set; } = "";
    public string SeenPin { get; private set; } = "";
    public Dictionary<string, string> Headers { get; } = new();

    readonly Uri _base;
    readonly HttpClient _http;

    public Door(string url, string token, string pin = "")
    {
        Url = url.TrimEnd('/');
        Token = token;
        Pin = pin;
        if (!Uri.TryCreate(Url, UriKind.Absolute, out var u) || (u.Scheme != "http" && u.Scheme != "https"))
            throw new ArgumentException($"the controller's address is not http(s)://host[:port]: {url}");
        _base = u;
        var handler = new SocketsHttpHandler
        {
            PooledConnectionLifetime = TimeSpan.FromMinutes(2),
            AllowAutoRedirect = false,
            AutomaticDecompression = DecompressionMethods.None,
        };
        if (u.Scheme == "https")
            handler.SslOptions = new SslClientAuthenticationOptions { RemoteCertificateValidationCallback = Check };
        _http = new HttpClient(handler) { Timeout = Timeout.InfiniteTimeSpan };
    }

    /// <summary>The key's pin of a certificate (KeyPin's form).</summary>
    public static string KeyPinOf(X509Certificate cert)
    {
        using var c2 = new X509Certificate2(cert);
        var spki = c2.PublicKey.ExportSubjectPublicKeyInfo();
        return KeyPin + Convert.ToBase64String(SHA256.HashData(spki));
    }

    bool Check(object sender, X509Certificate? cert, X509Chain? chain, SslPolicyErrors errors)
    {
        if (cert == null) return false;
        if (Pin == CaPin)
        {
            SeenPin = CaPin;
            return errors == SslPolicyErrors.None;
        }
        // The pin is the whole check: a self-signed certificate a home
        // proxy serves is what a pin is for.
        SeenKey = KeyPinOf(cert);
        var seen = "sha256:" + Convert.ToHexStringLower(SHA256.HashData(cert.GetRawCertData()));
        if (Pin.StartsWith(KeyPin, StringComparison.Ordinal))
        {
            if (SeenKey != Pin) return false;
            SeenPin = Pin;
            return true;
        }
        if (Pin.Length > 0 && seen != Pin) return false;
        SeenPin = seen;
        return true;
    }

    Uri Address(string verbOrPath) => new(_base, $"{_base.AbsolutePath.TrimEnd('/')}/api/v1/device/{verbOrPath}");

    HttpRequestMessage Request(HttpMethod method, string verbOrPath)
    {
        var rq = new HttpRequestMessage(method, Address(verbOrPath));
        rq.Headers.Authorization = new AuthenticationHeaderValue("Bearer", Token);
        rq.Headers.UserAgent.ParseAdd($"companion/{Update.Version()}");
        foreach (var (k, v) in Headers) rq.Headers.TryAddWithoutValidation(k, v);
        return rq;
    }

    static JsonObject Error(string said) => new() { ["error"] = said };

    static (int, JsonObject) Read(HttpResponseMessage r, byte[] payload)
    {
        var st = (int)r.StatusCode;
        if (st == 204 || payload.Length == 0) return (st, new JsonObject());
        try
        {
            return JsonNode.Parse(payload) is JsonObject o ? (st, o) : (st, Error("not an object"));
        }
        catch (JsonException)
        {
            return (st, Error(Encoding.UTF8.GetString(payload, 0, Math.Min(200, payload.Length))));
        }
    }

    /// <summary>(status, decoded body); status 0 for no answer at all.</summary>
    public (int Status, JsonObject Body) Call(string verb, JsonObject? body = null, int timeout = 30)
    {
        try
        {
            using var rq = Request(HttpMethod.Post, verb);
            rq.Content = new StringContent((body ?? new JsonObject()).ToJsonString(), Encoding.UTF8, "application/json");
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(timeout));
            using var r = _http.Send(rq, cts.Token);
            var payload = r.Content.ReadAsByteArrayAsync(cts.Token).GetAwaiter().GetResult();
            return Read(r, payload);
        }
        catch (Exception e) when (e is HttpRequestException or IOException or OperationCanceledException)
        {
            return (0, Error($"{e.GetType().Name}: {e.Message}"));
        }
    }

    /// <summary>A GET into the file at dest, written beside it and moved over
    /// it once whole: (status, why). What stopped short leaves nothing.</summary>
    public (int Status, string Why) Fetch(string path, string dest, int timeout = 600)
    {
        var tmp = dest + ".part";
        var made = false;
        try
        {
            using var rq = Request(HttpMethod.Get, path);
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(timeout));
            using var r = _http.Send(rq, HttpCompletionOption.ResponseHeadersRead, cts.Token);
            if (r.StatusCode != HttpStatusCode.OK) return ((int)r.StatusCode, "");
            using (var src = r.Content.ReadAsStream(cts.Token))
            using (var f = new FileStream(tmp, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                made = true;
                src.CopyTo(f);
            }
            File.Move(tmp, dest, overwrite: true);
            return (200, "");
        }
        catch (Exception e) when (e is HttpRequestException or IOException or OperationCanceledException or UnauthorizedAccessException)
        {
            if (made) try { File.Delete(tmp); } catch (IOException) { }
            return (0, e.Message);
        }
    }

    /// <summary>A file posted as the raw body: (status, decoded answer).</summary>
    public (int Status, JsonObject Body) Upload(string path, string? src, int timeout = 600)
    {
        try
        {
            using var rq = Request(HttpMethod.Post, path);
            Stream body = src == null ? new MemoryStream() : new FileStream(src, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            using (body)
            {
                rq.Content = new StreamContent(body);
                rq.Content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
                rq.Content.Headers.ContentLength = body.Length;
                using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(timeout));
                using var r = _http.Send(rq, cts.Token);
                var payload = r.Content.ReadAsByteArrayAsync(cts.Token).GetAwaiter().GetResult();
                return Read(r, payload);
            }
        }
        catch (Exception e) when (e is HttpRequestException or IOException or OperationCanceledException or UnauthorizedAccessException)
        {
            return (0, Error($"{e.GetType().Name}: {e.Message}"));
        }
    }

    /// <summary>What this PC holds the controller at url to from now on, asked
    /// before the password is sent and on connections that send nothing: over
    /// https, "ca" where the system's authorities vouch for the name's
    /// certificate, else the key the controller presents now, met here for
    /// the first time; "" over http. Throws what the connection threw where
    /// the controller did not answer a handshake at all.</summary>
    public static string Learn(string url, int timeout = 15)
    {
        if (!Uri.TryCreate(url.TrimEnd('/'), UriKind.Absolute, out var u) || (u.Scheme != "http" && u.Scheme != "https"))
            throw new ArgumentException($"the controller's address is not http(s)://host[:port]: {url}");
        if (u.Scheme != "https") return "";
        try
        {
            Handshake(u, timeout, null);
            return CaPin;
        }
        catch (System.Security.Authentication.AuthenticationException)
        {
            // Not by the authorities: a controller's own certificate.
        }
        var seen = "";
        Handshake(u, timeout, (_, cert, _, _) =>
        {
            seen = cert == null ? "" : KeyPinOf(cert);
            return seen.Length > 0;
        });
        return seen;
    }

    /// <summary>One TLS handshake with the controller and nothing after it:
    /// by the system's authorities and the name with no check given, else by
    /// the check alone.</summary>
    static void Handshake(Uri u, int timeout, RemoteCertificateValidationCallback? check)
    {
        using var tcp = new System.Net.Sockets.TcpClient();
        if (!tcp.ConnectAsync(u.Host, u.Port).Wait(TimeSpan.FromSeconds(timeout)))
            throw new IOException("the controller did not answer in time");
        tcp.ReceiveTimeout = tcp.SendTimeout = timeout * 1000;
        using var tls = new SslStream(tcp.GetStream(), false, check);
        tls.AuthenticateAsClient(u.Host);
    }
}
