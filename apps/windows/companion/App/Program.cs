using System.Windows;
using Companion;

namespace Companion.App;

/// <summary>The app's start: an update fetched last time swapped in first,
/// one copy per person (a second start shows the first one's window), then
/// the tray and the window.</summary>
public static class Program
{
    [STAThread]
    public static int Main(string[] args)
    {
        if (Update.ApplyPending(args)) return 0;
        using var one = new Mutex(true, @"Local\AerieOS.Companion", out var first);
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\AerieOS.Companion.Show");
        if (!first)
        {
            show.Set();
            return 0;
        }
        var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        var window = new MainWindow();
        using var tray = new Tray(window);
        // A second start's knock: the window, brought forward.
        new Thread(() =>
        {
            while (show.WaitOne()) app.Dispatcher.Invoke(window.Bring);
        }) { IsBackground = true }.Start();
        window.Begin();
        return app.Run();
    }
}
