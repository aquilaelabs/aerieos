using System.Diagnostics;
using System.IO;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Companion;
using Microsoft.Win32;

namespace Companion.App;

/// <summary>
/// The window: sign in once; then every space the person is on, each kept
/// in a folder here or not, with its state, its lock and archive as the
/// dashboard has them; keep one in a folder, stop keeping it, open its
/// folder, or open it in a tool of this PC's with the sync live. Several
/// spaces are kept at once, each in its own folder with its own record.
/// </summary>
public sealed class MainWindow : Window
{
    public Action<string, string> Tell { get; set; } = (_, _) => { };
    public Action<string> State { get; set; } = _ => { };

    CompanionCore? _core;
    JsonObject _mine = new();      // the person's spaces as the door lists them, by name
    string _mineSaid = "";
    readonly HashSet<string> _toldConflicts = new(StringComparer.OrdinalIgnoreCase);
    string _toldUpdate = "", _toldError = "";
    readonly DispatcherTimer _tick = new() { Interval = TimeSpan.FromSeconds(2) };
    readonly StackPanel _body = new() { Margin = new Thickness(16) };
    readonly ListView _list = new() { MinHeight = 220 };
    readonly TextBlock _note = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 0) };

    public MainWindow()
    {
        Title = "AerieOS companion";
        Width = 760;
        Height = 560;
        Content = new ScrollViewer { Content = _body };
        Closing += (_, e) =>
        {
            // Closed, the sync goes on from the tray.
            e.Cancel = true;
            Hide();
        };
        _tick.Tick += (_, _) => Tick();
    }

    public void Begin()
    {
        if (string.IsNullOrEmpty((string?)Creds.Load()["token"])) SignInPanel();
        else
        {
            MainPanel();
            Restart();
            if (Settings.Load().Picked.Count == 0) Bring();
        }
        _tick.Start();
    }

    public void Bring()
    {
        Show();
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Activate();
    }

    public void Quit()
    {
        _core?.Stop();
        Application.Current.Shutdown();
    }

    static Button Btn(string text, RoutedEventHandler go)
    {
        var b = new Button { Content = text, Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 8, 0) };
        b.Click += go;
        return b;
    }

    static StackPanel Row(params UIElement[] items)
    {
        var p = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 0) };
        foreach (var i in items) p.Children.Add(i);
        return p;
    }

    // -- signing in ------------------------------------------------------------

    void SignInPanel()
    {
        _body.Children.Clear();
        var s = Settings.Load();
        var url = new TextBox { Text = s.Url, MinWidth = 360 };
        var user = new TextBox { MinWidth = 200 };
        var pass = new PasswordBox { MinWidth = 200 };
        var said = new TextBlock { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 0) };
        _body.Children.Add(new TextBlock { Text = "Sign this PC in", FontSize = 18, Margin = new Thickness(0, 0, 0, 8) });
        _body.Children.Add(new TextBlock { Text = "The controller's address" });
        _body.Children.Add(url);
        _body.Children.Add(new TextBlock { Text = "Your account", Margin = new Thickness(0, 8, 0, 0) });
        _body.Children.Add(user);
        _body.Children.Add(new TextBlock { Text = "Your password, used once to give this PC a token of its own", Margin = new Thickness(0, 8, 0, 0) });
        _body.Children.Add(pass);
        Button? go = null;
        go = Btn("Sign in", async (_, _) =>
        {
            go!.IsEnabled = false;
            said.Text = "Signing in...";
            string u = url.Text.Trim(), a = user.Text.Trim(), p = pass.Password;
            var r = await Task.Run(() => CompanionCore.SignIn(u, a, p, Environment.MachineName));
            go.IsEnabled = true;
            if (r["error"] != null)
            {
                said.Text = (string?)r["error"] ?? "";
                return;
            }
            Creds.Save(new JsonObject { ["url"] = u.TrimEnd('/'), ["token"] = (string?)r["token"], ["device"] = (string?)r["device"]?["id"], ["account"] = (string?)r["account"] });
            var st = Settings.Load();
            st.Url = u.TrimEnd('/');
            st.Pin = (string?)r["pin"] ?? "";
            st.Save();
            MainPanel();
            Restart();
        });
        _body.Children.Add(Row(go));
        _body.Children.Add(said);
    }

    // -- the spaces ----------------------------------------------------------------

    sealed record Line(string Name, string Folder, string State);

    void MainPanel()
    {
        _body.Children.Clear();
        var c = Creds.Load();
        _body.Children.Add(new TextBlock { Text = $"Signed in as {(string?)c["account"]} at {(string?)c["url"]}", FontSize = 14 });
        var grid = new GridView();
        grid.Columns.Add(new GridViewColumn { Header = "Space", Width = 170, DisplayMemberBinding = new System.Windows.Data.Binding("Name") });
        grid.Columns.Add(new GridViewColumn { Header = "Folder", Width = 300, DisplayMemberBinding = new System.Windows.Data.Binding("Folder") });
        grid.Columns.Add(new GridViewColumn { Header = "State", Width = 240, DisplayMemberBinding = new System.Windows.Data.Binding("State") });
        _list.View = grid;
        _list.Margin = new Thickness(0, 8, 0, 0);
        _body.Children.Add(_list);
        _body.Children.Add(Row(
            Btn("Keep in a folder...", (_, _) => Add()),
            Btn("Stop keeping", (_, _) => Remove()),
            Btn("Open folder", (_, _) => OpenFolder()),
            Btn("Open in a tool...", (_, _) => OpenInTool()),
            Btn("Conflicts", (_, _) => ShowConflicts()),
            Btn("Sign out", (_, _) => SignOut())));
        _body.Children.Add(_note);
    }

    string Selected() => (_list.SelectedItem as Line)?.Name ?? "";

    void Restart()
    {
        _core?.Stop();
        _core = null;
        var c = Creds.Load();
        var s = Settings.Load();
        Task.Run(ReadMine);
        if (s.Picked.Count == 0) return;
        _core = new CompanionCore((string?)c["url"] ?? s.Url, (string?)c["token"] ?? "", s.Picked, Settings.DataDir(), s.Pin, s.Lend) { Asker = Ask };
        var core = _core;
        core.Asked += a => Dispatcher.Invoke(() => BellAsk(core, a));
        core.Start();
    }

    /// <summary>The person's spaces, each with its access, lock and archive.</summary>
    void ReadMine()
    {
        var c = Creds.Load();
        var door = new Door((string?)c["url"] ?? "", (string?)c["token"] ?? "", Settings.Load().Pin);
        foreach (var (k, v) in Update.Headers()) door.Headers[k] = v;
        var (st, r) = door.Call("projects", new JsonObject());
        var mine = new JsonObject();
        string said;
        if (st == 200)
        {
            foreach (var p in (r["projects"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
                if ((string?)p["project"] is string n) mine[n] = p.DeepClone();
            said = mine.Count == 0 ? "You are not on any space yet: an owner adds you on its People section, and it shows up here." : "";
        }
        else said = (string?)r["error"] ?? $"the controller answered {st}";
        Dispatcher.Invoke(() =>
        {
            _mine = mine;
            _mineSaid = said;
        });
    }

    static string LockWord(JsonObject? row) =>
        !Json.Truthy(row?["locked"]) ? "" : (string?)row?["locked_why"] is { Length: > 0 } ? ", locked against you" : ", locked";

    void Tick()
    {
        if (_list.View == null) return;
        var s = Settings.Load();
        var st = _core?.Status() ?? new JsonObject { ["error"] = "", ["projects"] = new JsonObject() };
        var projects = st["projects"] as JsonObject ?? new JsonObject();
        var keep = Selected();
        var names = _mine.Select(kv => kv.Key).Union(s.Picked.Keys).Distinct()
                         .OrderBy(n => Json.Truthy(_mine[n]?["archived"]) && !s.Picked.ContainsKey(n))
                         .ThenBy(n => n, StringComparer.OrdinalIgnoreCase).ToList();
        var lines = new List<Line>();
        var left = 0;
        var inStep = 0;
        foreach (var name in names)
        {
            var row = _mine[name] as JsonObject;
            string word;
            string? access;
            if (s.Picked.TryGetValue(name, out var folder))
            {
                var p = projects[name] as JsonObject ?? new JsonObject();
                var err = (string?)p["error"] ?? "";
                var copying = (int?)p["copying"] ?? 0;
                var pending = (int?)p["pending"] ?? 0;
                word = err.Length > 0 ? err : copying > 0 ? $"copying {copying}" : pending > 0 ? $"{pending} to send" : Json.Truthy(p["ready"]) ? "in step" : "starting";
                if (word == "in step") inStep++;
                left += (p["left_out"] as JsonObject)?.Count ?? 0;
                access = (string?)p["access"] is { Length: > 0 } a ? a : (string?)row?["access"];
                if (s.Tools.TryGetValue(name, out var tool)) word += $", opens in {Path.GetFileNameWithoutExtension(tool)}";
            }
            else
            {
                folder = "";
                word = "not synced";
                access = (string?)row?["access"];
            }
            if (access == "r") word += ", read-only";
            word += LockWord(row);
            if (Json.Truthy(row?["archived"])) word += ", archived";
            lines.Add(new Line(name, folder, word));
        }
        _list.ItemsSource = lines;
        _list.SelectedItem = lines.FirstOrDefault(l => l.Name == keep);

        var said = (string?)st["error"] is { Length: > 0 } e ? e : _mineSaid;
        if ((string?)(_mine[Selected()] as JsonObject)?["locked_why"] is { Length: > 0 } held) said += (said.Length > 0 ? " " : "") + held;
        var pendingUpdate = (string?)st["update"]?["pending"] ?? "";
        if (pendingUpdate.Length > 0) said += (said.Length > 0 ? " " : "") + $"AerieOS companion {pendingUpdate} is fetched: it starts the next time this app does.";
        if (left > 0) said += (said.Length > 0 ? " " : "") + $"{left} file{(left != 1 ? "s" : "")} with names Windows cannot hold left out of the copy.";
        _note.Text = said;
        State(s.Picked.Count == 0 ? "AerieOS companion: no space kept here" : $"AerieOS companion: {inStep} of {s.Picked.Count} in step");

        // What a person should hear, once each.
        if (pendingUpdate.Length > 0 && pendingUpdate != _toldUpdate)
        {
            _toldUpdate = pendingUpdate;
            Tell("An update is ready", $"AerieOS companion {pendingUpdate} starts the next time this app does.");
        }
        var stop = (string?)st["error"] ?? "";
        if (stop.Length > 0 && stop != _toldError) Tell("The sync stopped", stop);
        _toldError = stop;
        if (_core != null)
            foreach (var c in _core.Conflicts())
                if (_toldConflicts.Add(c))
                    Tell("Changed on both sides", $"{Path.GetFileName(c)} was kept beside the version the controller has.");
    }

    // -- actions -------------------------------------------------------------------

    void Add()
    {
        var s = Settings.Load();
        var name = Selected();
        if (name.Length == 0) name = _mine.Select(kv => kv.Key).Where(n => !s.Picked.ContainsKey(n)).OrderBy(n => n, StringComparer.OrdinalIgnoreCase).FirstOrDefault() ?? "";
        if (name.Length == 0)
        {
            MessageBox.Show(this, _mineSaid.Length > 0 ? _mineSaid : "You are not on any space yet: an owner adds you on its People section, and it shows up here.", "AerieOS");
            return;
        }
        var pick = new OpenFolderDialog { Title = $"The folder {name} is kept in" };
        if (pick.ShowDialog(this) != true) return;
        s.Picked[name] = Path.GetFullPath(pick.FolderName);
        s.Save();
        Restart();
    }

    void Remove()
    {
        var name = Selected();
        var s = Settings.Load();
        if (name.Length == 0 || !s.Picked.ContainsKey(name)) return;
        if (MessageBox.Show(this, $"Stop keeping {name} in step? Its folder stays as it is.", "AerieOS", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
        s.Picked.Remove(name);
        s.Save();
        Restart();
    }

    void OpenFolder()
    {
        if (Settings.Load().Picked.TryGetValue(Selected(), out var folder))
            Process.Start(new ProcessStartInfo(folder) { UseShellExecute = true });
    }

    /// <summary>The space's folder opened in a tool of this PC's, picked once
    /// and kept for the space, with the sync live while it is open.</summary>
    void OpenInTool()
    {
        var name = Selected();
        var s = Settings.Load();
        if (!s.Picked.TryGetValue(name, out var folder))
        {
            MessageBox.Show(this, "Keep the space in a folder here first: the tool opens that folder.", "AerieOS");
            return;
        }
        if (!s.Tools.TryGetValue(name, out var tool) || !File.Exists(tool) || System.Windows.Input.Keyboard.Modifiers.HasFlag(System.Windows.Input.ModifierKeys.Shift))
        {
            var pick = new OpenFileDialog { Title = $"The tool {name} opens in", Filter = "Programs (*.exe)|*.exe" };
            if (pick.ShowDialog(this) != true) return;
            tool = pick.FileName;
            s.Tools[name] = tool;
            s.Save();
        }
        if (tool == null) return;
        try
        {
            var psi = new ProcessStartInfo(tool) { UseShellExecute = false, WorkingDirectory = folder };
            psi.ArgumentList.Add(folder);
            Process.Start(psi);
            Tell($"{name} is open in {Path.GetFileNameWithoutExtension(tool)}",
                 "The sync is live: what you save goes up, and what changes on the controller comes down while it is open.");
        }
        catch (System.ComponentModel.Win32Exception e)
        {
            MessageBox.Show(this, $"{Path.GetFileName(tool)} did not start: {e.Message}", "AerieOS");
        }
    }

    void ShowConflicts()
    {
        var found = _core?.Conflicts() ?? [];
        MessageBox.Show(this, found.Count > 0 ? string.Join("\n", found)
            : "No conflict copies. When a change here and one on the controller meet, the one that arrived first is kept and the other is saved beside it as NAME.conflict-WHO-TIME.", "AerieOS");
    }

    void SignOut()
    {
        if (MessageBox.Show(this, "Sign this PC out? Its folders stay; Disconnect it on your Devices list to end its token at the controller too.",
                            "AerieOS", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
        _core?.Stop();
        _core = null;
        Creds.Forget();
        SignInPanel();
    }

    /// <summary>A bell ask that waits on this person, put to them in a
    /// notification they answer from with Allow or Deny; where Windows shows
    /// none, in the window.</summary>
    void BellAsk(CompanionCore core, JsonObject a)
    {
        var id = (long?)a["id"] ?? 0;
        var where = (string?)a["project"] is { Length: > 0 } p ? p : (string?)a["node_name"] ?? "";
        var title = $"{(string?)a["kind"] ?? "an ask"}{(where.Length > 0 ? $" in {where}" : "")}: needs your answer";
        var why = (string?)a["why"] is { Length: > 0 } w ? w : "No reason was given.";
        void Answer(bool allow) => Task.Run(() =>
        {
            var said = core.Answer(id, allow);
            Dispatcher.Invoke(() => Tell(said.Length == 0 ? (allow ? "Allowed" : "Denied") : "Not answered", said.Length == 0 ? title.Replace(": needs your answer", "") : said));
        });
        if (Toasts.Show(title, why, [("Allow", $"allow:{id}"), ("Deny", $"deny:{id}")], arg => Answer(arg.StartsWith("allow:", StringComparison.Ordinal))))
            return;
        Bring();
        Answer(MessageBox.Show(this, $"{title}\n\n{why}\n\nAllow it?", "AerieOS", MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes);
    }

    /// <summary>A session's ask to use this PC, put to the person at it.</summary>
    bool Ask(JsonObject req)
    {
        var why = (string?)req["why"] ?? "";
        var text = $"{(string?)req["by"] ?? "A session"} asks this PC to {(string?)req["verb"]} for {(string?)req["project"]}" +
                   (why.Length > 0 ? $":\n\n{why}" : ".") + "\n\nLet it?";
        return Dispatcher.Invoke(() =>
        {
            Bring();
            return MessageBox.Show(this, text, "AerieOS", MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes;
        });
    }
}
