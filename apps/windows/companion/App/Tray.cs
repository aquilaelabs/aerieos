using System.Drawing;
using Forms = System.Windows.Forms;

namespace Companion.App;

/// <summary>The app in the notification area: its state in the tooltip,
/// Windows' notifications for what a person should hear (a conflict kept,
/// an update fetched, a space that stopped), and the window or Quit from
/// its menu. Closing the window leaves the sync running here.</summary>
public sealed class Tray : IDisposable
{
    readonly Forms.NotifyIcon _icon;

    public Tray(MainWindow window)
    {
        _icon = new Forms.NotifyIcon
        {
            Icon = Icon.ExtractAssociatedIcon(Environment.ProcessPath ?? "") ?? SystemIcons.Application,
            Text = "AerieOS companion",
            Visible = true,
            ContextMenuStrip = new Forms.ContextMenuStrip(),
        };
        _icon.ContextMenuStrip.Items.Add("Open", null, (_, _) => window.Bring());
        _icon.ContextMenuStrip.Items.Add("Quit", null, (_, _) => window.Quit());
        _icon.DoubleClick += (_, _) => window.Bring();
        _icon.BalloonTipClicked += (_, _) => window.Bring();
        window.Tell = Tell;
        window.State = s => _icon.Text = s.Length > 63 ? s[..63] : s;
    }

    /// <summary>One of Windows' notifications, or the tray's balloon where
    /// Windows will not show one.</summary>
    void Tell(string title, string text)
    {
        if (!Toasts.Show(title, text)) _icon.ShowBalloonTip(8000, title, text, Forms.ToolTipIcon.Info);
    }

    public void Dispose()
    {
        _icon.Visible = false;
        _icon.Dispose();
    }
}
