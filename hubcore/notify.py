import subprocess


def toast(title, body):
    try:
        from winotify import Notification, audio
        n = Notification(app_id="Hub", title=title, msg=body)
        n.set_audio(audio.Silent, loop=False)
        n.show()
        return True
    except Exception:
        return _toast_powershell(title, body)


def _toast_powershell(title, body):
    title = str(title).replace("'", "''")
    body = str(body).replace("'", "''")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager,"
        " Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument,"
        " ContentType = WindowsRuntime] > $null; "
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]"
        "::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
        "$t = $xml.GetElementsByTagName('text'); "
        f"$t.Item(0).AppendChild($xml.CreateTextNode('{title}')) > $null; "
        f"$t.Item(1).AppendChild($xml.CreateTextNode('{body}')) > $null; "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); "
        "[Windows.UI.Notifications.ToastNotificationManager]"
        "::CreateToastNotifier('Hub').Show($toast);"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=15,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False
