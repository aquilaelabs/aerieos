using System.Security;
using Microsoft.Win32;
using Windows.Data.Xml.Dom;
using Windows.UI.Notifications;

namespace Companion.App;

/// <summary>
/// Windows' own notifications, with buttons where a person answers from
/// them. An app with no installer is known to Windows by the id it gives
/// itself here (under the person's own registry, with its name and icon),
/// and a press on a button is heard while the app runs, which a tray app
/// always is. Where Windows will not show one, the caller falls back to the
/// tray's balloon.
/// </summary>
public static class Toasts
{
    const string AppId = "AerieOS.Companion";

    static void Register()
    {
        using var k = Registry.CurrentUser.CreateSubKey($@"Software\Classes\AppUserModelId\{AppId}");
        k.SetValue("DisplayName", "AerieOS companion");
        if (Environment.ProcessPath is string exe) k.SetValue("IconUri", exe);
    }

    static string X(string s) => SecurityElement.Escape(s) ?? "";

    /// <summary>A notification, with (label, argument) buttons; a press calls
    /// pressed with that button's argument. Whether Windows took it.</summary>
    public static bool Show(string title, string text, (string Label, string Arg)[]? buttons = null, Action<string>? pressed = null)
    {
        try
        {
            Register();
            var actions = buttons is { Length: > 0 }
                ? "<actions>" + string.Concat(buttons.Select(b => $"<action content=\"{X(b.Label)}\" arguments=\"{X(b.Arg)}\" activationType=\"foreground\"/>")) + "</actions>"
                : "";
            var xml = new XmlDocument();
            xml.LoadXml($"<toast><visual><binding template=\"ToastGeneric\"><text>{X(title)}</text><text>{X(text)}</text></binding></visual>{actions}</toast>");
            var toast = new ToastNotification(xml);
            if (pressed != null)
                toast.Activated += (_, e) =>
                {
                    if (e is ToastActivatedEventArgs a && a.Arguments.Length > 0) pressed(a.Arguments);
                };
            ToastNotificationManager.CreateToastNotifier(AppId).Show(toast);
            return true;
        }
        catch (Exception e) when (e is System.Runtime.InteropServices.COMException or UnauthorizedAccessException or ArgumentException or InvalidOperationException)
        {
            return false;
        }
    }
}
