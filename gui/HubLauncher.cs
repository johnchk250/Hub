using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

namespace HubLauncher
{
    /// <summary>
    /// Native instant-wake launcher for Hub v3.
    /// Fast path (~10-20 ms): uses Win32 IsWindow/FindWindow + ShowWindow + SetForegroundWindow
    /// directly on the warm resident HWND (zero network or Python overhead — opens like a folder!).
    /// Secondary path: wakes via IPAddress.Loopback HTTP POST when switching to a specific --view.
    /// Cold path: launches .venv\Scripts\pythonw.exe desktop.py cleanly with zero console window.
    /// </summary>
    internal static class Program
    {
        private const string WINDOW_TITLE = "Hub \u2014 Workstation Control Plane";
        private const int SW_SHOW = 5;
        private const int SW_RESTORE = 9;
        private static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
        private static readonly IntPtr HWND_NOTOPMOST = new IntPtr(-2);
        private const uint SWP_NOMOVE = 0x0002;
        private const uint SWP_NOSIZE = 0x0001;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

        [DllImport("user32.dll")]
        private static extern bool IsWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern bool IsIconic(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [DllImport("user32.dll")]
        private static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern bool AllowSetForegroundWindow(int dwProcessId);

        [STAThread]
        private static int Main(string[] args)
        {
            string view = "";
            bool minimized = false;
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--minimized")
                {
                    minimized = true;
                }
                else if (args[i] == "--view" && i + 1 < args.Length)
                {
                    view = args[++i];
                }
                else if (!args[i].StartsWith("-"))
                {
                    view = args[i];
                }
            }

            if (!minimized)
            {
                // Ultra-fast native Win32 path (<20 ms): show already-resident HWND immediately!
                if (string.IsNullOrEmpty(view) && TryWakeNativeHwnd())
                    return 0;

                if (TryWakeResidentHttp(view))
                    return 0;
            }

            LaunchDesktop(minimized, view);
            return 0;
        }

        private static bool BringHwndToFront(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero || !IsWindow(hwnd))
                return false;
            ShowWindow(hwnd, IsIconic(hwnd) ? SW_RESTORE : SW_SHOW);
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE);
            SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE);
            SetForegroundWindow(hwnd);
            return true;
        }

        private static bool TryWakeNativeHwnd()
        {
            try
            {
                // 1. Direct FindWindow by title (0 file I/O!)
                IntPtr hwnd = FindWindow(null, WINDOW_TITLE);
                if (BringHwndToFront(hwnd))
                    return true;

                // 2. Fallback to HWND stored in daemon.json
                string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string daemonJson = Path.Combine(localAppData, "Hub", "daemon.json");
                if (!File.Exists(daemonJson))
                    return false;
                string raw = File.ReadAllText(daemonJson, Encoding.UTF8);
                Match mHwnd = Regex.Match(raw, "\"hwnd\"\\s*:\\s*(\\d+)");
                if (mHwnd.Success)
                {
                    long val = long.Parse(mHwnd.Groups[1].Value);
                    if (val > 0 && BringHwndToFront(new IntPtr(val)))
                        return true;
                }
            }
            catch { }
            return false;
        }

        private static bool TryWakeResidentHttp(string view)
        {
            try
            {
                string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string daemonJson = Path.Combine(localAppData, "Hub", "daemon.json");
                if (!File.Exists(daemonJson))
                    return false;

                string raw = File.ReadAllText(daemonJson, Encoding.UTF8);
                Match mPort = Regex.Match(raw, "\"port\"\\s*:\\s*(\\d+)");
                Match mToken = Regex.Match(raw, "\"token\"\\s*:\\s*\"([^\"]+)\"");
                Match mPid = Regex.Match(raw, "\"pid\"\\s*:\\s*(\\d+)");
                if (!mPort.Success || !mToken.Success)
                    return false;

                int port = int.Parse(mPort.Groups[1].Value);
                string token = mToken.Groups[1].Value;
                if (mPid.Success)
                {
                    int pid = int.Parse(mPid.Groups[1].Value);
                    try { AllowSetForegroundWindow(pid); } catch { }
                }

                string safeView = view.Replace("\\", "\\\\").Replace("\"", "\\\"");
                string body = "{\"view\":\"" + safeView + "\"}";
                byte[] bodyBytes = Encoding.UTF8.GetBytes(body);
                string req =
                    "POST /api/window/show HTTP/1.1\r\n" +
                    "Host: 127.0.0.1:" + port + "\r\n" +
                    "Content-Type: application/json\r\n" +
                    "X-Hub-Token: " + token + "\r\n" +
                    "Content-Length: " + bodyBytes.Length + "\r\n" +
                    "Connection: close\r\n\r\n";
                byte[] headerBytes = Encoding.ASCII.GetBytes(req);

                using (TcpClient client = new TcpClient())
                {
                    IAsyncResult ar = client.BeginConnect(IPAddress.Loopback, port, null, null);
                    if (!ar.AsyncWaitHandle.WaitOne(150, false))
                        return false;
                    client.EndConnect(ar);
                    client.SendTimeout = 200;
                    client.ReceiveTimeout = 200;

                    using (NetworkStream ns = client.GetStream())
                    {
                        ns.Write(headerBytes, 0, headerBytes.Length);
                        ns.Write(bodyBytes, 0, bodyBytes.Length);
                        ns.Flush();

                        byte[] buf = new byte[64];
                        int n = ns.Read(buf, 0, buf.Length);
                        if (n <= 0)
                            return false;
                        string head = Encoding.ASCII.GetString(buf, 0, n);
                        return head.IndexOf("200", StringComparison.Ordinal) >= 0;
                    }
                }
            }
            catch
            {
                return false;
            }
        }

        private static void LaunchDesktop(bool minimized, string view)
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string pythonw = Path.Combine(root, ".venv", "Scripts", "pythonw.exe");
            if (!File.Exists(pythonw))
                pythonw = "pythonw.exe";

            string desktopPy = Path.Combine(root, "desktop.py");
            StringBuilder sb = new StringBuilder();
            sb.Append("\"").Append(desktopPy).Append("\"");
            if (minimized)
                sb.Append(" --minimized");
            if (!string.IsNullOrEmpty(view))
                sb.Append(" --view \"").Append(view).Append("\"");

            ProcessStartInfo psi = new ProcessStartInfo(pythonw, sb.ToString());
            psi.WorkingDirectory = root;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
        }
    }
}
