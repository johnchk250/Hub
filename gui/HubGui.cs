using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace HubGui
{
    // ---------------- native helpers ----------------

    internal static class Native
    {
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        public static extern bool RedrawWindow(IntPtr hWnd, IntPtr lprcUpdate, IntPtr hrgnUpdate, uint flags);
        [StructLayout(LayoutKind.Sequential)]
        public struct STYLESTRUCT
        {
            public int styleOld;
            public int styleNew;
        }

        [DllImport("dwmapi.dll")]
        public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern bool SendMessage(IntPtr hWnd, int msg, int wParam, string lParam);

        [DllImport("user32.dll")]
        public static extern int SendMessage(IntPtr hWnd, int msg, int wParam, int lParam);

        [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)]
        public static extern int SetWindowTheme(IntPtr hWnd, string subApp, string subIdList);

        public const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
        public const int DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19;
        public const int EM_SETCUEBANNER = 0x1501;

        public static void ApplyTitleBarTheme(IntPtr hwnd, bool dark)
        {
            int v = dark ? 1 : 0;
            try
            {
                if (DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ref v, 4) != 0)
                    DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ref v, 4);
            }
            catch { }
        }
    }

    // ---------------- dpi helper ----------------

    internal static class Dpi
    {
        public static float Scale = 1f;

        public static void Init(Graphics g)
        {
            if (g != null)
                Scale = Math.Max(1f, g.DpiX / 96f);
        }

        public static int Scaled(int px)
        {
            return (int)Math.Round(px * Scale);
        }

        public static float Scaled(float px)
        {
            return px * Scale;
        }
    }

    // ---------------- theme ----------------

    internal class Theme
    {
        public bool Dark;
        public Color Bg, Side, Surface, Surface2, Line, Text, Muted, Accent, AccentSoft, Danger, DangerSoft, Warn, WarnSoft, Ok, OkSoft, Chip, ConsoleBg, Hover;

        public static Theme Make(bool dark)
        {
            Theme t = new Theme();
            t.Dark = dark;
            if (dark)
            {
                t.Bg = Color.FromArgb(22, 24, 32);
                t.Side = Color.FromArgb(16, 18, 26);
                t.Surface = Color.FromArgb(36, 40, 56);
                t.Surface2 = Color.FromArgb(46, 50, 68);
                t.Line = Color.FromArgb(58, 62, 82);
                t.Text = Color.FromArgb(232, 237, 245);
                t.Muted = Color.FromArgb(148, 156, 178);
                t.Accent = Color.FromArgb(78, 213, 178);
                t.AccentSoft = Color.FromArgb(36, 62, 58);
                t.Danger = Color.FromArgb(255, 107, 107);
                t.DangerSoft = Color.FromArgb(68, 36, 42);
                t.Warn = Color.FromArgb(255, 189, 90);
                t.WarnSoft = Color.FromArgb(68, 50, 36);
                t.Ok = Color.FromArgb(78, 213, 178);
                t.OkSoft = Color.FromArgb(36, 62, 58);
                t.Chip = Color.FromArgb(52, 58, 78);
                t.ConsoleBg = Color.FromArgb(18, 20, 28);
                t.Hover = Color.FromArgb(46, 50, 68);
            }
            else
            {
                t.Bg = Color.FromArgb(243, 246, 244);
                t.Side = Color.FromArgb(233, 239, 235);
                t.Surface = Color.White;
                t.Surface2 = Color.FromArgb(238, 243, 240);
                t.Line = Color.FromArgb(219, 229, 223);
                t.Text = Color.FromArgb(23, 33, 28);
                t.Muted = Color.FromArgb(95, 114, 104);
                t.Accent = Color.FromArgb(15, 107, 95);
                t.AccentSoft = Color.FromArgb(219, 238, 233);
                t.Danger = Color.FromArgb(192, 57, 43);
                t.DangerSoft = Color.FromArgb(250, 228, 225);
                t.Warn = Color.FromArgb(183, 121, 31);
                t.WarnSoft = Color.FromArgb(250, 238, 217);
                t.Ok = Color.FromArgb(15, 107, 95);
                t.OkSoft = Color.FromArgb(219, 238, 233);
                t.Chip = Color.FromArgb(233, 239, 235);
                t.ConsoleBg = Color.White;
                t.Hover = Color.FromArgb(238, 243, 240);
            }
            return t;
        }
    }

    // ---------------- base controls ----------------

    internal class DbPanel : Panel
    {
        public DbPanel()
        {
            DoubleBuffered = true;
            Cursor = Cursors.Arrow;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            UpdateStyles();
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.Style |= 0x02000000; // WS_CLIPCHILDREN
                cp.ExStyle |= 0x02000000; // WS_EX_COMPOSITED
                return cp;
            }
        }
    }

    internal static class Ui
    {
        public static GraphicsPath Round(RectangleF r, float radius)
        {
            var p = new GraphicsPath();
            float maxR = Math.Min(r.Width, r.Height) / 2f;
            float rad = Math.Max(0f, Math.Min(radius, maxR));
            if (rad <= 0.5f)
            {
                p.AddRectangle(r);
                return p;
            }
            float diam = rad * 2f;
            float right = r.Right;
            float bottom = r.Bottom;
            p.AddArc(r.X, r.Y, diam, diam, 180f, 90f);
            p.AddArc(right - diam, r.Y, diam, diam, 270f, 90f);
            p.AddArc(right - diam, bottom - diam, diam, diam, 0f, 90f);
            p.AddArc(r.X, bottom - diam, diam, diam, 90f, 90f);
            p.CloseFigure();
            return p;
        }

        public static Color Shift(Color c, int delta)
        {
            return Color.FromArgb(c.A,
                Math.Max(0, Math.Min(255, c.R + delta)),
                Math.Max(0, Math.Min(255, c.G + delta)),
                Math.Max(0, Math.Min(255, c.B + delta)));
        }

        public static string Trunc(Graphics g, string s, Font f, float width)
        {
            if (string.IsNullOrEmpty(s)) return s;
            if (g.MeasureString(s, f).Width <= width) return s;
            while (s.Length > 1 && g.MeasureString(s + "…", f).Width > width)
                s = s.Substring(0, s.Length - 1);
            return s + "…";
        }

        public static string FormatProjectName(string name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            if (string.Equals(name, "fhh", StringComparison.OrdinalIgnoreCase)) return "FHH";
            if (name.Length == 1) return name.ToUpperInvariant();
            return char.ToUpper(name[0]) + name.Substring(1);
        }
    }

    // ---------------- slim scrollbars ----------------
    // Replaces the heavy 3-D (arrow-button) native scrollbar chrome with a thin
    // flat track + pill thumb so it no longer crowds the right edge of the
    // content. The native scrollbar is kept (its hit-testing still drives the
    // wheel / keyboard / drag); we only (a) reserve a thinner non-client strip
    // in WM_NCCALCSIZE and (b) paint a slim thumb over it in WM_NCPAINT.

    internal static class SlimScroll
    {
        public const int WM_NCCALCSIZE = 0x83;
        public const int WM_NCPAINT = 0x85;
        public const int WM_VSCROLL = 0x115;
        public const int WM_HSCROLL = 0x114;
        public const int WM_MOUSEWHEEL = 0x20A;
        public const int WM_SIZE = 0x05;
        public const int WM_NCMOUSEMOVE = 0xA0;
        public const int WM_NCMOUSELEAVE = 0x2A2;

        private const int GWL_STYLE = -16;
        private const int WS_VSCROLL = 0x00200000;
        private const int WS_HSCROLL = 0x00100000;
        private const int SM_CXVSCROLL = 20;
        private const int SM_CYHSCROLL = 21;
        private const int OBJID_VSCROLL = -5;
        private const int OBJID_HSCROLL = -6;
        private const int DCX_WINDOW = 0x00000001;
        private const int DCX_CACHE = 0x00000002;
        private const int DCX_INTERSECTRGN = 0x00000040;
        private const int SB_VERT = 1;
        private const int SB_HORZ = 0;
        private const int SIF_ALL = 0x17;

        public static int BarWidth { get { return Math.Max(9, Dpi.Scaled(12)); } }

        private static Dictionary<IntPtr, bool> _hover = new Dictionary<IntPtr, bool>();

        [StructLayout(LayoutKind.Sequential)]
        private struct RECT { public int left, top, right, bottom; }

        [StructLayout(LayoutKind.Sequential)]
        private struct NCCALCSIZE_PARAMS
        {
            public RECT rgrc0;
            public RECT rgrc1;
            public RECT rgrc2;
            public IntPtr lppos;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct SCROLLBARINFO
        {
            public int cbSize;
            public RECT rcScrollBar;
            public int dxyLineButton;
            public int xyThumbTop;
            public int xyThumbBottom;
            public int reserved;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 6)]
            public int[] rgstate;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct SCROLLINFO
        {
            public int cbSize;
            public int fMask;
            public int nMin;
            public int nMax;
            public int nPage;
            public int nPos;
            public int nTrackPos;
        }

        [DllImport("user32.dll")]
        private static extern int GetWindowLong(IntPtr hWnd, int nIndex);
        [DllImport("user32.dll")]
        private static extern int GetSystemMetrics(int nIndex);
        [DllImport("user32.dll")]
        private static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
        [DllImport("user32.dll")]
        private static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);
        [DllImport("user32.dll")]
        private static extern IntPtr GetDCEx(IntPtr hWnd, IntPtr hrgnClip, uint flags);
        [DllImport("user32.dll")]
        private static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);
        [DllImport("user32.dll")]
        private static extern bool GetScrollBarInfo(IntPtr hwnd, int idObject, ref SCROLLBARINFO psbi);
        [DllImport("user32.dll")]
        private static extern bool GetScrollInfo(IntPtr hwnd, int fnBar, ref SCROLLINFO lpsi);
        [DllImport("gdi32.dll")]
        private static extern IntPtr CreateRectRgn(int nLeftRect, int nTopRect, int nRightRect, int nBottomRect);
        [DllImport("gdi32.dll")]
        private static extern int CombineRgn(IntPtr hrgnDest, IntPtr hrgnSrc1, IntPtr hrgnSrc2, int fnCombineMode);
        [DllImport("gdi32.dll")]
        private static extern bool DeleteObject(IntPtr hObject);
        [DllImport("user32.dll")]
        private static extern bool RedrawWindow(IntPtr hWnd, IntPtr lprcUpdate, IntPtr hrgnUpdate, uint flags);

        public static bool HasBar(Control c)
        {
            if (c == null || !c.IsHandleCreated || c.IsDisposed) return false;
            try { return (GetWindowLong(c.Handle, GWL_STYLE) & (WS_VSCROLL | WS_HSCROLL)) != 0; }
            catch { return false; }
        }

        public static void AfterWndProc(ref Message m, Control c)
        {
            switch (m.Msg)
            {
                case WM_NCCALCSIZE:
                    if (m.WParam != IntPtr.Zero)
                    {
                        var prc = (NCCALCSIZE_PARAMS)Marshal.PtrToStructure(m.LParam, typeof(NCCALCSIZE_PARAMS));
                        int style = GetWindowLong(c.Handle, GWL_STYLE);
                        int sysW = Dpi.Scaled(GetSystemMetrics(SM_CXVSCROLL));
                        int sysH = Dpi.Scaled(GetSystemMetrics(SM_CYHSCROLL));
                        int slim = BarWidth;
                        if ((style & WS_VSCROLL) != 0) prc.rgrc0.right += Math.Max(0, sysW - slim);
                        if ((style & WS_HSCROLL) != 0) prc.rgrc0.bottom += sysH;
                        Marshal.StructureToPtr(prc, m.LParam, false);
                        m.Result = IntPtr.Zero;
                    }
                    break;
                case WM_SIZE:
                    Paint(c, IntPtr.Zero);
                    break;
                case WM_NCMOUSEMOVE:
                    SetHover(c, true);
                    break;
                case WM_NCMOUSELEAVE:
                    SetHover(c, false);
                    break;
            }
        }

        public static void Paint(Control c, IntPtr hrgn)
        {
            if (c == null || c.IsDisposed || !c.IsHandleCreated) return;
            IntPtr hwnd = c.Handle;
            int style = GetWindowLong(hwnd, GWL_STYLE);
            bool v = (style & WS_VSCROLL) != 0;
            bool h = (style & WS_HSCROLL) != 0;
            if (!v && !h) return;

            RECT wr, cr;
            GetWindowRect(hwnd, out wr);
            GetClientRect(hwnd, out cr);
            int w = wr.right - wr.left;
            int ht = wr.bottom - wr.top;
            if (w <= 0 || ht <= 0) return;
            int cw = cr.right;
            int ch = cr.bottom;
            int sysW = Dpi.Scaled(GetSystemMetrics(SM_CXVSCROLL));
            int sysH = Dpi.Scaled(GetSystemMetrics(SM_CYHSCROLL));
            var sbiV2 = new SCROLLBARINFO();
            sbiV2.cbSize = Marshal.SizeOf(typeof(SCROLLBARINFO));
            sbiV2.rgstate = new int[6];
            if (v && GetScrollBarInfo(hwnd, OBJID_VSCROLL, ref sbiV2)) {
                int sw = sbiV2.rcScrollBar.right - sbiV2.rcScrollBar.left;
                if (sw > 0 && sw < 200) sysW = sw;
            }
            if (h && GetScrollBarInfo(hwnd, OBJID_HSCROLL, ref sbiV2)) {
                int sh = sbiV2.rcScrollBar.bottom - sbiV2.rcScrollBar.top;
                if (sh > 0 && sh < 200) sysH = sh;
            }

            // Build a clip region covering the FULL native scrollbar bands, not
            // just our thin [cw..w] strip. The OS scrollbar is sysW wide and its
            // left edge sits ~5px to the left of our slim strip (cw); that
            // overlap is where Windows paints its own light scrollbar face on top
            // of the client. If we leave it outside the clip, it is never
            // repainted and shows up as a stray white bar beside the scrollbar.
            IntPtr clip = hrgn;
            bool ownClip = false;
            if (clip == IntPtr.Zero || clip == (IntPtr)1)
            {
                IntPtr reg = IntPtr.Zero;
                if (v)
                {
                    // NB: hrgnClip for a DCX_WINDOW DC is window-relative, NOT
                    // screen-relative. Using wr.left/wr.top here clipped every
                    // self-made region to nothing, so whole-window NC repaints
                    // (wParam == 1) silently drew nothing and the native light
                    // scrollbar stayed visible.
                    IntPtr r = CreateRectRgn(w - sysW, 0, w, (h ? ch : ht));
                    reg = r;
                }
                if (h)
                {
                    IntPtr r = CreateRectRgn(0, ht - sysH, (v ? cw : w), ht);
                    if (reg == IntPtr.Zero) reg = r;
                    else { CombineRgn(reg, reg, r, 2 /*RGN_OR*/); DeleteObject(r); }
                }
                clip = reg;
                ownClip = reg != IntPtr.Zero;
            }

            IntPtr hdc = GetDCEx(hwnd, clip, DCX_WINDOW | DCX_CACHE | DCX_INTERSECTRGN);
            if (hdc == IntPtr.Zero) { if (ownClip) DeleteObject(clip); return; }
            try
            {
                var theme = MainForm.T;
                bool hover = GetHover(hwnd);

                using (var screenG = Graphics.FromHdc(hdc))
                {
                    if (v)
                    {
                        // Fill the entire native scrollbar band [w-sysW..w] with
                        // the control background so the OS light face in the
                        // overlap never shows; the slim track/thumb is drawn on
                        // top inside [cw..w]. Double-buffered via Bitmap.
                        int sLeft = w - sysW, sTop = 0, sRight = w, sBottom = h ? ch : ht;
                        var sbiV = new SCROLLBARINFO();
                        sbiV.cbSize = Marshal.SizeOf(typeof(SCROLLBARINFO));
                        sbiV.rgstate = new int[6];
                        if (GetScrollBarInfo(hwnd, OBJID_VSCROLL, ref sbiV)) {
                            int rL = sbiV.rcScrollBar.left - wr.left;
                            int rR = sbiV.rcScrollBar.right - wr.left;
                            if (rR > rL) { sLeft = rL; sRight = rR; }
                        }
                        int bandW = sRight - sLeft;
                        int bandH = sBottom - sTop;
                        if (bandW > 0 && bandH > 0)
                        {
                            using (var bmp = new Bitmap(bandW, bandH, System.Drawing.Imaging.PixelFormat.Format32bppPArgb))
                            {
                                using (var g = Graphics.FromImage(bmp))
                                {
                                    g.SmoothingMode = SmoothingMode.AntiAlias;
                                    g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                                    g.TranslateTransform(-sLeft, -sTop);

                                    using (var bg = new SolidBrush(c.BackColor))
                                        g.FillRectangle(bg, sLeft, sTop, bandW, bandH);

                                    var sbi = new SCROLLBARINFO();
                                    sbi.cbSize = Marshal.SizeOf(typeof(SCROLLBARINFO));
                                    sbi.rgstate = new int[6];
                                    if (GetScrollBarInfo(hwnd, OBJID_VSCROLL, ref sbi))
                                    {
                                        int sL = cw;
                                        int sR = w;
                                        int bt = 0;
                                        int bb = sBottom;
                                        if (sR > sL && bb > bt)
                                        {
                                            int barW = sR - sL;
                                            var track = new Rectangle(sL + 1, bt + 2, barW - 2, (bb - bt) - 4);
                                            using (var tb = new SolidBrush(Blend(c.BackColor, theme.Line, 0.45f)))
                                            using (var tp = Ui.Round(new RectangleF(track.X, track.Y, track.Width, track.Height), Math.Min(track.Width, track.Height) / 2f))
                                                g.FillPath(tb, tp);

                                            // Thumb rect from the authoritative scroll info.
                                            var si = new SCROLLINFO();
                                            si.cbSize = Marshal.SizeOf(typeof(SCROLLINFO));
                                            si.fMask = SIF_ALL;
                                            if (GetScrollInfo(hwnd, SB_VERT, ref si) && si.nMax >= si.nMin)
                                            {
                                                int content = si.nMax - si.nMin + 1;
                                                int trackLen = bb - bt;
                                                int arrow = barW;                 // native reserves a square arrow zone
                                                int usable = Math.Max(4, trackLen - 2 * arrow);
                                                int minThumb = Math.Max(18, barW * 2);
                                                int thumbSize = content > 0 ? (int)((double)si.nPage / content * trackLen) : trackLen;
                                                if (thumbSize < minThumb) thumbSize = minThumb;
                                                if (thumbSize > usable) thumbSize = usable;
                                                int maxScroll = Math.Max(0, (si.nMax - si.nMin) - si.nPage + 1);
                                                int maxThumb = Math.Max(0, usable - thumbSize);
                                                int thumbPos = maxScroll > 0 ? (int)((double)(si.nPos - si.nMin) / maxScroll * maxThumb) : 0;
                                                int tTop = bt + arrow + thumbPos;
                                                int tBot = tTop + thumbSize;
                                                int pad = 3;
                                                var thumb = new Rectangle(sL + pad, tTop, barW - pad * 2, tBot - tTop);
                                                using (var br = new SolidBrush(ThumbColor(theme, hover)))
                                                using (var pp = Ui.Round(new RectangleF(thumb.X, thumb.Y, thumb.Width, thumb.Height), Math.Min(thumb.Width, thumb.Height) / 2f))
                                                    g.FillPath(br, pp);
                                            }
                                        }
                                    }
                                }
                                screenG.DrawImageUnscaled(bmp, sLeft, sTop);
                            }
                        }
                    }

                    if (h)
                    {
                        // Fill the whole native horizontal band so the OS light
                        // face never shows through in the overlap above our strip.
                        int sLeft = 0, sTop = ht - sysH, sRight = v ? cw : w, sBottom = ht;
                        var sbiH = new SCROLLBARINFO();
                        sbiH.cbSize = Marshal.SizeOf(typeof(SCROLLBARINFO));
                        sbiH.rgstate = new int[6];
                        if (GetScrollBarInfo(hwnd, OBJID_HSCROLL, ref sbiH)) {
                            int rT = sbiH.rcScrollBar.top - wr.top;
                            int rB = sbiH.rcScrollBar.bottom - wr.top;
                            if (rB > rT) { sTop = rT; sBottom = rB; }
                        }
                        int bandW = sRight - sLeft;
                        int bandH = sBottom - sTop;
                        if (bandW > 0 && bandH > 0)
                        {
                            using (var bmp = new Bitmap(bandW, bandH, System.Drawing.Imaging.PixelFormat.Format32bppPArgb))
                            {
                                using (var g = Graphics.FromImage(bmp))
                                {
                                    g.SmoothingMode = SmoothingMode.AntiAlias;
                                    g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                                    g.TranslateTransform(-sLeft, -sTop);

                                    using (var bg = new SolidBrush(c.BackColor))
                                        g.FillRectangle(bg, sLeft, sTop, bandW, bandH);

                                    var sbi = new SCROLLBARINFO();
                                    sbi.cbSize = Marshal.SizeOf(typeof(SCROLLBARINFO));
                                    sbi.rgstate = new int[6];
                                    if (GetScrollBarInfo(hwnd, OBJID_HSCROLL, ref sbi))
                                    {
                                        int sL = sbi.rcScrollBar.left - wr.left;
                                        int sR = sbi.rcScrollBar.right - wr.left;
                                        int bt = sbi.rcScrollBar.top - wr.top;
                                        int bb = sbi.rcScrollBar.bottom - wr.top;
                                        if (sR > sL && bb > bt)
                                        {
                                            int barH = bb - bt;
                                            var track = new Rectangle(sL + 2, bt + 1, (sR - sL) - 4, barH - 2);
                                            using (var tb = new SolidBrush(Blend(c.BackColor, theme.Line, 0.45f)))
                                            using (var tp = Ui.Round(new RectangleF(track.X, track.Y, track.Width, track.Height), Math.Min(track.Width, track.Height) / 2f))
                                                g.FillPath(tb, tp);

                                            var si = new SCROLLINFO();
                                            si.cbSize = Marshal.SizeOf(typeof(SCROLLINFO));
                                            si.fMask = SIF_ALL;
                                            if (GetScrollInfo(hwnd, SB_HORZ, ref si) && si.nMax >= si.nMin)
                                            {
                                                int content = si.nMax - si.nMin + 1;
                                                int trackLen = sR - sL;
                                                int arrow = barH;
                                                int usable = Math.Max(4, trackLen - 2 * arrow);
                                                int minThumb = Math.Max(18, barH * 2);
                                                int thumbSize = content > 0 ? (int)((double)si.nPage / content * trackLen) : trackLen;
                                                if (thumbSize < minThumb) thumbSize = minThumb;
                                                if (thumbSize > usable) thumbSize = usable;
                                                int maxScroll = Math.Max(0, (si.nMax - si.nMin) - si.nPage + 1);
                                                int maxThumb = Math.Max(0, usable - thumbSize);
                                                int thumbPos = maxScroll > 0 ? (int)((double)(si.nPos - si.nMin) / maxScroll * maxThumb) : 0;
                                                int tL = sL + arrow + thumbPos;
                                                int tR = tL + thumbSize;
                                                int pad = 3;
                                                var thumb = new Rectangle(tL, bt + pad, tR - tL, barH - pad * 2);
                                                using (var br = new SolidBrush(ThumbColor(theme, hover)))
                                                using (var pp = Ui.Round(new RectangleF(thumb.X, thumb.Y, thumb.Width, thumb.Height), Math.Min(thumb.Width, thumb.Height) / 2f))
                                                    g.FillPath(br, pp);
                                            }
                                        }
                                    }
                                }
                                screenG.DrawImageUnscaled(bmp, sLeft, sTop);
                            }
                        }
                    }

                    // blank the resize corner so the default 3-D square never shows
                    if (v && h)
                        using (var bg = new SolidBrush(c.BackColor))
                            screenG.FillRectangle(bg, cw, ch, w - cw, ht - ch);
                }
            }
            finally
            {
                ReleaseDC(hwnd, hdc);
                if (ownClip) DeleteObject(clip);
            }
        }

        private static void SetHover(Control c, bool v)
        {
            if (c == null || c.IsDisposed || !c.IsHandleCreated) return;
            IntPtr h = c.Handle;
            bool cur;
            if (!_hover.TryGetValue(h, out cur) || cur != v)
            {
                _hover[h] = v;
                Paint(c, IntPtr.Zero);
            }
        }

        private static bool GetHover(IntPtr h)
        {
            bool v; return _hover.TryGetValue(h, out v) && v;
        }

        private static Color ThumbColor(Theme t, bool hover)
        {
            if (t.Dark)
                return hover ? Color.FromArgb(165, 172, 192) : Color.FromArgb(108, 114, 134);
            return hover ? Color.FromArgb(120, 124, 122) : Color.FromArgb(168, 174, 170);
        }

        private static Color Blend(Color a, Color b, float f)
        {
            f = Math.Max(0f, Math.Min(1f, f));
            return Color.FromArgb(
                (int)(a.R + (b.R - a.R) * f),
                (int)(a.G + (b.G - a.G) * f),
                (int)(a.B + (b.B - a.B) * f));
        }
    }

    internal class DocListBox : ListBox
    {
        public DocListBox()
        {
            DoubleBuffered = true;
            Cursor = Cursors.Arrow;
            // NB: do NOT set AllPaintingInWmPaint here. That style makes the whole
            // control repaint on every WM_PAINT, and the row-hover handling
            // invalidations on each mouse move - together they made the entire list
            // flash continuously. OptimizedDoubleBuffer keeps per-row repaints
            // (hover/selection) flicker-free without the full-control repaint.
            SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
        }

        protected override void WndProc(ref Message m)
        {
            
            
            if (m.Msg == 0x007C && m.WParam == (IntPtr)(-16)) // WM_STYLECHANGING, GWL_STYLE
            {
                var style = (Native.STYLESTRUCT)Marshal.PtrToStructure(m.LParam, typeof(Native.STYLESTRUCT));
                style.styleNew &= ~0x00100000; // Force strip WS_HSCROLL
                Marshal.StructureToPtr(style, m.LParam, false);
            }
if (m.Msg == 0x007C && m.WParam == (IntPtr)(-16)) // WM_STYLECHANGING, GWL_STYLE
            {
                var style = (Native.STYLESTRUCT)Marshal.PtrToStructure(m.LParam, typeof(Native.STYLESTRUCT));
                style.styleNew &= ~0x00100000; // Force strip WS_HSCROLL
                Marshal.StructureToPtr(style, m.LParam, false);
            }
if (m.Msg == SlimScroll.WM_NCPAINT)
            {
                if (SlimScroll.HasBar(this))
                {
                    try { SlimScroll.Paint(this, m.WParam); return; }
                    catch {
            if ((m.Msg == 0x0115 || m.Msg == 0x0114 || m.Msg == 0x020A || m.Msg == 0x020E) && SlimScroll.HasBar(this))
            {
                Native.SendMessage(Handle, 0x000B, 0, 0); // WM_SETREDRAW = FALSE
            if ((m.Msg == 0x0115 || m.Msg == 0x0114 || m.Msg == 0x020A || m.Msg == 0x020E) && SlimScroll.HasBar(this))
            {
                Native.SendMessage(Handle, 0x000B, 0, 0); // WM_SETREDRAW = FALSE
                base.WndProc(ref m);
                Native.SendMessage(Handle, 0x000B, 1, 0); // WM_SETREDRAW = TRUE
                Invalidate(true);
                try { Native.RedrawWindow(Handle, IntPtr.Zero, IntPtr.Zero, 0x0501); } catch { }
                return;
            }

                base.WndProc(ref m);
                Native.SendMessage(Handle, 0x000B, 1, 0); // WM_SETREDRAW = TRUE
                Invalidate(true);
                try { Native.RedrawWindow(Handle, IntPtr.Zero, IntPtr.Zero, 0x0501); } catch { }
                return;
            }
 base.WndProc(ref m); return; }
                }
                base.WndProc(ref m); return;
            }
            base.WndProc(ref m);
            try { SlimScroll.AfterWndProc(ref m, this); } catch { }
        }
    }

    internal class SlimFlowPanel : FlowLayoutPanel
    {
        public SlimFlowPanel()
        {
            DoubleBuffered = true;
            Cursor = Cursors.Arrow;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            UpdateStyles();
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.Style |= 0x02000000; // WS_CLIPCHILDREN
                cp.ExStyle |= 0x02000000; // WS_EX_COMPOSITED
                return cp;
            }
        }

        protected override void OnScroll(ScrollEventArgs se)
        {
            base.OnScroll(se);
            Invalidate(true);
        }

        protected override void OnMouseWheel(MouseEventArgs e)
        {
            base.OnMouseWheel(e);
            Invalidate(true);
        }

        protected override void WndProc(ref Message m)
        {
            
            if (m.Msg == 0x007C && m.WParam == (IntPtr)(-16)) // WM_STYLECHANGING, GWL_STYLE
            {
                var style = (Native.STYLESTRUCT)Marshal.PtrToStructure(m.LParam, typeof(Native.STYLESTRUCT));
                style.styleNew &= ~0x00100000; // Force strip WS_HSCROLL
                Marshal.StructureToPtr(style, m.LParam, false);
            }
if (m.Msg == SlimScroll.WM_NCPAINT)
            {
                if (SlimScroll.HasBar(this))
                {
                    try { SlimScroll.Paint(this, m.WParam); return; }
                    catch {
            if ((m.Msg == 0x0115 || m.Msg == 0x0114 || m.Msg == 0x020A || m.Msg == 0x020E) && SlimScroll.HasBar(this))
            {
                Native.SendMessage(Handle, 0x000B, 0, 0); // WM_SETREDRAW = FALSE
                base.WndProc(ref m);
                Native.SendMessage(Handle, 0x000B, 1, 0); // WM_SETREDRAW = TRUE
                Invalidate(true);
                try { Native.RedrawWindow(Handle, IntPtr.Zero, IntPtr.Zero, 0x0501); } catch { }
                return;
            }
 base.WndProc(ref m); return; }
                }
                base.WndProc(ref m); return;
            }
            base.WndProc(ref m);
            try { SlimScroll.AfterWndProc(ref m, this); } catch { }
        }
    }

    internal class SlimRichTextBox : RichTextBox
    {
        protected override void WndProc(ref Message m)
        {
            if (m.Msg == SlimScroll.WM_NCPAINT)
            {
                if (SlimScroll.HasBar(this))
                {
                    try { SlimScroll.Paint(this, m.WParam); return; }
                    catch {
            if ((m.Msg == 0x0115 || m.Msg == 0x0114 || m.Msg == 0x020A || m.Msg == 0x020E) && SlimScroll.HasBar(this))
            {
                Native.SendMessage(Handle, 0x000B, 0, 0); // WM_SETREDRAW = FALSE
                base.WndProc(ref m);
                Native.SendMessage(Handle, 0x000B, 1, 0); // WM_SETREDRAW = TRUE
                Invalidate(true);
                try { Native.RedrawWindow(Handle, IntPtr.Zero, IntPtr.Zero, 0x0501); } catch { }
                return;
            }
 base.WndProc(ref m); return; }
                }
                base.WndProc(ref m); return;
            }
            base.WndProc(ref m);
            try { SlimScroll.AfterWndProc(ref m, this); } catch { }
        }
    }

    internal class Card : DbPanel
    {
        public int Radius = 14;
        public Action<Graphics> OnPaintExtra;

        public Card()
        {
            Radius = Dpi.Scaled(14);
            BackColor = MainForm.T.Surface;
            Cursor = Cursors.Arrow;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            UpdateStyles();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            var theme = MainForm.T;
            Color parentBg = Parent != null && Parent.BackColor != Color.Transparent && !Parent.BackColor.IsEmpty
                ? Parent.BackColor : theme.Bg;
            using (var bg = new SolidBrush(parentBg))
                g.FillRectangle(bg, ClientRectangle);
            var r = new RectangleF(0.5f, 0.5f, Width - 1f, Height - 1f);
            using (var path = Ui.Round(r, Radius))
            {
                using (var fill = new SolidBrush(theme.Surface))
                    g.FillPath(fill, path);
                using (var pen = new Pen(theme.Line, 1f))
                    g.DrawPath(pen, path);
            }
            if (OnPaintExtra != null) OnPaintExtra(g);
            base.OnPaint(e);
        }
    }

    internal class FlatButton : Control
    {
        public int Kind = 0; // 0 ghost, 1 primary, 2 danger ghost, 3 subtle
        public int Radius = 7;
        private bool _hover;
        private bool _down;

        public FlatButton()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            Height = Dpi.Scaled(30);
            Radius = Dpi.Scaled(7);
            Cursor = Cursors.Hand;
        }

        private Color TextColor(Theme t)
        {
            if (!Enabled) return t.Muted;
            if (Kind == 1) return t.Dark ? Color.FromArgb(9, 24, 19) : Color.White;
            if (Kind == 2) return t.Danger;
            return t.Text;
        }

        private Color BackColorFor(Theme t)
        {
            if (!Enabled) return Kind == 1 ? Ui.Shift(t.Accent, -40) : t.Surface;
            if (Kind == 1) return _down ? Ui.Shift(t.Accent, -28) : (_hover ? Ui.Shift(t.Accent, -12) : t.Accent);
            if (Kind == 3) return _hover ? t.Hover : t.Surface2;
            return _down ? t.Surface2 : (_hover ? t.Hover : t.Surface);
        }

        private Color GetParentBg(Theme t)
        {
            if (Parent is Card) return t.Surface;
            if (Parent != null && Parent.BackColor != Color.Transparent && !Parent.BackColor.IsEmpty)
                return Parent.BackColor;
            return t.Bg;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            var t = MainForm.T;
            g.Clear(GetParentBg(t));

            var r = new RectangleF(0.5f, 0.5f, Width - 1f, Height - 1f);
            using (var path = Ui.Round(r, Radius))
            {
                using (var b = new SolidBrush(BackColorFor(t)))
                    g.FillPath(b, path);
                if (Kind != 1 && Kind != 3)
                {
                    var bc = !Enabled ? t.Line : (_hover ? Ui.Shift(t.Line, 24) : t.Line);
                    using (var pen = new Pen(bc, 1f))
                        g.DrawPath(pen, path);
                }
            }
            TextRenderer.DrawText(g, Text, Font, ClientRectangle, TextColor(t),
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
        }

        protected override void OnMouseEnter(EventArgs e) { _hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { _hover = false; _down = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { _down = true; Invalidate(); base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { _down = false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnTextChanged(EventArgs e) { Invalidate(); base.OnTextChanged(e); }
        protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }
    }

    internal class Pill : Control
    {
        public Color Fill = Color.Gray;
        public Color Fore = Color.White;

        public Pill()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
            Height = Dpi.Scaled(22);
        }

        public void Set(string text, Color fill, Color fore)
        {
            Text = text ?? "";
            Fill = fill;
            Fore = fore;
            Height = Dpi.Scaled(22);
            Size sz = TextRenderer.MeasureText(Text, Font);
            Width = Math.Max(Dpi.Scaled(30), sz.Width + Dpi.Scaled(16));
            Invalidate();
        }

        private Color GetParentBg(Theme t)
        {
            if (Parent is Card) return t.Surface;
            if (Parent != null && Parent.BackColor != Color.Transparent && !Parent.BackColor.IsEmpty)
                return Parent.BackColor;
            return t.Bg;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            var t = MainForm.T;
            g.Clear(GetParentBg(t));

            var r = new RectangleF(0.5f, 0.5f, Width - 1f, Height - 1f);
            using (var path = Ui.Round(r, (Height - 1f) / 2f))
            using (var b = new SolidBrush(Fill))
                g.FillPath(b, path);
            TextRenderer.DrawText(g, Text, Font, ClientRectangle, Fore,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
        }
    }

    internal class NavItem : DbPanel
    {
        public string Glyph;
        public string Label;
        public string Badge;
        public bool Active;
        private bool _hover;

        public NavItem(string glyph, string label)
        {
            Glyph = glyph;
            Label = label;
            Height = Dpi.Scaled(46);
            Cursor = Cursors.Hand;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
        }

        public void SetBadge(string n)
        {
            Badge = n;
            Invalidate();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            var t = MainForm.T;
            g.Clear(t.Side);
            int padX = Dpi.Scaled(6);
            int padY = Dpi.Scaled(2);
            var rc = new Rectangle(padX, padY, Width - padX * 2, Height - padY * 2);
            if (Active || _hover)
            {
                using (var path = Ui.Round(new RectangleF(rc.X, rc.Y, rc.Width, rc.Height), Dpi.Scaled(8)))
                using (var b = new SolidBrush(Active ? t.AccentSoft : t.Hover))
                    g.FillPath(b, path);
            }
            if (Active)
            {
                using (var b = new SolidBrush(t.Accent))
                    g.FillRectangle(b, padX, rc.Y + Dpi.Scaled(8), Dpi.Scaled(3), rc.Height - Dpi.Scaled(16));
            }
            var fg = Active ? t.Accent : (_hover ? t.Text : t.Muted);

            bool compact = Width < Dpi.Scaled(110);
            if (compact)
            {
                using (var glyphFont = new Font("Segoe UI", 13.5f))
                {
                    TextRenderer.DrawText(g, Glyph, glyphFont, new Rectangle(rc.X, rc.Y, rc.Width, rc.Height), fg,
                        TextFormatFlags.VerticalCenter | TextFormatFlags.HorizontalCenter);
                }
                if (!string.IsNullOrEmpty(Badge))
                {
                    int dotSize = Dpi.Scaled(8);
                    var dotRect = new Rectangle(rc.Right - dotSize - Dpi.Scaled(4), rc.Y + Dpi.Scaled(6), dotSize, dotSize);
                    using (var b = new SolidBrush(t.Danger))
                        g.FillEllipse(b, dotRect);
                }
            }
            else
            {
                using (var glyphFont = new Font("Segoe UI", 13f))
                {
                    TextRenderer.DrawText(g, Glyph, glyphFont, new Rectangle(rc.X + Dpi.Scaled(10), rc.Y, Dpi.Scaled(30), rc.Height), fg,
                        TextFormatFlags.VerticalCenter | TextFormatFlags.HorizontalCenter);
                }
                int badgeW = !string.IsNullOrEmpty(Badge) ? Dpi.Scaled(56) : Dpi.Scaled(14);
                int lw = rc.Width - Dpi.Scaled(46) - badgeW;
                using (var labelFont = new Font("Segoe UI Semibold", 10f))
                {
                    TextRenderer.DrawText(g, Label, labelFont, new Rectangle(rc.X + Dpi.Scaled(46), rc.Y, Math.Max(20, lw), rc.Height), Active ? t.Text : fg,
                        TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
                }
                if (!string.IsNullOrEmpty(Badge))
                {
                    using (var badgeFont = new Font("Segoe UI Semibold", 9f))
                    {
                        SizeF sz = TextRenderer.MeasureText(g, Badge, badgeFont);
                        int bw = (int)sz.Width + Dpi.Scaled(14);
                        int bh = Dpi.Scaled(22);
                        var br = new Rectangle(rc.Right - bw - Dpi.Scaled(4), rc.Y + (rc.Height - bh) / 2, bw, bh);
                        using (var path = Ui.Round(new RectangleF(br.X, br.Y, br.Width, br.Height), bh / 2f))
                        using (var b = new SolidBrush(t.DangerSoft))
                            g.FillPath(b, path);
                        TextRenderer.DrawText(g, Badge, badgeFont, br, t.Danger,
                            TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
                    }
                }
            }
        }

        protected override void OnMouseEnter(EventArgs e) { _hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { _hover = false; Invalidate(); base.OnMouseLeave(e); }
    }

    internal class DocRow
    {
        public string Rel;
        public string Person;
        public double Mb = -1;
        public bool Ignored;
    }

    // ---------------- main form ----------------

    internal class MainForm : Form
    {
        private int _sidebarWidth = Dpi.Scaled(200);
        private static int StatusHeight { get { return Dpi.Scaled(34); } }

        private static Theme _theme = Theme.Make(true);
        public static Theme T { get { return _theme; } }

        private readonly string _baseDir;
        private readonly string _pythonExe;
        private readonly string _hubPy;
        private readonly JavaScriptSerializer _json = new JavaScriptSerializer();
        private readonly string _statePath;

        private DbPanel _content;
        private Panel _navPanel;
        private Splitter _splitter;
        private Label _brand;
        private Label _brandSub;
        private List<NavItem> _navItems = new List<NavItem>();
        private List<Panel> _pages = new List<Panel>();
        private int _page = 0;

        private FlowLayoutPanel _dash;
        private FlowLayoutPanel _tilesRow;
        private DocListBox _docs;
        private Label _healthEmpty;
        private Panel _healthToolbar;
        private Label _navCaption;
        private Label _logEmpty;
        private TextBox _search;
        private ComboBox _sort;
        private Pill _countPill;
        private FlatButton _segPending;
        private FlatButton _segIgnored;
        private FlatButton _importBtn;
        private FlatButton _ignoreBtn;
        private FlatButton _refreshBtn;
        private FlowLayoutPanel _apps;
        private RichTextBox _log;
        private FlatButton _autoscrollBtn;
        private bool _autoscroll = true;
        private Label _stampLabel;
        private Pill _watchPill;
        private FlatButton _themeBtn;
        private FlatButton _exitBtn;
        private CheckBox _apkCheck;
        private FlowLayoutPanel _settingsFlow;

        private volatile bool _busy;
        private bool _forceExit = false;
        private NotifyIcon _tray;
        private volatile bool _refreshing;
        private bool _showIgnored;
        private string _watchDir = "";
        private Dictionary<string, object> _status;
        private List<Dictionary<string, object>> _pending = new List<Dictionary<string, object>>();
        private List<string> _ignoredList = new List<string>();
        private List<DocRow> _rows = new List<DocRow>();
        private string _lastJson;
        private DateTime _lastRefresh = DateTime.MinValue;
        private System.Windows.Forms.Timer _pollTimer;

        private List<DeviceCard> _deviceCards = new List<DeviceCard>();
        private FileSystemWatcher _conduitWatcher;
        private System.Windows.Forms.Timer _conduitDebounceTimer;
        private System.Windows.Forms.Timer _deviceTimer;

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.Style |= 0x02000000; // WS_CLIPCHILDREN
                cp.ExStyle |= 0x02000000; // WS_EX_COMPOSITED
                return cp;
            }
        }

        public MainForm()
        {
            _baseDir = AppDomain.CurrentDomain.BaseDirectory;
            _pythonExe = Path.Combine(_baseDir, ".venv", "Scripts", "python.exe");
            _hubPy = Path.Combine(_baseDir, "hub.py");
            _statePath = Path.Combine(_baseDir, "gui_state.json");

            bool dark = true;
            int x = -1, y = -1, w = Dpi.Scaled(1040), h = Dpi.Scaled(760); bool max = false;
            try
            {
                var st = _json.Deserialize<Dictionary<string, object>>(File.ReadAllText(_statePath));
                if (st != null)
                {
                    object v;
                    if (st.TryGetValue("dark", out v)) dark = Convert.ToBoolean(v);
                    if (st.TryGetValue("x", out v)) x = Convert.ToInt32(v);
                    if (st.TryGetValue("y", out v)) y = Convert.ToInt32(v);
                    if (st.TryGetValue("w", out v)) w = Convert.ToInt32(v);
                    if (st.TryGetValue("h", out v)) h = Convert.ToInt32(v);
                    if (st.TryGetValue("max", out v)) max = Convert.ToBoolean(v);
                    if (st.TryGetValue("sidebar_w", out v)) _sidebarWidth = Convert.ToInt32(v);
                }
            }
            catch { }
            _sidebarWidth = Math.Max(Dpi.Scaled(56), Math.Min(Dpi.Scaled(360), _sidebarWidth));
            _theme = Theme.Make(dark);

            try
            {
                var cfg0 = LoadRawConfig();
                object wd;
                if (cfg0.TryGetValue("health_watch_dir", out wd) && wd != null)
                    _watchDir = ResolveVars(wd.ToString(), cfg0);
            }
            catch { }

            Text = "Hub \u2014 Control Center";
            Font = new Font("Segoe UI", 9.5f);
            Cursor = Cursors.Arrow;
            StartPosition = x >= 0 ? FormStartPosition.Manual : FormStartPosition.CenterScreen;
            if (x >= 0) { StartPosition = FormStartPosition.Manual; Location = new Point(x, y); }
            MinimumSize = new Size(Dpi.Scaled(860), Dpi.Scaled(600));
            Size = new Size(Math.Max(MinimumSize.Width, w), Math.Max(MinimumSize.Height, h));
            if (max) { WindowState = FormWindowState.Maximized; }
            BackColor = _theme.Bg;
            // App icon: taken from the Win32 icon embedded in this .exe by the
            // csc /win32icon build step, so the window, taskbar, title bar and
            // any .lnk pointing at the executable all share one asset.
            try { Icon = System.Drawing.Icon.ExtractAssociatedIcon(
                System.Windows.Forms.Application.ExecutablePath); }
            catch { }
            KeyPreview = true;
            KeyDown += OnKeyDown;

            BuildUi();
            Native.ApplyTitleBarTheme(Handle, _theme.Dark);
            CreateTray();

            Load += delegate { RefreshData(); };
            _pollTimer = new System.Windows.Forms.Timer();
            _pollTimer.Interval = 8000;
            _pollTimer.Tick += delegate { if (!_busy && !_refreshing) RefreshData(); };
            _pollTimer.Start();

            // Setup live, premium device status watcher & independent fast refresh
            try
            {
                string conduitDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Conduit");
                if (Directory.Exists(conduitDir))
                {
                    _conduitDebounceTimer = new System.Windows.Forms.Timer();
                    _conduitDebounceTimer.Interval = 100;
                    _conduitDebounceTimer.Tick += delegate
                    {
                        _conduitDebounceTimer.Stop();
                        UpdateDeviceCardsOnly();
                    };

                    _conduitWatcher = new FileSystemWatcher(conduitDir, "config.json");
                    _conduitWatcher.NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.Size | NotifyFilters.CreationTime;
                    _conduitWatcher.Changed += delegate { BeginInvokeIfReady(delegate { if (_conduitDebounceTimer != null) { _conduitDebounceTimer.Stop(); _conduitDebounceTimer.Start(); } }); };
                    _conduitWatcher.Created += delegate { BeginInvokeIfReady(delegate { if (_conduitDebounceTimer != null) { _conduitDebounceTimer.Stop(); _conduitDebounceTimer.Start(); } }); };
                    _conduitWatcher.EnableRaisingEvents = true;
                }
            }
            catch { }

            _deviceTimer = new System.Windows.Forms.Timer();
            _deviceTimer.Interval = 4000;
            _deviceTimer.Tick += delegate { UpdateDeviceCardsOnly(); };
            _deviceTimer.Start();

            FormClosing += delegate (object s, FormClosingEventArgs e)
            {
                // Closing via the [X] / Alt+F4 only hides to the tray, so the app
                // keeps running in the notification area. A real exit goes through
                // ExitApp(), which sets _forceExit.
                if (!_forceExit && e.CloseReason == CloseReason.UserClosing)
                {
                    e.Cancel = true;
                    HideToTray();
                    return;
                }
                try
                {
                    _pollTimer.Stop();
                    SaveState();
                }
                catch { }
                if (_busy)
                {
                    DialogResult r = MessageBox.Show(this,
                        "A task is still running. Quit anyway?", "Hub",
                        MessageBoxButtons.YesNo, MessageBoxIcon.Question);
                    if (r == DialogResult.No) e.Cancel = true;
                }
            };
            FormClosed += delegate
            {
                if (_tray != null) { _tray.Visible = false; _tray.Dispose(); }
                if (_conduitWatcher != null) { _conduitWatcher.Dispose(); _conduitWatcher = null; }
                if (_conduitDebounceTimer != null) { _conduitDebounceTimer.Dispose(); _conduitDebounceTimer = null; }
                if (_deviceTimer != null) { _deviceTimer.Dispose(); _deviceTimer = null; }
            };
        }

        private void CreateTray()
        {
            _tray = new NotifyIcon();
            _tray.Icon = Icon;
            _tray.Text = "Hub \u2014 Control Center";
            _tray.Visible = true;
            _tray.DoubleClick += delegate { RestoreFromTray(); };
            var menu = new ContextMenuStrip();
            menu.Items.Add("Open", null, delegate { RestoreFromTray(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Exit", null, delegate { ExitApp(); });
            _tray.ContextMenuStrip = menu;
        }

        private void HideToTray()
        {
            if (_tray != null) _tray.Visible = true;
            Hide();
        }

        internal void RestoreFromTray()
        {
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            Show();
            Activate();
        }

        private void ExitApp()
        {
            _forceExit = true;
            Close();
        }

        private void SaveState()
        {
            try
            {
                var st = new Dictionary<string, object>();
                st["dark"] = _theme.Dark;
                if (WindowState == FormWindowState.Normal)
                {
                    st["x"] = Location.X; st["y"] = Location.Y;
                    st["w"] = Size.Width; st["h"] = Size.Height;
                }
                st["max"] = WindowState == FormWindowState.Maximized;
                st["sidebar_w"] = _sidebarWidth;
                File.WriteAllText(_statePath, _json.Serialize(st));
            }
            catch { }
        }

        public void PreselectTab(int index)
        {
            if (index >= 0 && index < _pages.Count) SelectPage(index);
        }

        // ---------------- UI construction ----------------

        private void ClearContainer(Control parent)
        {
            Control[] kids = new Control[parent.Controls.Count];
            parent.Controls.CopyTo(kids, 0);
            parent.Controls.Clear();
            foreach (Control c in kids)
            {
                ClearContainer(c);
                c.Dispose();
            }
        }

        private void BuildUi()
        {
            ClearContainer(this);
            BackColor = _theme.Bg;

            var status = BuildStatusBar();
            status.SendToBack();

            _navPanel = new DbPanel();
            _navPanel.Dock = DockStyle.Left;
            _navPanel.Width = _sidebarWidth;
            _navPanel.MinimumSize = new Size(Dpi.Scaled(56), 0);
            _navPanel.MaximumSize = new Size(Dpi.Scaled(360), 0);
            _navPanel.BackColor = _theme.Side;
            _navPanel.Paint += PaintSidebar;
            _navPanel.Resize += delegate { LayoutSidebar(); };
            Controls.Add(_navPanel);

            _splitter = new Splitter();
            _splitter.Dock = DockStyle.Left;
            _splitter.Width = Dpi.Scaled(4);
            _splitter.BackColor = _theme.Side;
            _splitter.Cursor = Cursors.VSplit;
            _splitter.MinSize = Dpi.Scaled(56);
            _splitter.MinExtra = Dpi.Scaled(300);
            _splitter.SplitterMoved += delegate
            {
                _sidebarWidth = _navPanel.Width;
                LayoutSidebar();
                SaveState();
            };
            _splitter.Paint += delegate (object s, PaintEventArgs e)
            {
                using (var p = new Pen(_theme.Line, 1f))
                    e.Graphics.DrawLine(p, 0, 0, 0, _splitter.Height);
            };
            Controls.Add(_splitter);

            _content = new DbPanel();
            _content.Dock = DockStyle.Fill;
            _content.BackColor = _theme.Bg;
            _content.Padding = new Padding(0);
            Controls.Add(_content);
            _content.BringToFront();

            _pages = new List<Panel>();
            _pages.Add(BuildDashPage());
            _pages.Add(BuildHealthPage());
            _pages.Add(BuildAppsPage());
            _pages.Add(BuildLogPage());
            _pages.Add(BuildSettingsPage());
            foreach (var p in _pages)
            {
                p.Dock = DockStyle.Fill;
                _content.Controls.Add(p);
                p.BringToFront();
            }

            string[] glyphs = { "\u2302", "\u2665", "\u25A6", "\u2261", "\u2699" };
            string[] labels = { "Dashboard", "Health Docs", "Apps", "Activity", "Settings" };
            _navCaption = new Label();
            _navCaption.Text = "WORKSPACE";
            _navCaption.Font = new Font("Segoe UI Semibold", 8f);
            _navCaption.ForeColor = _theme.Muted;
            _navCaption.BackColor = _theme.Side;
            _navCaption.AutoSize = false;
            _navCaption.TextAlign = ContentAlignment.MiddleLeft;
            _navCaption.Size = new Size(_sidebarWidth, Dpi.Scaled(16));
            _navCaption.Location = new Point(Dpi.Scaled(22), Dpi.Scaled(78));
            _navPanel.Controls.Add(_navCaption);

            _navItems = new List<NavItem>();
            int ny = Dpi.Scaled(100);
            int stepY = Dpi.Scaled(46);
            for (int i = 0; i < 5; i++)
            {
                var it = new NavItem(glyphs[i], labels[i]);
                it.Location = new Point(0, ny);
                it.Width = _sidebarWidth;
                int idx = i;
                it.Click += delegate { SelectPage(idx); };
                _navPanel.Controls.Add(it);
                _navItems.Add(it);
                ny += stepY;
            }
            _brand = new Label();
            _brand.Text = "HUB";
            _brand.Font = new Font("Segoe UI", 16f, FontStyle.Bold);
            _brand.ForeColor = _theme.Text;
            _brand.BackColor = _theme.Side;
            _brand.AutoSize = false;
            _brand.Size = new Size(_sidebarWidth, Dpi.Scaled(34));
            _brand.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(18));
            _brand.TextAlign = ContentAlignment.MiddleLeft;
            _navPanel.Controls.Add(_brand);

            _brandSub = new Label();
            _brandSub.Text = "Control Center";
            _brandSub.Font = new Font("Segoe UI Semibold", 8.5f);
            _brandSub.ForeColor = _theme.Muted;
            _brandSub.BackColor = _theme.Side;
            _brandSub.AutoSize = false;
            _brandSub.Size = new Size(_sidebarWidth, Dpi.Scaled(18));
            _brandSub.Location = new Point(Dpi.Scaled(21), Dpi.Scaled(50));
            _brandSub.TextAlign = ContentAlignment.MiddleLeft;
            _navPanel.Controls.Add(_brandSub);

            LayoutSidebar();

            // Scrollbars are owner-drawn by SlimScroll; native theming is unused.

            SelectPage(_page);
            UpdateNavBadge();
            UpdateStatusBar();
        }

        private void LayoutSidebar()
        {
            if (_navPanel == null) return;
            bool compact = _navPanel.Width < Dpi.Scaled(110);
            if (_brand != null)
            {
                _brand.Width = _navPanel.Width - Dpi.Scaled(6);
                if (compact)
                {
                    _brand.Location = new Point(0, Dpi.Scaled(16));
                    _brand.TextAlign = ContentAlignment.MiddleCenter;
                }
                else
                {
                    _brand.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(18));
                    _brand.TextAlign = ContentAlignment.MiddleLeft;
                }
            }
            if (_brandSub != null)
            {
                _brandSub.Visible = !compact;
                _brandSub.Width = _navPanel.Width - Dpi.Scaled(6);
                _brandSub.Location = new Point(Dpi.Scaled(21), Dpi.Scaled(50));
            }
            if (_navCaption != null)
            {
                _navCaption.Visible = !compact;
                _navCaption.Width = _navPanel.Width - Dpi.Scaled(6);
            }
            if (_navItems != null)
            {
                foreach (var it in _navItems)
                {
                    it.Width = _navPanel.Width;
                    it.Invalidate();
                }
            }
            if (_stampLabel != null)
            {
                int minX = _watchPill != null ? _watchPill.Right + Dpi.Scaled(14) : Dpi.Scaled(120);
                _stampLabel.Location = new Point(Math.Max(minX, _navPanel.Width + Dpi.Scaled(14)), Dpi.Scaled(8));
            }
            SizeDashChildren();
            _navPanel.Invalidate();
        }

        private void PaintSidebar(object s, PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (var p = new Pen(_theme.Line, 1f))
                g.DrawLine(p, _navPanel.Width - 1, 0, _navPanel.Width - 1, Height);
        }

        private Panel BuildStatusBar()
        {
            var bar = new DbPanel();
            bar.Dock = DockStyle.Bottom;
            bar.Height = StatusHeight;
            bar.BackColor = _theme.Side;
            bar.Paint += delegate (object s, PaintEventArgs e)
            {
                using (var p = new Pen(_theme.Line, 1f))
                    e.Graphics.DrawLine(p, 0, 0, bar.Width, 0);
            };

            _watchPill = new Pill();
            _watchPill.Font = new Font("Segoe UI", 9f);
            _watchPill.Location = new Point(Dpi.Scaled(12), Dpi.Scaled(5));
            _watchPill.Set("watcher", _theme.Chip, _theme.Muted);
            _watchPill.Click += delegate { SelectPage(0); };
            bar.Controls.Add(_watchPill);

            _stampLabel = new Label();
            _stampLabel.Font = new Font("Segoe UI", 9f);
            _stampLabel.ForeColor = _theme.Muted;
            _stampLabel.BackColor = _theme.Side;
            _stampLabel.AutoSize = true;
            _stampLabel.Text = "";
            _stampLabel.Location = new Point(_sidebarWidth + Dpi.Scaled(14), Dpi.Scaled(8));
            bar.Controls.Add(_stampLabel);

            _themeBtn = new FlatButton();
            _themeBtn.Kind = 3;
            _themeBtn.Font = new Font("Segoe UI", 9f);
            _themeBtn.Size = new Size(Dpi.Scaled(96), Dpi.Scaled(24));
            _themeBtn.Radius = Dpi.Scaled(6);
            _themeBtn.Text = _theme.Dark ? "\u263C Light" : "\u263E Dark";
            _themeBtn.Click += delegate { ToggleTheme(); };
            bar.Controls.Add(_themeBtn);

            _exitBtn = new FlatButton();
            _exitBtn.Kind = 3;
            _exitBtn.Font = new Font("Segoe UI", 9f);
            _exitBtn.Size = new Size(Dpi.Scaled(60), Dpi.Scaled(24));
            _exitBtn.Radius = Dpi.Scaled(6);
            _exitBtn.Text = "Exit";
            _exitBtn.Click += delegate { ExitApp(); };
            bar.Controls.Add(_exitBtn);

            var ver = new Label();
            ver.Font = new Font("Segoe UI", 9f);
            ver.ForeColor = _theme.Muted;
            ver.BackColor = _theme.Side;
            ver.AutoSize = true;
            ver.Text = "Hub v2.0";
            ver.Location = new Point(0, Dpi.Scaled(8));
            bar.Controls.Add(ver);
            EventHandler layoutBar = delegate
            {
                ver.Location = new Point(bar.Width - ver.Width - Dpi.Scaled(12), Dpi.Scaled(8));
                _themeBtn.Location = new Point(bar.Width - _themeBtn.Width - ver.Width - Dpi.Scaled(24), Dpi.Scaled(5));
                _exitBtn.Location = new Point(_themeBtn.Left - _exitBtn.Width - Dpi.Scaled(8), Dpi.Scaled(5));
            };
            bar.Resize += layoutBar;
            layoutBar(null, EventArgs.Empty);

            Controls.Add(bar);
            return bar;
        }

        private Panel PageShell()
        {
            var p = new DbPanel();
            p.BackColor = _theme.Bg;
            p.Padding = new Padding(Dpi.Scaled(20), Dpi.Scaled(16), Dpi.Scaled(20), Dpi.Scaled(12));
            return p;
        }

        private Label SectionLabel(string text)
        {
            var l = new Label();
            l.Text = text;
            l.UseMnemonic = false;
            l.Font = new Font("Segoe UI Semibold", 13.5f);
            l.ForeColor = _theme.Text;
            l.BackColor = _theme.Bg;
            l.AutoSize = true;
            return l;
        }

        private Panel BuildDashPage()
        {
            var page = PageShell();
            var header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = Dpi.Scaled(44);
            header.BackColor = _theme.Bg;
            _apkCheck = new CheckBox();
            _apkCheck.Text = "Also build Android APK";
            _apkCheck.Font = new Font("Segoe UI", 9.5f);
            _apkCheck.AutoSize = true;
            _apkCheck.ForeColor = _theme.Muted;
            _apkCheck.BackColor = _theme.Bg;
            _apkCheck.Dock = DockStyle.Right;
            _apkCheck.Padding = new Padding(0, Dpi.Scaled(8), Dpi.Scaled(4), 0);
            header.Controls.Add(_apkCheck);
            var h1 = SectionLabel("Overview");
            h1.Dock = DockStyle.Left;
            h1.Padding = new Padding(0, Dpi.Scaled(2), 0, 0);
            header.Controls.Add(h1);

            _dash = new SlimFlowPanel();
            _dash.Dock = DockStyle.Fill;
            _dash.FlowDirection = FlowDirection.TopDown;
            _dash.WrapContents = false;
            _dash.AutoScroll = true;
            _dash.BackColor = _theme.Bg;
            _dash.Padding = new Padding(0, Dpi.Scaled(6), Dpi.Scaled(2), 0);
            _dash.Resize += delegate { SizeDashChildren(); };
            page.Controls.Add(_dash);
            page.Controls.Add(header);
            return page;
        }

        private bool _sizingDash;

        private void SizeDashChildren()
        {
            if (_dash == null || !_dash.IsHandleCreated || _sizingDash) return;
            _sizingDash = true;
            try
            {
                _dash.HorizontalScroll.Enabled = false;
                // three passes: scrollbar visibility, child widths and the tiles
                // row layout all depend on each other; iterate to a stable state.
                // ClientSize already excludes any visible scrollbar; the small
                // constant slack avoids width oscillation at the exact boundary.
                for (int pass = 0; pass < 3; pass++)
                {
                    int w = Math.Max(Dpi.Scaled(320),
                        _dash.ClientSize.Width - _dash.Padding.Left - _dash.Padding.Right - Dpi.Scaled(3));
                    foreach (Control c in _dash.Controls)
                    {
                        if (c is Card || c is FlowLayoutPanel || c is TableLayoutPanel) c.Width = w;
                    }
                    if (_tilesRow != null) SizeTilesRow(_tilesRow, w);
                }
                int totalH = _dash.Padding.Top;
                foreach (Control c in _dash.Controls)
                    totalH += c.Height + c.Margin.Top + c.Margin.Bottom;
                bool needScroll = totalH > _dash.ClientSize.Height;
                if (_dash.HorizontalScroll.Visible)
                {
                    // FlowLayoutPanel keeps a stale horizontal range after the
                    // children shrink; a clean AutoScroll cycle clears it
                    _dash.AutoScroll = false;
                    _dash.AutoScroll = needScroll;
                }
                else if (_dash.AutoScroll != needScroll)
                {
                    _dash.AutoScroll = needScroll;
                }
                _dash.HorizontalScroll.Visible = false;
            }
            finally { _sizingDash = false; }
        }

        private void DarkScroll(Control c, string mode = null)
        {
            EventHandler h = null;
            h = delegate
            {
                c.HandleCreated -= h;
                if (!_theme.Dark) return;
                try
                {
                    string cls = mode == "combo" ? "DarkMode_CfD" : "DarkMode_Explorer";
                    Native.SetWindowTheme(c.Handle, cls, null);
                    Native.SetWindowTheme(c.Handle, "DarkMode_ScrollBar", null);
                }
                catch { }
            };
            if (c.IsHandleCreated) h(null, EventArgs.Empty);
            else c.HandleCreated += h;
        }

        private Panel BuildHealthPage()
        {
            var page = PageShell();
            var toolbar = new DbPanel();
            toolbar.Dock = DockStyle.Top;
            toolbar.Height = Dpi.Scaled(84);
            toolbar.BackColor = _theme.Bg;
            _healthToolbar = toolbar;

            _segPending = SegButton("Pending", true);
            _segPending.Click += delegate { if (_showIgnored) { _showIgnored = false; ApplyHealth(); } };
            toolbar.Controls.Add(_segPending);

            _segIgnored = SegButton("Ignored", false);
            _segIgnored.Click += delegate { if (!_showIgnored) { _showIgnored = true; ApplyHealth(); } };
            toolbar.Controls.Add(_segIgnored);

            _search = new TextBox();
            _search.BorderStyle = BorderStyle.FixedSingle;
            _search.BackColor = _theme.Surface2;
            _search.ForeColor = _theme.Text;
            _search.Font = new Font("Segoe UI", 10f);
            Native.SendMessage(_search.Handle, Native.EM_SETCUEBANNER, 1, "Search files or people…");
            _search.TextChanged += delegate { ApplyHealth(); };
            toolbar.Controls.Add(_search);

            _sort = new ComboBox();
            _sort.DropDownStyle = ComboBoxStyle.DropDownList;
            _sort.FlatStyle = FlatStyle.Flat;
            _sort.BackColor = _theme.Surface2;
            _sort.ForeColor = _theme.Text;
            _sort.Font = new Font("Segoe UI", 9.5f);
            _sort.DrawMode = DrawMode.OwnerDrawFixed;
            _sort.ItemHeight = Dpi.Scaled(20);
            _sort.DrawItem += DrawSortItem;
            _sort.Items.AddRange(new object[] { "Sort: Name", "Sort: Person", "Sort: Size" });
            _sort.SelectedIndex = 0;
            _sort.SelectedIndexChanged += delegate { ApplyHealth(); };
            DarkScroll(_sort, "combo");
            toolbar.Controls.Add(_sort);

            _countPill = new Pill();
            _countPill.Font = new Font("Segoe UI", 9f);
            _countPill.Set("0", _theme.Chip, _theme.Muted);
            toolbar.Controls.Add(_countPill);

            _ignoreBtn = GhostButton("Ignore selected", Dpi.Scaled(116));
            _ignoreBtn.Click += delegate { IgnoreOrRestoreSelected(); };
            toolbar.Controls.Add(_ignoreBtn);

            _refreshBtn = GhostButton("Refresh", Dpi.Scaled(80));
            _refreshBtn.Click += delegate { RefreshData(); };
            toolbar.Controls.Add(_refreshBtn);

            _importBtn = new FlatButton();
            _importBtn.Kind = 1;
            _importBtn.Text = "Import in Family Health Hub";
            _importBtn.Font = new Font("Segoe UI Semibold", 9.5f);
            _importBtn.Size = new Size(Dpi.Scaled(204), Dpi.Scaled(34));
            _importBtn.Click += delegate { StartJob("Launching FHH at the Hub import tab", new[] { "open", "fhh" }, false, _importBtn); };
            toolbar.Controls.Add(_importBtn);

            toolbar.Resize += delegate { LayoutHealthToolbar(toolbar); };
            LayoutHealthToolbar(toolbar);
            page.Controls.Add(toolbar);

            var listCard = new Card();
            listCard.Dock = DockStyle.Fill;
            listCard.Padding = new Padding(1);

            _docs = new DocListBox();
            _docs.DrawMode = DrawMode.OwnerDrawFixed;
            _docs.ItemHeight = Dpi.Scaled(50);
            _docs.BorderStyle = BorderStyle.None;
            _docs.BackColor = _theme.Surface;
            _docs.ForeColor = _theme.Text;
            _docs.Font = new Font("Segoe UI", 10f);
            // Multi-select: native Ctrl/Shift+click and Ctrl+A, drawn with the
            // same row highlight used for single selection (see DrawDocItem), so
            // it reads as part of the list rather than a bolted-on mode.
            _docs.SelectionMode = SelectionMode.MultiExtended;
            _docs.Dock = DockStyle.Fill;
            _docs.DrawItem += DrawDocItem;
            _docs.SelectedIndexChanged += delegate { UpdateHealthToolbarLabels(); };
            _docs.MouseMove += delegate (object s, MouseEventArgs e)
            {
                int idx = _docs.IndexFromPoint(e.Location);
                if (idx != _hoverIdx)
                {
                    int old = _hoverIdx;
                    _hoverIdx = idx;
                    if (old >= 0 && old < _docs.Items.Count)
                        _docs.Invalidate(_docs.GetItemRectangle(old));
                    if (idx >= 0 && idx < _docs.Items.Count)
                        _docs.Invalidate(_docs.GetItemRectangle(idx));
                }
            };
            _docs.MouseDown += delegate (object s, MouseEventArgs e2)
            {
                // Right-click selects like Explorer: a click on an unselected row
                // replaces the selection, while an already-selected row keeps the
                // multi-selection so the context menu can act on every chosen row.
                if (e2.Button == MouseButtons.Right)
                {
                    int idx = _docs.IndexFromPoint(e2.Location);
                    if (idx >= 0 && idx < _docs.Items.Count && !_docs.GetSelected(idx))
                    {
                        _docs.BeginUpdate();
                        _docs.ClearSelected();
                        _docs.SetSelected(idx, true);
                        _docs.EndUpdate();
                    }
                    UpdateHealthToolbarLabels();
                }
            };
            _docs.MouseLeave += delegate
            {
                if (_hoverIdx != -1)
                {
                    int old = _hoverIdx;
                    _hoverIdx = -1;
                    if (old >= 0 && old < _docs.Items.Count)
                        _docs.Invalidate(_docs.GetItemRectangle(old));
                }
            };
            _docs.DoubleClick += delegate
            {
                int idx = _docs.IndexFromPoint(_docs.PointToClient(Cursor.Position));
                if (idx >= 0 && idx < _rows.Count) OpenDocRow(_rows[idx]);
            };
            var menu = new ContextMenuStrip();
            menu.Items.Add("Open", null, delegate { OpenSelectedDoc(); });
            menu.Items.Add("Show in folder", null, delegate { OpenSelectedFolder(); });
            menu.Items.Add("Copy path", null, delegate { CopySelectedPath(); });
            menu.Items.Add(new ToolStripSeparator());
            _ignoreMenuItem = menu.Items.Add(_showIgnored ? "Restore" : "Ignore",
                null, delegate { IgnoreOrRestoreSelected(); });
            _docs.ContextMenuStrip = menu;
            listCard.Controls.Add(_docs);
            page.Controls.Add(listCard);
            UpdateHealthToolbarLabels();
            listCard.BringToFront();

            _healthEmpty = new Label();
            _healthEmpty.Font = new Font("Segoe UI", 11f);
            _healthEmpty.ForeColor = _theme.Muted;
            _healthEmpty.BackColor = _theme.Surface;
            _healthEmpty.AutoSize = false;
            _healthEmpty.Size = new Size(Dpi.Scaled(420), Dpi.Scaled(60));
            _healthEmpty.TextAlign = ContentAlignment.MiddleCenter;
            _healthEmpty.Visible = false;
            listCard.Controls.Add(_healthEmpty);
            listCard.Resize += delegate
            {
                _healthEmpty.Location = new Point((listCard.Width - _healthEmpty.Width) / 2, (listCard.Height - _healthEmpty.Height) / 2);
            };
            return page;
        }

        private int _hoverIdx = -1;
        private ToolStripItem _ignoreMenuItem;

        private void LayoutHealthToolbar(Panel toolbar)
        {
            if (toolbar == null || _segPending == null) return;
            int gap = Dpi.Scaled(8);
            int row1Top = Dpi.Scaled(2);
            int row2Top = Dpi.Scaled(44);
            int rowH = Dpi.Scaled(34);

            // Row 1 Left: Segmented Tabs [Pending] [Ignored] — width follows the text
            // (counts change at runtime, fixed widths would clip)
            Size sz1 = TextRenderer.MeasureText(_segPending.Text, _segPending.Font);
            _segPending.Size = new Size(sz1.Width + Dpi.Scaled(30), rowH);
            _segPending.Location = new Point(0, row1Top);

            Size sz2 = TextRenderer.MeasureText(_segIgnored.Text, _segIgnored.Font);
            _segIgnored.Size = new Size(sz2.Width + Dpi.Scaled(30), rowH);
            _segIgnored.Location = new Point(_segPending.Right + Dpi.Scaled(6), row1Top);

            // Row 1 Right: Action Buttons [Ignore] [Refresh] [Import]
            int r1 = toolbar.ClientSize.Width;
            if (_importBtn != null)
            {
                _importBtn.Text = toolbar.Width < Dpi.Scaled(680) ? "Import FHH" : "Import in Family Health Hub";
                int impW = toolbar.Width < Dpi.Scaled(680) ? Dpi.Scaled(110) : Dpi.Scaled(204);
                _importBtn.Size = new Size(impW, rowH);
                _importBtn.Location = new Point(r1 - _importBtn.Width, row1Top);
                r1 -= _importBtn.Width + gap;
            }
            if (_refreshBtn != null)
            {
                _refreshBtn.Size = new Size(Dpi.Scaled(78), rowH);
                _refreshBtn.Location = new Point(r1 - _refreshBtn.Width, row1Top);
                r1 -= _refreshBtn.Width + gap;
            }
            if (_ignoreBtn != null)
            {
                _ignoreBtn.Text = toolbar.Width < Dpi.Scaled(600) ? (_showIgnored ? "Restore" : "Ignore") : HealthIgnoreLabel();
                int ignW = toolbar.Width < Dpi.Scaled(600) ? Dpi.Scaled(72) : Dpi.Scaled(116);
                _ignoreBtn.Size = new Size(ignW, rowH);
                _ignoreBtn.Location = new Point(r1 - _ignoreBtn.Width, row1Top);
            }

            // Row 2 Right: Count Pill + Sort ComboBox
            int r2 = toolbar.ClientSize.Width;
            if (_countPill != null)
            {
                _countPill.Location = new Point(r2 - _countPill.Width, row2Top + (rowH - _countPill.Height) / 2);
                r2 -= _countPill.Width + gap;
            }
            if (_sort != null)
            {
                int sortW = Dpi.Scaled(130);
                _sort.Width = sortW;
                _sort.Location = new Point(r2 - sortW, row2Top + Math.Max(0, (rowH - _sort.Height) / 2));
                r2 -= sortW + gap;
            }

            // Row 2 Left: Search Box (fills from left edge to Sort dropdown)
            if (_search != null)
            {
                int searchW = Math.Max(Dpi.Scaled(120), r2);
                _search.Width = searchW;
                _search.Location = new Point(0, row2Top + Math.Max(0, (rowH - _search.Height) / 2));
            }
        }

        private string HealthIgnoreLabel()
        {
            int n = (_docs != null) ? _docs.SelectedIndices.Count : 0;
            if (_showIgnored)
                return n > 1 ? "Restore " + n : "Restore";
            return n > 1 ? "Ignore " + n : "Ignore selected";
        }

        private void UpdateHealthToolbarLabels()
        {
            if (_healthToolbar != null) LayoutHealthToolbar(_healthToolbar);
            if (_ignoreMenuItem != null)
            {
                int n = (_docs != null) ? _docs.SelectedIndices.Count : 0;
                _ignoreMenuItem.Text = (_showIgnored ? "Restore" : "Ignore") + (n > 1 ? " " + n : "");
            }
        }

        private void SelectAllDocs()
        {
            if (_docs == null) return;
            _docs.BeginUpdate();
            for (int i = 0; i < _docs.Items.Count; i++) _docs.SetSelected(i, true);
            _docs.EndUpdate();
            UpdateHealthToolbarLabels();
        }

        private void DrawSortItem(object s, DrawItemEventArgs e)
        {
            if (e.Index < 0 || e.Index >= _sort.Items.Count) return;
            var g = e.Graphics;
            var t = _theme;
            bool sel = (e.State & DrawItemState.Selected) != 0;
            using (var b = new SolidBrush(sel ? t.AccentSoft : t.Surface2))
                g.FillRectangle(b, e.Bounds);
            TextRenderer.DrawText(g, _sort.Items[e.Index].ToString(), _sort.Font,
                new Rectangle(e.Bounds.X + Dpi.Scaled(6), e.Bounds.Y, Math.Max(1, e.Bounds.Width - Dpi.Scaled(10)), e.Bounds.Height),
                t.Text, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
        }

        private FlatButton SegButton(string text, bool active)
        {
            var b = new FlatButton();
            b.Kind = 3;
            b.Text = text;
            b.Font = new Font("Segoe UI Semibold", 9.5f);
            b.Size = new Size(Dpi.Scaled(82), Dpi.Scaled(34));
            b.Radius = Dpi.Scaled(8);
            return b;
        }

        private FlatButton GhostButton(string text, int width)
        {
            var b = new FlatButton();
            b.Kind = 0;
            b.Text = text;
            b.Font = new Font("Segoe UI", 9.5f);
            b.Size = new Size(width, Dpi.Scaled(34));
            b.Radius = Dpi.Scaled(8);
            return b;
        }

        private void DrawDocItem(object s, DrawItemEventArgs e)
        {
            if (e.Index < 0 || e.Index >= _rows.Count) return;
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            var t = _theme;
            var row = _rows[e.Index];
            bool selected = (_docs != null && _docs.GetSelected(e.Index))
                || (e.State & DrawItemState.Selected) != 0;
            bool hover = e.Index == _hoverIdx;
            var bg = selected ? t.AccentSoft : (hover ? t.Hover : t.Surface);
            using (var b = new SolidBrush(bg))
                g.FillRectangle(b, e.Bounds);

            if (selected)
            using (var b = new SolidBrush(t.Accent))
                g.FillRectangle(b, e.Bounds.X, e.Bounds.Y + Dpi.Scaled(6), Dpi.Scaled(3), e.Bounds.Height - Dpi.Scaled(12));

            string ext = Path.GetExtension(row.Rel ?? "").TrimStart('.').ToUpperInvariant();
            if (ext.Length > 4) ext = ext.Substring(0, 4);
            if (ext.Length == 0) ext = "FILE";
            var badgeRect = new Rectangle(e.Bounds.X + Dpi.Scaled(14), e.Bounds.Y + (e.Bounds.Height - Dpi.Scaled(32)) / 2, Dpi.Scaled(42), Dpi.Scaled(32));
            Color badgeBg = ExtColor(ext, t);
            using (var path = Ui.Round(new RectangleF(badgeRect.X, badgeRect.Y, badgeRect.Width, badgeRect.Height), Dpi.Scaled(7)))
            using (var b = new SolidBrush(badgeBg))
                g.FillPath(b, path);
            var bfg = (badgeBg.R * 2 + badgeBg.G * 5 + badgeBg.B) > 400 ? Color.FromArgb(20, 28, 24) : Color.White;
            using (var extFont = new Font("Segoe UI", 8f, FontStyle.Bold))
            {
                TextRenderer.DrawText(g, ext, extFont, badgeRect, bfg,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            }

            int nameX = badgeRect.Right + Dpi.Scaled(12);
            int nameW = e.Bounds.Width - nameX - Dpi.Scaled(240);
            var nameRect = new Rectangle(nameX, e.Bounds.Y, Math.Max(20, nameW), e.Bounds.Height);
            using (var nameFont = new Font("Segoe UI Semibold", 10f))
            {
                TextRenderer.DrawText(g, row.Rel ?? "", nameFont, nameRect, row.Ignored ? t.Muted : t.Text,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
            }

            string meta = row.Ignored ? "ignored" : (row.Person ?? "");
            using (var pillFont = new Font("Segoe UI", 9f))
            {
                meta = Ui.Trunc(g, meta, pillFont, Dpi.Scaled(140));
                var metaSize = TextRenderer.MeasureText(g, meta, pillFont);
                int pillW = metaSize.Width + Dpi.Scaled(18);
                int pillH = Dpi.Scaled(24);
                var pillRect = new Rectangle(e.Bounds.Width - Dpi.Scaled(110) - pillW, e.Bounds.Y + (e.Bounds.Height - pillH) / 2, pillW, pillH);
                using (var path = Ui.Round(new RectangleF(pillRect.X, pillRect.Y, pillRect.Width, pillRect.Height), pillH / 2f))
                using (var b = new SolidBrush(row.Ignored ? t.Surface2 : t.Chip))
                    g.FillPath(b, path);
                TextRenderer.DrawText(g, meta, pillFont, pillRect, row.Ignored ? t.Muted : t.Text,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            }

            string size = row.Mb >= 0 ? row.Mb.ToString("0.0") + " MB" : "";
            using (var sizeFont = new Font("Segoe UI", 9.5f))
            {
                TextRenderer.DrawText(g, size, sizeFont,
                    new Rectangle(e.Bounds.Width - Dpi.Scaled(96), e.Bounds.Y, Dpi.Scaled(82), e.Bounds.Height), t.Muted,
                    TextFormatFlags.Right | TextFormatFlags.VerticalCenter);
            }
        }

        private Color ExtColor(string ext, Theme t)
        {
            if (ext == "PDF") return t.Dark ? Color.FromArgb(64, 38, 36) : Color.FromArgb(250, 228, 225);
            if (ext == "JPG" || ext == "JPEG" || ext == "PNG" || ext == "HEIC") return t.Dark ? Color.FromArgb(30, 52, 40) : Color.FromArgb(219, 238, 233);
            if (ext == "DOC" || ext == "DOCX") return t.Dark ? Color.FromArgb(34, 44, 62) : Color.FromArgb(226, 234, 248);
            return t.Chip;
        }

        private Panel BuildAppsPage()
        {
            var page = PageShell();
            var header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = Dpi.Scaled(40);
            header.BackColor = _theme.Bg;
            header.Controls.Add(SectionLabel("Apps — one-click launch"));
            _apps = new SlimFlowPanel();
            _apps.Dock = DockStyle.Fill;
            _apps.AutoScroll = true;
            _apps.BackColor = _theme.Bg;
            _apps.Padding = new Padding(0, Dpi.Scaled(8), Dpi.Scaled(2), 0);
            _apps.Resize += delegate { SizeAppsChildren(); };
            BuildAppsCards();
            page.Controls.Add(_apps);
            page.Controls.Add(header);
            return page;
        }

        private void BuildAppsCards()
        {
            _apps.Controls.Clear();
            try
            {
                var cfg = LoadRawConfig();
                var apps = GetDict(cfg, "apps");
                if (apps != null)
                {
                    foreach (string name in apps.Keys.OrderBy(k => k))
                    {
                        var app = GetDict(apps, name);
                        string target = app != null && app.ContainsKey("target") ? app["target"].ToString() : "";
                        string displayTarget = ResolveVars(target, cfg);
                        var card = new AppCard(Ui.FormatProjectName(name), displayTarget);
                        string captured = name;
                        card.Click += delegate { StartJob("Opening " + Ui.FormatProjectName(captured), new[] { "open", captured }, false, null); };
                        _apps.Controls.Add(card);
                    }
                }
            }
            catch (Exception ex)
            {
                SafeLog("[error] Could not load config.json: " + ex.Message);
            }
            SizeAppsChildren();
        }

        private void SizeAppsChildren()
        {
            if (_apps == null) return;
            if (!_apps.IsHandleCreated)
            {
                // called from BuildAppsCards before the page is mounted; retry once
                // the handle exists (Resize alone can fire too early)
                EventHandler h = null;
                h = delegate { _apps.HandleCreated -= h; SizeAppsChildren(); };
                _apps.HandleCreated += h;
                return;
            }
            int gap = Dpi.Scaled(10);
            int padH = _apps.Padding.Left + _apps.Padding.Right;
            int count = 0;
            foreach (Control c in _apps.Controls)
                if (c is AppCard) count++;
            if (count == 0) return;
            // scrollbar visibility, card widths and AutoScroll depend on each
            // other; iterate until the layout reaches a stable state
            for (int pass = 0; pass < 3; pass++)
            {
                // ClientSize already excludes any visible scrollbar; small slack
                // avoids width oscillation at the exact boundary
                int avail = _apps.ClientSize.Width - padH - Dpi.Scaled(3);
                if (avail < Dpi.Scaled(200)) return;
                int minCard = Dpi.Scaled(260);
                int cols = Math.Max(1, (avail + gap) / (minCard + gap));
                // reserve the trailing flow margin of every card so a row can
                // never overflow and wrap by a few pixels
                int cw = (avail - gap * cols) / cols;
                foreach (Control c in _apps.Controls)
                {
                    var card = c as AppCard;
                    if (card == null) continue;
                    card.Margin = new Padding(0, 0, gap, gap);
                    card.Width = cw;
                }
                int rows = (count + cols - 1) / cols;
                int totalH = _apps.Padding.Top + rows * (Dpi.Scaled(84) + gap);
                bool needScroll = totalH > _apps.ClientSize.Height;
                if (_apps.AutoScroll != needScroll) _apps.AutoScroll = needScroll;
            }
        }

        private Panel BuildLogPage()
        {
            var page = PageShell();
            var toolbar = new DbPanel();
            toolbar.Dock = DockStyle.Top;
            toolbar.Height = Dpi.Scaled(48);
            toolbar.BackColor = _theme.Bg;
            var lbl = SectionLabel("Activity");
            lbl.Dock = DockStyle.Left;
            toolbar.Controls.Add(lbl);

            _autoscrollBtn = GhostButton("Auto-scroll: on", Dpi.Scaled(134));
            _autoscrollBtn.Click += delegate
            {
                _autoscroll = !_autoscroll;
                _autoscrollBtn.Text = _autoscroll ? "Auto-scroll: on" : "Auto-scroll: off";
            };
            toolbar.Controls.Add(_autoscrollBtn);
            var clearBtn = GhostButton("Clear", Dpi.Scaled(78));
            clearBtn.Click += delegate { _log.Clear(); if (_logEmpty != null) _logEmpty.Visible = true; };
            toolbar.Controls.Add(clearBtn);
            var copyBtn = GhostButton("Copy all", Dpi.Scaled(96));
            copyBtn.Click += delegate
            {
                try { Clipboard.SetText(_log.Text); SafeLog("[gui] log copied to clipboard"); } catch { }
            };
            toolbar.Controls.Add(copyBtn);
            toolbar.Resize += delegate
            {
                int right = toolbar.Width - Dpi.Scaled(4);
                int top = Math.Max(0, (toolbar.Height - copyBtn.Height) / 2);
                int gap = Dpi.Scaled(8);
                copyBtn.Location = new Point(right - copyBtn.Width, top); right -= copyBtn.Width + gap;
                clearBtn.Location = new Point(right - clearBtn.Width, top); right -= clearBtn.Width + gap;
                _autoscrollBtn.Location = new Point(right - _autoscrollBtn.Width, top);
            };

            var card = new Card();
            card.Dock = DockStyle.Fill;
            card.Padding = new Padding(1);
            _log = new SlimRichTextBox();
            _log.BorderStyle = BorderStyle.None;
            _log.ReadOnly = true;
            _log.BackColor = _theme.ConsoleBg;
            _log.ForeColor = _theme.Text;
            _log.Font = new Font("Consolas", 10f);
            _log.Dock = DockStyle.Fill;
            // RichEdit ignores the managed BackColor until told directly; EM_SETBKCOLOR
            // is the only reliable way to keep the console background dark
            _log.HandleCreated += delegate
            {
                try
                {
                    Color c = _theme.ConsoleBg;
                    Native.SendMessage(_log.Handle, 0x0431 /*EM_SETBKCOLOR*/, 0, c.R | (c.G << 8) | (c.B << 16));
                    _log.BackColor = c;
                }
                catch { }
            };
            card.Controls.Add(_log);

            _logEmpty = new Label();
            _logEmpty.Font = new Font("Segoe UI", 10f);
            _logEmpty.ForeColor = _theme.Muted;
            _logEmpty.BackColor = _theme.ConsoleBg;
            _logEmpty.AutoSize = false;
            _logEmpty.Size = new Size(Dpi.Scaled(480), Dpi.Scaled(56));
            _logEmpty.TextAlign = ContentAlignment.MiddleCenter;
            _logEmpty.Text = "No activity yet \u2014 build, back up, or open a project and its output will stream here.";
            card.Controls.Add(_logEmpty);
            _logEmpty.BringToFront();
            card.Resize += delegate
            {
                _logEmpty.Location = new Point((card.Width - _logEmpty.Width) / 2, (card.Height - _logEmpty.Height) / 2);
            };

            page.Controls.Add(card);
            card.BringToFront();
            page.Controls.Add(toolbar);
            return page;
        }

        private Panel BuildSettingsPage()
        {
            var page = PageShell();
            var header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = Dpi.Scaled(40);
            header.BackColor = _theme.Bg;
            header.Controls.Add(SectionLabel("Settings \u2014 Configuration & Migration"));

            _settingsFlow = new SlimFlowPanel();
            _settingsFlow.Dock = DockStyle.Fill;
            _settingsFlow.FlowDirection = FlowDirection.TopDown;
            _settingsFlow.WrapContents = false;
            _settingsFlow.AutoScroll = true;
            _settingsFlow.BackColor = _theme.Bg;
            _settingsFlow.Padding = new Padding(0, Dpi.Scaled(8), Dpi.Scaled(2), 0);
            _settingsFlow.Resize += delegate { SizeSettingsChildren(); };

            page.Controls.Add(_settingsFlow);
            page.Controls.Add(header);
            return page;
        }

        private bool _sizingSettings;
        private void SizeSettingsChildren()
        {
            if (_settingsFlow == null || !_settingsFlow.IsHandleCreated || _sizingSettings) return;
            _sizingSettings = true;
            try
            {
                _settingsFlow.HorizontalScroll.Enabled = false;
                for (int pass = 0; pass < 2; pass++)
                {
                    int w = Math.Max(Dpi.Scaled(320),
                        _settingsFlow.ClientSize.Width - _settingsFlow.Padding.Left - _settingsFlow.Padding.Right - Dpi.Scaled(3));
                    foreach (Control c in _settingsFlow.Controls)
                    {
                        if (c is Card || c is Panel)
                        {
                            c.MaximumSize = new Size(w, 0);
                            c.MinimumSize = new Size(w, 0);
                            c.Width = w;
                            int innerW = w - Dpi.Scaled(32);
                            foreach (Control sub in c.Controls)
                            {
                                if (sub is DbPanel) sub.Width = innerW;
                                else if (sub is Label && !sub.AutoSize) sub.Width = innerW;
                            }
                        }
                    }
                }
                _settingsFlow.HorizontalScroll.Visible = false;
            }
            finally { _sizingSettings = false; }
        }

        private void ApplySettings()
        {
            if (_settingsFlow == null) return;
            _settingsFlow.SuspendLayout();
            ClearContainer(_settingsFlow);

            var cfg = LoadRawConfig();
            var theme = _theme;
            int pad = Dpi.Scaled(16);

            // 1. Device Variables Card
            var varCard = new Card();
            varCard.Width = Math.Max(Dpi.Scaled(320), _settingsFlow.ClientSize.Width);
            varCard.AutoSize = true;
            varCard.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            varCard.Padding = new Padding(pad);
            varCard.Margin = new Padding(0, 0, 0, Dpi.Scaled(12));

            var varTitle = new Label();
            varTitle.Text = "Global Device Variables (Roots)";
            varTitle.Font = new Font("Segoe UI Semibold", 13f);
            varTitle.ForeColor = theme.Text;
            varTitle.BackColor = theme.Surface;
            varTitle.AutoSize = true;
            varTitle.Location = new Point(pad, pad);
            varCard.Controls.Add(varTitle);

            var varSub = new Label();
            varSub.Text = "Used in project & app paths (${DEV_ROOT}, ${MEGA_ROOT}, etc.). Changing a root updates all dependent paths on this machine.";
            varSub.UseMnemonic = false;
            varSub.Font = new Font("Segoe UI", 9f);
            varSub.ForeColor = theme.Muted;
            varSub.BackColor = theme.Surface;
            varSub.AutoSize = false;
            varSub.Size = new Size(Math.Max(Dpi.Scaled(200), varCard.Width - pad * 2), Dpi.Scaled(36));
            varSub.Location = new Point(pad, pad + Dpi.Scaled(24));
            varCard.Controls.Add(varSub);

            int curY = varSub.Bottom + Dpi.Scaled(10);
            var varsDict = GetDict(cfg, "variables") ?? new Dictionary<string, object>();
            foreach (string vname in varsDict.Keys.OrderBy(k => k))
            {
                string vval = varsDict[vname] != null ? varsDict[vname].ToString() : "";
                var row = BuildVariableRow(vname, vval, cfg, varCard.Width - pad * 2);
                row.Location = new Point(pad, curY);
                varCard.Controls.Add(row);
                curY += row.Height + Dpi.Scaled(6);
            }

            var addVarBtn = new FlatButton();
            addVarBtn.Kind = 1;
            addVarBtn.Text = "+ Add Variable";
            addVarBtn.Font = new Font("Segoe UI Semibold", 9f);
            addVarBtn.Size = new Size(Dpi.Scaled(120), Dpi.Scaled(30));
            addVarBtn.Location = new Point(pad, curY + Dpi.Scaled(6));
            addVarBtn.Click += delegate
            {
                using (var dlg = new VariableEditDialog("", "", true))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var vd = GetDict(cfg, "variables");
                        if (vd == null) { vd = new Dictionary<string, object>(); cfg["variables"] = vd; }
                        vd[dlg.VarName] = dlg.VarValue;
                        SaveRawConfig(cfg);
                    }
                }
            };
            varCard.Controls.Add(addVarBtn);
            _settingsFlow.Controls.Add(varCard);

            // 2. Projects Card
            var projCard = new Card();
            projCard.Width = Math.Max(Dpi.Scaled(320), _settingsFlow.ClientSize.Width);
            projCard.AutoSize = true;
            projCard.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            projCard.Padding = new Padding(pad);
            projCard.Margin = new Padding(0, 0, 0, Dpi.Scaled(12));

            var projTitle = new Label();
            projTitle.Text = "Projects";
            projTitle.Font = new Font("Segoe UI Semibold", 13f);
            projTitle.ForeColor = theme.Text;
            projTitle.BackColor = theme.Surface;
            projTitle.AutoSize = true;
            projTitle.Location = new Point(pad, pad);
            projCard.Controls.Add(projTitle);

            var projSub = new Label();
            projSub.Text = "Configure repository paths, build tasks, and release deployment directories.";
            projSub.UseMnemonic = false;
            projSub.Font = new Font("Segoe UI", 9f);
            projSub.ForeColor = theme.Muted;
            projSub.BackColor = theme.Surface;
            projSub.AutoSize = false;
            projSub.Size = new Size(Math.Max(Dpi.Scaled(200), projCard.Width - pad * 2), Dpi.Scaled(20));
            projSub.Location = new Point(pad, pad + Dpi.Scaled(24));
            projCard.Controls.Add(projSub);

            curY = projSub.Bottom + Dpi.Scaled(10);
            var projsDict = GetDict(cfg, "projects") ?? new Dictionary<string, object>();
            foreach (string pname in projsDict.Keys.OrderBy(k => k))
            {
                var pdata = GetDict(projsDict, pname);
                var row = BuildProjectRow(pname, pdata, cfg, projCard.Width - pad * 2);
                row.Location = new Point(pad, curY);
                projCard.Controls.Add(row);
                curY += row.Height + Dpi.Scaled(6);
            }

            var addProjBtn = new FlatButton();
            addProjBtn.Kind = 1;
            addProjBtn.Text = "+ Add Project";
            addProjBtn.Font = new Font("Segoe UI Semibold", 9f);
            addProjBtn.Size = new Size(Dpi.Scaled(120), Dpi.Scaled(30));
            addProjBtn.Location = new Point(pad, curY + Dpi.Scaled(6));
            addProjBtn.Click += delegate
            {
                using (var dlg = new ProjectEditDialog("", null, true))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var pd = GetDict(cfg, "projects");
                        if (pd == null) { pd = new Dictionary<string, object>(); cfg["projects"] = pd; }
                        var newP = new Dictionary<string, object>();
                        newP["path"] = dlg.ProjPath;
                        var tasks = new Dictionary<string, object>();
                        if (!string.IsNullOrEmpty(dlg.BuildCmd)) tasks["build"] = dlg.BuildCmd;
                        if (!string.IsNullOrEmpty(dlg.ApkCmd)) tasks["build:apk"] = dlg.ApkCmd;
                        if (tasks.Count > 0) newP["tasks"] = tasks;
                        if (!string.IsNullOrEmpty(dlg.DeployDir)) newP["deploy_dir"] = dlg.DeployDir;
                        if (!string.IsNullOrEmpty(dlg.DeployExe)) newP["deploy_exe"] = dlg.DeployExe;
                        if (!string.IsNullOrEmpty(dlg.BuildOutput)) newP["build_output"] = dlg.BuildOutput;
                        pd[dlg.ProjName] = newP;
                        SaveRawConfig(cfg);
                    }
                }
            };
            projCard.Controls.Add(addProjBtn);
            _settingsFlow.Controls.Add(projCard);

            // 3. Apps Card
            var appCard = new Card();
            appCard.Width = Math.Max(Dpi.Scaled(320), _settingsFlow.ClientSize.Width);
            appCard.AutoSize = true;
            appCard.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            appCard.Padding = new Padding(pad);
            appCard.Margin = new Padding(0, 0, 0, Dpi.Scaled(12));

            var appTitle = new Label();
            appTitle.Text = "App Shortcuts";
            appTitle.Font = new Font("Segoe UI Semibold", 13f);
            appTitle.ForeColor = theme.Text;
            appTitle.BackColor = theme.Surface;
            appTitle.AutoSize = true;
            appTitle.Location = new Point(pad, pad);
            appCard.Controls.Add(appTitle);

            var appSub = new Label();
            appSub.Text = "Manage applications that can be launched directly from the Apps tab.";
            appSub.UseMnemonic = false;
            appSub.Font = new Font("Segoe UI", 9f);
            appSub.ForeColor = theme.Muted;
            appSub.BackColor = theme.Surface;
            appSub.AutoSize = false;
            appSub.Size = new Size(Math.Max(Dpi.Scaled(200), appCard.Width - pad * 2), Dpi.Scaled(20));
            appSub.Location = new Point(pad, pad + Dpi.Scaled(24));
            appCard.Controls.Add(appSub);

            curY = appSub.Bottom + Dpi.Scaled(10);
            var appsDict = GetDict(cfg, "apps") ?? new Dictionary<string, object>();
            foreach (string aname in appsDict.Keys.OrderBy(k => k))
            {
                var adata = GetDict(appsDict, aname);
                var row = BuildAppRow(aname, adata, cfg, appCard.Width - pad * 2);
                row.Location = new Point(pad, curY);
                appCard.Controls.Add(row);
                curY += row.Height + Dpi.Scaled(6);
            }

            var addAppBtn = new FlatButton();
            addAppBtn.Kind = 1;
            addAppBtn.Text = "+ Add App";
            addAppBtn.Font = new Font("Segoe UI Semibold", 9f);
            addAppBtn.Size = new Size(Dpi.Scaled(120), Dpi.Scaled(30));
            addAppBtn.Location = new Point(pad, curY + Dpi.Scaled(6));
            addAppBtn.Click += delegate
            {
                using (var dlg = new AppEditDialog("", null, true))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var ad = GetDict(cfg, "apps");
                        if (ad == null) { ad = new Dictionary<string, object>(); cfg["apps"] = ad; }
                        var newA = new Dictionary<string, object>();
                        newA["target"] = dlg.TargetPath;
                        if (!string.IsNullOrEmpty(dlg.Args))
                        {
                            newA["args"] = dlg.Args.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
                        }
                        ad[dlg.AppName] = newA;
                        SaveRawConfig(cfg);
                    }
                }
            };
            appCard.Controls.Add(addAppBtn);
            _settingsFlow.Controls.Add(appCard);

            _settingsFlow.ResumeLayout();
            SizeSettingsChildren();
        }

        private DbPanel BuildVariableRow(string name, string val, Dictionary<string, object> cfg, int width)
        {
            var row = new DbPanel();
            row.Width = width;
            row.Height = Dpi.Scaled(38);
            row.BackColor = _theme.Surface2;

            var nameLbl = new Label();
            nameLbl.Text = "${" + name + "}";
            nameLbl.Font = new Font("Segoe UI Semibold", 9.5f);
            nameLbl.ForeColor = _theme.Accent;
            nameLbl.BackColor = _theme.Surface2;
            nameLbl.Location = new Point(Dpi.Scaled(10), Dpi.Scaled(9));
            nameLbl.AutoSize = true;
            row.Controls.Add(nameLbl);

            var valLbl = new Label();
            valLbl.Text = val;
            valLbl.Font = new Font("Segoe UI", 9f);
            valLbl.ForeColor = _theme.Text;
            valLbl.BackColor = _theme.Surface2;
            valLbl.AutoEllipsis = true;
            valLbl.Location = new Point(Dpi.Scaled(180), Dpi.Scaled(10));
            valLbl.Size = new Size(Math.Max(50, width - Dpi.Scaled(340)), Dpi.Scaled(20));
            row.Controls.Add(valLbl);

            int btnY = Dpi.Scaled(5);
            var editBtn = new FlatButton();
            editBtn.Kind = 3;
            editBtn.Text = "Edit";
            editBtn.Size = new Size(Dpi.Scaled(60), Dpi.Scaled(28));
            editBtn.Location = new Point(width - Dpi.Scaled(140), btnY);
            string capturedName = name;
            string capturedVal = val;
            editBtn.Click += delegate
            {
                using (var dlg = new VariableEditDialog(capturedName, capturedVal, false))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var vd = GetDict(cfg, "variables");
                        if (vd != null)
                        {
                            vd[capturedName] = dlg.VarValue;
                            SaveRawConfig(cfg);
                        }
                    }
                }
            };
            row.Controls.Add(editBtn);

            var delBtn = new FlatButton();
            delBtn.Kind = 2;
            delBtn.Text = "Delete";
            delBtn.Size = new Size(Dpi.Scaled(64), Dpi.Scaled(28));
            delBtn.Location = new Point(width - Dpi.Scaled(72), btnY);
            delBtn.Click += delegate
            {
                if (MessageBox.Show(this, "Remove variable " + capturedName + "?", "Confirm", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                {
                    var vd = GetDict(cfg, "variables");
                    if (vd != null)
                    {
                        vd.Remove(capturedName);
                        SaveRawConfig(cfg);
                    }
                }
            };
            row.Controls.Add(delBtn);

            row.Resize += delegate
            {
                valLbl.Size = new Size(Math.Max(50, row.Width - Dpi.Scaled(340)), Dpi.Scaled(20));
                editBtn.Location = new Point(row.Width - Dpi.Scaled(140), btnY);
                delBtn.Location = new Point(row.Width - Dpi.Scaled(72), btnY);
            };

            return row;
        }

        private DbPanel BuildProjectRow(string name, Dictionary<string, object> data, Dictionary<string, object> cfg, int width)
        {
            var row = new DbPanel();
            row.Width = width;
            row.Height = Dpi.Scaled(54);
            row.BackColor = _theme.Surface2;

            var nameLbl = new Label();
            nameLbl.Text = Ui.FormatProjectName(name) + " (" + name + ")";
            nameLbl.Font = new Font("Segoe UI Semibold", 10f);
            nameLbl.ForeColor = _theme.Text;
            nameLbl.BackColor = _theme.Surface2;
            nameLbl.Location = new Point(Dpi.Scaled(10), Dpi.Scaled(6));
            nameLbl.AutoSize = true;
            row.Controls.Add(nameLbl);

            string path = data != null && data.ContainsKey("path") ? data["path"].ToString() : "";
            string cmd = "";
            if (data != null && data.ContainsKey("tasks"))
            {
                var tasks = data["tasks"] as Dictionary<string, object>;
                if (tasks != null && tasks.ContainsKey("build")) cmd = tasks["build"].ToString();
            }
            else if (data != null && data.ContainsKey("build_script")) cmd = data["build_script"].ToString();

            var detailLbl = new Label();
            detailLbl.Text = path + (!string.IsNullOrEmpty(cmd) ? "  \u00b7  " + cmd : "");
            detailLbl.Font = new Font("Segoe UI", 9f);
            detailLbl.ForeColor = _theme.Muted;
            detailLbl.BackColor = _theme.Surface2;
            detailLbl.AutoEllipsis = true;
            detailLbl.Location = new Point(Dpi.Scaled(10), Dpi.Scaled(28));
            detailLbl.Size = new Size(Math.Max(50, width - Dpi.Scaled(160)), Dpi.Scaled(20));
            row.Controls.Add(detailLbl);

            int btnY = Dpi.Scaled(13);
            var editBtn = new FlatButton();
            editBtn.Kind = 3;
            editBtn.Text = "Edit";
            editBtn.Size = new Size(Dpi.Scaled(60), Dpi.Scaled(28));
            editBtn.Location = new Point(width - Dpi.Scaled(140), btnY);
            string capturedName = name;
            var capturedData = data;
            editBtn.Click += delegate
            {
                using (var dlg = new ProjectEditDialog(capturedName, capturedData, false))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var pd = GetDict(cfg, "projects");
                        if (pd != null)
                        {
                            var pDict = new Dictionary<string, object>();
                            pDict["path"] = dlg.ProjPath;
                            var tasks = new Dictionary<string, object>();
                            if (!string.IsNullOrEmpty(dlg.BuildCmd)) tasks["build"] = dlg.BuildCmd;
                            if (!string.IsNullOrEmpty(dlg.ApkCmd)) tasks["build:apk"] = dlg.ApkCmd;
                            if (tasks.Count > 0) pDict["tasks"] = tasks;
                            if (!string.IsNullOrEmpty(dlg.DeployDir)) pDict["deploy_dir"] = dlg.DeployDir;
                            if (!string.IsNullOrEmpty(dlg.DeployExe)) pDict["deploy_exe"] = dlg.DeployExe;
                            if (!string.IsNullOrEmpty(dlg.BuildOutput)) pDict["build_output"] = dlg.BuildOutput;
                            pd[capturedName] = pDict;
                            SaveRawConfig(cfg);
                        }
                    }
                }
            };
            row.Controls.Add(editBtn);

            var delBtn = new FlatButton();
            delBtn.Kind = 2;
            delBtn.Text = "Delete";
            delBtn.Size = new Size(Dpi.Scaled(64), Dpi.Scaled(28));
            delBtn.Location = new Point(width - Dpi.Scaled(72), btnY);
            delBtn.Click += delegate
            {
                if (MessageBox.Show(this, "Remove project " + Ui.FormatProjectName(capturedName) + " from Hub?", "Confirm", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                {
                    var pd = GetDict(cfg, "projects");
                    if (pd != null)
                    {
                        pd.Remove(capturedName);
                        SaveRawConfig(cfg);
                    }
                }
            };
            row.Controls.Add(delBtn);

            row.Resize += delegate
            {
                detailLbl.Size = new Size(Math.Max(50, row.Width - Dpi.Scaled(160)), Dpi.Scaled(20));
                editBtn.Location = new Point(row.Width - Dpi.Scaled(140), btnY);
                delBtn.Location = new Point(row.Width - Dpi.Scaled(72), btnY);
            };

            return row;
        }

        private DbPanel BuildAppRow(string name, Dictionary<string, object> data, Dictionary<string, object> cfg, int width)
        {
            var row = new DbPanel();
            row.Width = width;
            row.Height = Dpi.Scaled(44);
            row.BackColor = _theme.Surface2;

            var nameLbl = new Label();
            nameLbl.Text = Ui.FormatProjectName(name);
            nameLbl.Font = new Font("Segoe UI Semibold", 9.5f);
            nameLbl.ForeColor = _theme.Text;
            nameLbl.BackColor = _theme.Surface2;
            nameLbl.Location = new Point(Dpi.Scaled(10), Dpi.Scaled(12));
            nameLbl.AutoSize = true;
            row.Controls.Add(nameLbl);

            string target = data != null && data.ContainsKey("target") ? data["target"].ToString() : "";
            var targetLbl = new Label();
            targetLbl.Text = target;
            targetLbl.Font = new Font("Segoe UI", 9f);
            targetLbl.ForeColor = _theme.Muted;
            targetLbl.BackColor = _theme.Surface2;
            targetLbl.AutoEllipsis = true;
            targetLbl.Location = new Point(Dpi.Scaled(150), Dpi.Scaled(13));
            targetLbl.Size = new Size(Math.Max(50, width - Dpi.Scaled(310)), Dpi.Scaled(20));
            row.Controls.Add(targetLbl);

            int btnY = Dpi.Scaled(8);
            var editBtn = new FlatButton();
            editBtn.Kind = 3;
            editBtn.Text = "Edit";
            editBtn.Size = new Size(Dpi.Scaled(60), Dpi.Scaled(28));
            editBtn.Location = new Point(width - Dpi.Scaled(140), btnY);
            string capturedName = name;
            var capturedData = data;
            editBtn.Click += delegate
            {
                using (var dlg = new AppEditDialog(capturedName, capturedData, false))
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK)
                    {
                        var ad = GetDict(cfg, "apps");
                        if (ad != null)
                        {
                            var aDict = new Dictionary<string, object>();
                            aDict["target"] = dlg.TargetPath;
                            if (!string.IsNullOrEmpty(dlg.Args))
                            {
                                aDict["args"] = dlg.Args.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
                            }
                            ad[capturedName] = aDict;
                            SaveRawConfig(cfg);
                        }
                    }
                }
            };
            row.Controls.Add(editBtn);

            var delBtn = new FlatButton();
            delBtn.Kind = 2;
            delBtn.Text = "Delete";
            delBtn.Size = new Size(Dpi.Scaled(64), Dpi.Scaled(28));
            delBtn.Location = new Point(width - Dpi.Scaled(72), btnY);
            delBtn.Click += delegate
            {
                if (MessageBox.Show(this, "Remove app " + Ui.FormatProjectName(capturedName) + "?", "Confirm", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                {
                    var ad = GetDict(cfg, "apps");
                    if (ad != null)
                    {
                        ad.Remove(capturedName);
                        SaveRawConfig(cfg);
                    }
                }
            };
            row.Controls.Add(delBtn);

            row.Resize += delegate
            {
                targetLbl.Size = new Size(Math.Max(50, row.Width - Dpi.Scaled(310)), Dpi.Scaled(20));
                editBtn.Location = new Point(row.Width - Dpi.Scaled(140), btnY);
                delBtn.Location = new Point(row.Width - Dpi.Scaled(72), btnY);
            };

            return row;
        }

        // ---------------- navigation ----------------

        private void SelectPage(int idx)
        {
            _page = idx;
            for (int i = 0; i < _pages.Count; i++)
                _pages[i].Visible = i == idx;
            for (int i = 0; i < _navItems.Count; i++)
            {
                _navItems[i].Active = i == idx;
                _navItems[i].Invalidate();
            }
            if (idx == 1) _search.Focus();
        }

        private void UpdateNavBadge()
        {
            int n = _pending != null ? _pending.Count : 0;
            if (_navItems.Count > 1)
                _navItems[1].SetBadge(n > 0 ? n.ToString() : null);
        }

        // ---------------- data ----------------

        private void RefreshData()
        {
            if (_refreshing || _busy) return;
            _refreshing = true;
            ThreadPool.QueueUserWorkItem(delegate
            {
                string st = RunCapture(new[] { "status", "--json" });
                BeginInvokeIfReady(delegate
                {
                    _refreshing = false;
                    if (string.IsNullOrEmpty(st))
                    {
                        _lastRefresh = DateTime.Now;
                        UpdateStamp();
                        return;
                    }
                    if (st == _lastJson)
                    {
                        _lastRefresh = DateTime.Now;
                        UpdateStamp();
                        return;
                    }
                    try
                    {
                        var d = _json.Deserialize<Dictionary<string, object>>(st);
                        _status = d;
                        _pending = GetList(d, "health_pending");
                        _ignoredList = GetStringList(d, "health_ignored");
                        _lastJson = st;
                        _lastRefresh = DateTime.Now;
                        ApplyAll();
                    }
                    catch (Exception ex)
                    {
                        SafeLog("[error] status parse failed: " + ex.Message);
                    }
                    UpdateStamp();
                    SyncPollTimer();
                });
            });
        }

        private void ApplyAll()
        {
            try
            {
                var cfg0 = LoadRawConfig();
                object wd;
                if (cfg0.TryGetValue("health_watch_dir", out wd) && wd != null)
                    _watchDir = ResolveVars(wd.ToString(), cfg0);
            }
            catch { }
            ApplyDashboard();
            ApplyHealth();
            ApplySettings();
            UpdateNavBadge();
            UpdateStatusBar();
        }

        private void ApplyDashboard()
        {
            _dash.SuspendLayout();
            ClearContainer(_dash);
            _deviceCards.Clear();
            _dash.Controls.Add(BuildTilesRow());

            var devices = LoadConduitDevicesDirect();
            MergeConduitSyncInfo(devices);
            if (devices != null && devices.Count > 0)
            {
                var devSec = SectionLabel("Devices");
                devSec.Margin = new Padding(0, Dpi.Scaled(14), 0, Dpi.Scaled(6));
                _dash.Controls.Add(devSec);
                foreach (var dev in devices)
                {
                    var card = new DeviceCard();
                    card.Width = Math.Max(Dpi.Scaled(320), _dash.ClientSize.Width);
                    card.UpdateState(dev);
                    _deviceCards.Add(card);
                    _dash.Controls.Add(card);
                }
            }

            var sec = SectionLabel("Projects");
            sec.Margin = new Padding(0, Dpi.Scaled(14), 0, Dpi.Scaled(6));
            _dash.Controls.Add(sec);

            var projects = GetDict(_status, "projects");
            if (projects != null)
            {
                foreach (string name in projects.Keys.OrderBy(k => k))
                {
                    var p = GetDict(projects, name);
                    if (p == null) continue;
                    _dash.Controls.Add(BuildProjectCard(name, p));
                }
            }
            _dash.ResumeLayout();
            SizeDashChildren();
        }

        private void SizeTilesRow(FlowLayoutPanel row, int w)
        {
            if (row == null) return;
            int gap = Dpi.Scaled(6);
            int tileH = Dpi.Scaled(116);
            int minTile = Dpi.Scaled(200);
            int cols = 4;
            if (w < 4 * (minTile + gap)) cols = 2;
            if (w < 2 * (minTile + gap)) cols = 1;
            // reserve the trailing flow margin of every tile so rows never overflow
            int tw = Math.Max(Dpi.Scaled(120), (w - gap * cols) / cols);
            foreach (Control c in row.Controls)
            {
                c.Margin = new Padding(0, 0, gap, gap);
                c.Width = tw;
                c.Height = tileH;
            }
            int rows = (row.Controls.Count + cols - 1) / cols;
            row.Height = rows * (tileH + gap);
        }

        private FlowLayoutPanel BuildTilesRow()
        {
            var row = new FlowLayoutPanel();
            row.FlowDirection = FlowDirection.LeftToRight;
            row.WrapContents = true;
            row.Height = Dpi.Scaled(116);
            row.Width = Math.Max(Dpi.Scaled(320), _dash.ClientSize.Width);
            row.BackColor = _theme.Bg;
            row.Margin = new Padding(0, 0, 0, Dpi.Scaled(8));
            row.Padding = new Padding(0);
            _tilesRow = row;

            int gap = Dpi.Scaled(6);

            int n = _pending != null ? _pending.Count : 0;
            var persons = new SortedSet<string>();
            foreach (var item in _pending) persons.Add(GetStr(item, "person"));

            var t1 = new StatTile(n.ToString(), "docs pending",
                n > 0 ? "Review \u2192" : "All clear");
            t1.ValueColor = n > 0 ? _theme.Danger : _theme.Ok;
            t1.SetIcon("\u25C9");
            t1.ActionClick += delegate { SelectPage(1); };
            t1.Margin = new Padding(0, 0, gap, gap);
            row.Controls.Add(t1);

            bool watch = GetBool(_status, "watcher_running");
            var t2 = new StatTile(watch ? "Running" : "Stopped", "watcher \u00b7 8s",
                watch ? "Stop" : "Start");
            t2.ValueColor = watch ? _theme.Ok : _theme.Danger;
            t2.SetIcon(watch ? "\u25CF" : "\u25CB");
            t2.ActionClick += delegate
            {
                StartJob(watch ? "Stopping watcher" : "Starting watcher",
                    watch ? new[] { "watch", "stop" } : new[] { "watch", "start" }, true, t2.ActionButton);
            };
            t2.Margin = new Padding(0, 0, gap, gap);
            row.Controls.Add(t2);

            var t3 = new StatTile(GetStr(_status, "cloud_sync"), "cloud sync age", "Sync", "Preview");
            t3.ValueColor = _theme.Text;
            t3.SetIcon("\u2601");
            if (t3.ActionButton != null) t3.ActionButton.Kind = 1;
            t3.ActionClick += delegate
            {
                ConfirmThenStart("Apply Cloud Sync?",
                    "This will synchronize MEGA Documents to OneDrive and Google Drive mirrors and archive feeder items.",
                    "Applying cloud sync", new[] { "sync", "--apply" }, t3.ActionButton);
            };
            t3.Action2Click += delegate
            {
                SelectPage(3);
                StartJob("Cloud sync preview", new[] { "sync" }, true, t3.Action2Button);
            };
            t3.Margin = new Padding(0, 0, gap, gap);
            row.Controls.Add(t3);

            var projects = GetDict(_status, "projects");
            int pc = projects != null ? projects.Count : 0;
            int dirty = 0;
            if (projects != null)
                foreach (string k in projects.Keys)
                {
                    var p = GetDict(projects, k);
                    if (p != null) dirty += GetInt(p, "dirty");
                }
            var t4 = new StatTile(pc.ToString(),
                dirty > 0 ? "projects tracked \u00b7 " + dirty + " changed" : "projects tracked",
                dirty > 0 ? "Review \u2192" : null);
            t4.ValueColor = dirty > 0 ? _theme.Warn : _theme.Text;
            t4.SetIcon("\u25A3");
            if (dirty > 0 && t4.ActionButton != null) t4.ActionButton.Kind = 1;
            t4.ActionClick += delegate
            {
                foreach (Control c in _dash.Controls)
                {
                    var lbl = c as Label;
                    if (lbl != null && lbl.Text == "Projects")
                    {
                        // Location shifts with the current scroll; convert to the
                        // panel's logical (unscrolled) coordinate first.
                        int logicalY = lbl.Location.Y - _dash.AutoScrollPosition.Y;
                        _dash.AutoScrollPosition = new Point(0,
                            Math.Max(0, logicalY - _dash.Padding.Top - Dpi.Scaled(6)));
                        break;
                    }
                }
            };
            t4.Margin = new Padding(0, 0, gap, gap);
            row.Controls.Add(t4);
            return row;
        }

        private Card BuildProjectCard(string name, Dictionary<string, object> p)
        {
            var card = new Card();
            card.Width = Math.Max(Dpi.Scaled(320), _dash.ClientSize.Width);
            card.Height = Dpi.Scaled(116);
            card.Margin = new Padding(0, 0, 0, Dpi.Scaled(12));

            string displayName = Ui.FormatProjectName(name);

            var title = new Label();
            title.Text = displayName;
            title.Font = new Font("Segoe UI Semibold", 13f);
            title.ForeColor = _theme.Text;
            title.BackColor = _theme.Surface;
            title.AutoSize = true;
            title.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(12));
            card.Controls.Add(title);

            var branch = new Pill();
            branch.Font = new Font("Segoe UI", 9f);
            bool repo = GetBool(p, "is_repo");
            int dirty = GetInt(p, "dirty");
            if (repo)
                branch.Set(GetStr(p, "branch") + (dirty > 0 ? "  \u00b7  " + dirty + " changed" : "  \u00b7  clean"),
                    dirty > 0 ? _theme.WarnSoft : _theme.Chip, dirty > 0 ? _theme.Warn : _theme.Muted);
            else
                branch.Set("not a repo", _theme.Chip, _theme.Muted);
            branch.Location = new Point(title.Location.X + title.PreferredWidth + Dpi.Scaled(12),
                title.Location.Y + Math.Max(0, (title.PreferredHeight - branch.Height) / 2));
            card.Controls.Add(branch);

            var meta = new Label();
            meta.Font = new Font("Segoe UI", 9.5f);
            meta.ForeColor = _theme.Muted;
            meta.BackColor = _theme.Surface;
            meta.AutoSize = false;
            meta.AutoEllipsis = true;
            meta.TextAlign = ContentAlignment.MiddleLeft;
            meta.Text = "build " + GetStr(p, "last_build") + "  \u00b7  backup " + GetStr(p, "last_backup")
                + (repo ? "  \u00b7  commit " + GetStr(p, "commit_date") : "");
            meta.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(46));
            meta.Size = new Size(card.Width - Dpi.Scaled(40), Dpi.Scaled(20));
            card.Controls.Add(meta);

            string path = GetStr(p, "path");

            var buildBtn = new FlatButton();
            buildBtn.Kind = 1;
            buildBtn.Text = "Build";
            buildBtn.Font = new Font("Segoe UI Semibold", 9.5f);
            buildBtn.Size = new Size(Dpi.Scaled(96), Dpi.Scaled(34));
            buildBtn.Radius = Dpi.Scaled(8);
            string captured = name;
            buildBtn.Click += delegate
            {
                StartJob("Building " + Ui.FormatProjectName(captured),
                    _apkCheck != null && _apkCheck.Checked ? new[] { "build", captured, "--apk" } : new[] { "build", captured },
                    true, buildBtn);
            };
            card.Controls.Add(buildBtn);

            var backupBtn = GhostButton("Backup", Dpi.Scaled(90));
            backupBtn.Click += delegate { StartJob("Backing up " + Ui.FormatProjectName(captured), new[] { "backup", captured }, true, backupBtn); };
            card.Controls.Add(backupBtn);

            var folderBtn = GhostButton("Open folder", Dpi.Scaled(112));
            if (Directory.Exists(path))
                folderBtn.Click += delegate { try { Process.Start("explorer.exe", path); } catch { } };
            else
                folderBtn.Enabled = false;
            card.Controls.Add(folderBtn);

            FlatButton rollbackBtn = null;
            if (GetBool(p, "has_deploy"))
            {
                rollbackBtn = GhostButton("Rollback", Dpi.Scaled(96));
                rollbackBtn.Click += delegate
                {
                    ConfirmThenStart("Rollback " + Ui.FormatProjectName(captured) + "?",
                        "Restores the previous deployed release over the current one.",
                        "Rolling back " + Ui.FormatProjectName(captured), new[] { "rollback", captured });
                };
                card.Controls.Add(rollbackBtn);
            }

            Action layout = delegate
            {
                int btnY = card.Height - Dpi.Scaled(42);
                int bx = card.Width - Dpi.Scaled(20);
                if (rollbackBtn != null)
                {
                    rollbackBtn.Location = new Point(bx - rollbackBtn.Width, btnY);
                    bx -= rollbackBtn.Width + Dpi.Scaled(8);
                }
                folderBtn.Location = new Point(bx - folderBtn.Width, btnY); bx -= folderBtn.Width + Dpi.Scaled(8);
                backupBtn.Location = new Point(bx - backupBtn.Width, btnY); bx -= backupBtn.Width + Dpi.Scaled(8);
                buildBtn.Location = new Point(bx - buildBtn.Width, btnY);
                meta.Width = Math.Max(Dpi.Scaled(60), Math.Min(card.Width - Dpi.Scaled(40), bx - Dpi.Scaled(16) - meta.Left));
            };
            card.Resize += delegate { layout(); };
            layout();
            // labels must never paint over the buttons if geometry ever overlaps again
            meta.SendToBack();
            return card;
        }

        private void UpdateDeviceCardsOnly()
        {
            if (_dash == null || _dash.IsDisposed || !IsHandleCreated) return;
            var devices = LoadConduitDevicesDirect();
            if (devices == null) devices = new List<Dictionary<string, object>>();
            MergeConduitSyncInfo(devices);

            if (devices.Count != _deviceCards.Count)
            {
                ApplyDashboard();
                return;
            }

            for (int i = 0; i < devices.Count; i++)
            {
                if (i < _deviceCards.Count && _deviceCards[i] != null && !_deviceCards[i].IsDisposed)
                {
                    _deviceCards[i].UpdateState(devices[i]);
                }
            }
        }

        // last_sync / recent_files come from Conduit's transfer_history.db, which
        // only the Python side can read (hub status --json); splice them into the
        // live device list loaded straight from Conduit's config.json.
        private void MergeConduitSyncInfo(List<Dictionary<string, object>> devices)
        {
            var listed = GetList(_status, "conduit_devices");
            if (listed == null || listed.Count == 0 || devices == null) return;
            foreach (var dev in devices)
            {
                string id = GetStr(dev, "device_id");
                foreach (var src in listed)
                {
                    if (GetStr(src, "device_id") != id) continue;
                    dev["last_sync"] = GetStr(src, "last_sync");
                    dev["recent_files"] = GetList(src, "recent_files");
                    break;
                }
            }
        }

        private List<Dictionary<string, object>> LoadConduitDevicesDirect()
        {
            var list = new List<Dictionary<string, object>>();
            try
            {
                string p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Conduit", "config.json");
                if (!File.Exists(p)) return list;

                string jsonStr;
                using (var fs = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (var sr = new StreamReader(fs, Encoding.UTF8))
                {
                    jsonStr = sr.ReadToEnd();
                }

                var cfg = _json.Deserialize<Dictionary<string, object>>(jsonStr);
                if (cfg == null) return list;

                var peers = GetList(cfg, "pairedPeers");
                var snapshots = GetDict(cfg, "deviceStatusSnapshots");
                var folderPairs = GetList(cfg, "folderPairs");

                foreach (var peer in peers)
                {
                    string devId = GetStr(peer, "deviceId");
                    var snap = snapshots != null ? GetDict(snapshots, devId) : null;
                    int pairsCount = 0;
                    if (folderPairs != null)
                    {
                        foreach (var fp in folderPairs)
                            if (GetStr(fp, "peerDeviceId") == devId) pairsCount++;
                    }

                    string connAt = snap != null ? GetStr(snap, "connectedAt") : "";
                    string discAt = snap != null ? GetStr(snap, "lastDisconnectedAt") : "";
                    string recAt = snap != null ? (GetStr(snap, "statusReceivedAt") != "" ? GetStr(snap, "statusReceivedAt") : GetStr(snap, "lastSeenAt")) : "";

                    DateTime lastSeenDt = DateTime.MinValue;
                    string lastSeenStr = "never";
                    if (!string.IsNullOrEmpty(recAt))
                    {
                        DateTime dt;
                        if (DateTime.TryParse(recAt, out dt))
                        {
                            lastSeenDt = dt;
                            var span = DateTime.Now - dt;
                            if (span.TotalSeconds < 60) lastSeenStr = "just now";
                            else if (span.TotalMinutes < 60) lastSeenStr = (int)span.TotalMinutes + "m ago";
                            else if (span.TotalHours < 24) lastSeenStr = (int)span.TotalHours + "h ago";
                            else lastSeenStr = (int)span.TotalDays + "d ago";
                        }
                        else lastSeenStr = "recent";
                    }

                    bool isConnected = false;
                    if (!string.IsNullOrEmpty(connAt))
                    {
                        if (string.IsNullOrEmpty(discAt) || string.CompareOrdinal(connAt, discAt) > 0)
                        {
                            // Conduit writes snapshots only on change, so stale lastSeen
                            // does not mean offline; trust connect/disconnect events
                            // (24h guard for unclean shutdowns).
                            if (lastSeenDt != DateTime.MinValue)
                            {
                                isConnected = (DateTime.Now - lastSeenDt).TotalSeconds < 86400;
                            }
                            else isConnected = true;
                        }
                    }

                    int batPct = snap != null ? GetInt(snap, "batteryPct") : 0;
                    string powerState = snap != null ? GetStr(snap, "powerState") : "unknown";

                    double availBytes = snap != null ? GetDouble(snap, "storageAvailableBytes") : 0;
                    double totalBytes = snap != null ? GetDouble(snap, "storageTotalBytes") : 0;
                    double freeGb = availBytes > 0 ? Math.Round(availBytes / (1024.0 * 1024.0 * 1024.0), 1) : 0;
                    double totalGb = totalBytes > 0 ? Math.Round(totalBytes / (1024.0 * 1024.0 * 1024.0), 1) : 0;

                    var health = snap != null ? GetDict(snap, "conduitHealth") : null;
                    bool powerSaver = health != null && GetBool(health, "powerSaverMode");
                    bool optWarn = health != null && GetBool(health, "batteryOptimizationWarning");
                    bool srvRunning = health == null || GetBool(health, "isServiceRunning");

                    var dev = new Dictionary<string, object>();
                    dev["device_id"] = devId;
                    dev["name"] = GetStr(peer, "name");
                    dev["platform"] = GetStr(peer, "platform");
                    dev["connected"] = isConnected;
                    dev["battery_pct"] = batPct;
                    dev["power_state"] = powerState;
                    dev["storage_free_gb"] = freeGb;
                    dev["storage_total_gb"] = totalGb;
                    dev["folder_pairs_count"] = pairsCount;
                    dev["power_saver"] = powerSaver;
                    dev["battery_opt_warning"] = optWarn;
                    dev["service_running"] = srvRunning;
                    dev["last_seen"] = lastSeenStr;
                    list.Add(dev);
                }
            }
            catch { }
            return list;
        }

        internal class DeviceCard : Card
        {
            private const int MaxFileRows = 2;
            private readonly Label _title;
            private readonly Pill _statusPill;
            private readonly Label _meta1;
            private readonly Label _meta2;
            private readonly List<Label> _fileNames = new List<Label>();
            private readonly List<Label> _fileMetas = new List<Label>();
            private int _fileRows = 0;
            private double _storageRatio = 0.0;
            private double _totalGb = 0.0;
            public string DeviceId = "";

            public DeviceCard()
            {
                Radius = Dpi.Scaled(14);
                Height = Dpi.Scaled(116);
                Margin = new Padding(0, 0, 0, Dpi.Scaled(12));

                var t = MainForm.T;
                _title = new Label();
                _title.Font = new Font("Segoe UI Semibold", 13f);
                _title.ForeColor = t.Text;
                _title.BackColor = t.Surface;
                _title.AutoSize = true;
                _title.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(12));
                Controls.Add(_title);

                _statusPill = new Pill();
                _statusPill.Font = new Font("Segoe UI", 9f);
                Controls.Add(_statusPill);

                _meta1 = new Label();
                _meta1.Font = new Font("Segoe UI", 9.5f);
                _meta1.ForeColor = t.Muted;
                _meta1.BackColor = t.Surface;
                _meta1.AutoSize = false;
                _meta1.AutoEllipsis = true;
                _meta1.TextAlign = ContentAlignment.MiddleLeft;
                _meta1.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(46));
                Controls.Add(_meta1);

                _meta2 = new Label();
                _meta2.Font = new Font("Segoe UI", 9.5f);
                _meta2.ForeColor = t.Muted;
                _meta2.BackColor = t.Surface;
                _meta2.AutoSize = false;
                _meta2.AutoEllipsis = true;
                _meta2.TextAlign = ContentAlignment.MiddleLeft;
                _meta2.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(70));
                Controls.Add(_meta2);

                for (int i = 0; i < MaxFileRows; i++)
                {
                    var fn = new Label();
                    fn.Font = new Font("Segoe UI", 8.5f);
                    fn.ForeColor = t.Muted;
                    fn.BackColor = t.Surface;
                    fn.AutoSize = false;
                    fn.AutoEllipsis = true;
                    fn.TextAlign = ContentAlignment.MiddleLeft;
                    fn.Visible = false;
                    Controls.Add(fn);
                    _fileNames.Add(fn);

                    var fm = new Label();
                    fm.Font = new Font("Segoe UI", 8.5f);
                    fm.ForeColor = t.Muted;
                    fm.BackColor = t.Surface;
                    fm.AutoSize = false;
                    fm.TextAlign = ContentAlignment.MiddleRight;
                    fm.Visible = false;
                    Controls.Add(fm);
                    _fileMetas.Add(fm);
                }

                OnPaintExtra = delegate (Graphics g)
                {
                    if (_totalGb <= 0) return;
                    int barX = Dpi.Scaled(20);
                    int barY = Height - Dpi.Scaled(14);
                    int barW = Math.Max(Dpi.Scaled(100), Width - Dpi.Scaled(40));
                    int barH = Dpi.Scaled(4);
                    using (var trackBrush = new SolidBrush(MainForm.T.Surface2))
                    using (var trackPath = Ui.Round(new RectangleF(barX, barY, barW, barH), barH / 2f))
                        g.FillPath(trackBrush, trackPath);

                    int fillW = (int)Math.Round(barW * _storageRatio);
                    if (fillW > 0)
                    {
                        using (var fillBrush = new SolidBrush(_storageRatio > 0.9 ? MainForm.T.Warn : MainForm.T.Accent))
                        using (var fillPath = Ui.Round(new RectangleF(barX, barY, fillW, barH), barH / 2f))
                            g.FillPath(fillBrush, fillPath);
                    }
                };

                Resize += delegate { LayoutChildren(); };
                for (int i = MaxFileRows - 1; i >= 0; i--)
                {
                    _fileMetas[i].SendToBack();
                    _fileNames[i].SendToBack();
                }
                _meta1.SendToBack();
                _meta2.SendToBack();
            }

            private void LayoutChildren()
            {
                _statusPill.Location = new Point(_title.Location.X + _title.PreferredWidth + Dpi.Scaled(12),
                    _title.Location.Y + Math.Max(0, (_title.PreferredHeight - _statusPill.Height) / 2));
                int metaW = Dpi.Scaled(150);
                int y = Dpi.Scaled(92);
                for (int i = 0; i < MaxFileRows; i++)
                {
                    _fileNames[i].Location = new Point(Dpi.Scaled(20), y);
                    _fileNames[i].Size = new Size(Math.Max(Dpi.Scaled(60), Width - Dpi.Scaled(40) - metaW - Dpi.Scaled(8)), Dpi.Scaled(16));
                    _fileMetas[i].Location = new Point(Width - Dpi.Scaled(20) - metaW, y);
                    _fileMetas[i].Size = new Size(metaW, Dpi.Scaled(16));
                    y += Dpi.Scaled(17);
                }
                _meta1.Width = Math.Max(Dpi.Scaled(60), Width - Dpi.Scaled(40));
                _meta2.Width = Math.Max(Dpi.Scaled(60), Width - Dpi.Scaled(40));
                _meta1.Height = Dpi.Scaled(20);
                _meta2.Height = Dpi.Scaled(20);
                _meta2.Location = new Point(Dpi.Scaled(20), Dpi.Scaled(70));
                Invalidate();
            }

            public void UpdateState(Dictionary<string, object> dev)
            {
                if (dev == null) return;
                var t = MainForm.T;
                BackColor = t.Surface;
                DeviceId = MainForm.GetStr(dev, "device_id");
                string name = MainForm.GetStr(dev, "name");
                if (string.IsNullOrEmpty(name)) name = "Android Phone";
                if (_title.Text != name) _title.Text = name;
                _title.ForeColor = t.Text;
                _title.BackColor = t.Surface;

                bool connected = MainForm.GetBool(dev, "connected");
                string lastSeen = MainForm.GetStr(dev, "last_seen");
                if (string.IsNullOrEmpty(lastSeen)) lastSeen = "unknown";

                if (connected)
                    _statusPill.Set("Connected  \u00b7  " + lastSeen, t.OkSoft, t.Ok);
                else
                    _statusPill.Set("Offline  \u00b7  last seen " + lastSeen, t.Chip, t.Muted);

                int batPct = MainForm.GetInt(dev, "battery_pct");
                string power = MainForm.GetStr(dev, "power_state");
                bool isCharging = power == "charging" || power == "full";
                string batStr = batPct > 0
                    ? (isCharging ? "\u26a1 " : "") + batPct + "% (" + (string.IsNullOrEmpty(power) ? "discharging" : power) + ")"
                    : "Battery: unknown";

                int pairs = MainForm.GetInt(dev, "folder_pairs_count");
                string lastSync = MainForm.GetStr(dev, "last_sync");
                bool haveSync = !string.IsNullOrEmpty(lastSync) && lastSync != "never";
                string syncStr;
                if (pairs > 0)
                {
                    syncStr = connected ? "\u2713 All " + pairs + " folder pairs up to date"
                                        : pairs + " folder pairs configured";
                    if (haveSync) syncStr += "  \u00b7  synced " + lastSync;
                }
                else syncStr = "No sync pairs";

                bool powerSaver = MainForm.GetBool(dev, "power_saver");
                bool optWarn = MainForm.GetBool(dev, "battery_opt_warning");

                string meta1Text = batStr + "  \u00b7  " + syncStr
                    + (powerSaver ? "  \u00b7  power saver active" : "")
                    + (optWarn ? "  \u00b7  battery optimization warning" : "");
                if (_meta1.Text != meta1Text) _meta1.Text = meta1Text;
                _meta1.ForeColor = t.Muted;
                _meta1.BackColor = t.Surface;

                double freeGb = MainForm.GetDouble(dev, "storage_free_gb");
                double totalGb = MainForm.GetDouble(dev, "storage_total_gb");
                string storageStr = (freeGb >= 0 && totalGb > 0)
                    ? string.Format("Storage: {0:0.0} GB free of {1:0.0} GB total ({2:0}% used)", freeGb, totalGb, Math.Max(0, Math.Min(100, (1.0 - freeGb / totalGb) * 100.0)))
                    : "Storage: unknown";
                if (_meta2.Text != storageStr) _meta2.Text = storageStr;
                _meta2.ForeColor = t.Muted;
                _meta2.BackColor = t.Surface;

                _totalGb = totalGb;
                _storageRatio = (freeGb >= 0 && totalGb > 0) ? Math.Max(0.0, Math.Min(1.0, 1.0 - freeGb / totalGb)) : 0.0;

                object filesRaw;
                var files = dev.TryGetValue("recent_files", out filesRaw)
                    ? filesRaw as List<Dictionary<string, object>> : null;
                int shown = 0;
                if (files != null)
                {
                    foreach (var f in files)
                    {
                        if (shown >= MaxFileRows) break;
                        string fname = MainForm.GetStr(f, "name");
                        if (string.IsNullOrEmpty(fname)) continue;
                        string arrow = MainForm.GetStr(f, "direction") == "outgoing" ? "\u2191" : "\u2193";
                        string ntxt = arrow + "  " + fname;
                        string mtxt = MainForm.GetStr(f, "size") + "  \u00b7  " + MainForm.GetStr(f, "age");
                        if (_fileNames[shown].Text != ntxt) _fileNames[shown].Text = ntxt;
                        if (_fileMetas[shown].Text != mtxt) _fileMetas[shown].Text = mtxt;
                        _fileNames[shown].Visible = true;
                        _fileMetas[shown].Visible = true;
                        shown++;
                    }
                }
                for (int i = shown; i < MaxFileRows; i++)
                {
                    _fileNames[i].Visible = false;
                    _fileMetas[i].Visible = false;
                }
                _fileRows = shown;
                int newHeight = Dpi.Scaled(116) + (_fileRows > 0 ? _fileRows * Dpi.Scaled(17) + Dpi.Scaled(4) : 0);
                if (Height != newHeight) Height = newHeight;

                LayoutChildren();
            }
        }

        private void ApplyHealth()
        {
            var src = new List<DocRow>();
            if (_showIgnored)
            {
                foreach (string rel in _ignoredList)
                    src.Add(new DocRow { Rel = rel, Person = "", Mb = -1, Ignored = true });
            }
            else
            {
                foreach (var item in _pending)
                    src.Add(new DocRow
                    {
                        Rel = GetStr(item, "rel"),
                        Person = GetStr(item, "person"),
                        Mb = GetDouble(item, "size_mb"),
                        Ignored = false
                    });
            }

            string q = (_search != null ? _search.Text : "").Trim().ToLowerInvariant();
            if (!string.IsNullOrEmpty(q))
            {
                src = src.Where(r => (r.Rel != null && r.Rel.ToLowerInvariant().Contains(q))
                    || (r.Person != null && r.Person.ToLowerInvariant().Contains(q))).ToList();
            }

            int sort = _sort != null ? _sort.SelectedIndex : 0;
            if (sort == 0) src = src.OrderBy(r => r.Rel).ToList();
            else if (sort == 1) src = src.OrderBy(r => r.Person).ThenBy(r => r.Rel).ToList();
            else if (sort == 2) src = src.OrderByDescending(r => r.Mb).ToList();

            _rows = src;

            int total = _showIgnored ? _ignoredList.Count : _pending.Count;
            if (_segPending != null && _segIgnored != null)
            {
                _segPending.Kind = !_showIgnored ? 1 : 3;
                _segPending.Text = "Pending (" + _pending.Count + ")";
                _segIgnored.Kind = _showIgnored ? 1 : 3;
                _segIgnored.Text = "Ignored (" + _ignoredList.Count + ")";
                _segPending.Invalidate();
                _segIgnored.Invalidate();
            }
            if (_countPill != null)
            {
                string pillText = _rows.Count == total ? total.ToString() : _rows.Count + " of " + total;
                _countPill.Set(pillText + (_showIgnored ? " ignored" : " pending"),
                    total > 0 && !_showIgnored ? _theme.DangerSoft : _theme.Chip,
                    total > 0 && !_showIgnored ? _theme.Danger : _theme.Muted);
            }

            _docs.BeginUpdate();
            _docs.Items.Clear();
            foreach (var r in _rows) _docs.Items.Add(r);
            _docs.EndUpdate();

            if (_healthEmpty != null)
            {
                bool empty = _rows.Count == 0;
                _healthEmpty.Visible = empty;
                _healthEmpty.Text = _showIgnored
                    ? "Nothing ignored. Dismissed documents will appear here."
                    : (q.Length > 0 ? "No documents match \u201c" + q + "\u201d."
                        : "All clear \u2014 everything in MEGA Health is imported.");
            }
            UpdateHealthToolbarLabels();
            UpdateNavBadge();
        }

        private void UpdateStamp()
        {
            if (_stampLabel == null || IsDisposed) return;
            string s;
            var age = DateTime.Now - _lastRefresh;
            if (_lastRefresh == DateTime.MinValue) s = "never refreshed";
            else if (age.TotalSeconds < 3) s = "refreshed just now";
            else if (age.TotalSeconds < 90) s = "refreshed " + (int)age.TotalSeconds + "s ago";
            else s = "refreshed " + (int)(age.TotalMinutes) + "m ago";
            _stampLabel.Text = s;
            UpdateStatusBar();
        }

        private void UpdateStatusBar()
        {
            if (_watchPill == null) return;
            bool watch = GetBool(_status, "watcher_running");
            int pid = GetInt(_status, "watcher_pid");
            _watchPill.Set(watch ? "\u25cf watcher running" + (pid > 0 ? " " + pid : "") : "\u25cb watcher stopped",
                watch ? _theme.OkSoft : _theme.DangerSoft, watch ? _theme.Ok : _theme.Danger);
        }

        // The 8s data refresh only makes sense while the health watcher is
        // running, so keep the poll timer in sync with its state. After stopping
        // the watcher the GUI stops polling entirely; starting it resumes.
        private void SyncPollTimer()
        {
            if (_pollTimer == null || _status == null) return;
            _pollTimer.Enabled = GetBool(_status, "watcher_running");
        }

        // ---------------- theme ----------------

        private void ToggleTheme()
        {
            _theme = Theme.Make(!_theme.Dark);
            SaveState();
            Native.ApplyTitleBarTheme(Handle, _theme.Dark);
            int keep = _page;
            BuildUi();
            _page = keep;
            SelectPage(keep);
            ApplyAll();
            UpdateStamp();
            SafeLog("[gui] theme switched to " + (_theme.Dark ? "dark" : "light"));
        }

        // ---------------- health actions ----------------

        private List<DocRow> SelectedRows()
        {
            var list = new List<DocRow>();
            if (_docs == null) return list;
            foreach (int i in _docs.SelectedIndices)
                if (i >= 0 && i < _rows.Count) list.Add(_rows[i]);
            return list;
        }

        private bool OpenDocRow(DocRow r)
        {
            if (r == null) return false;
            string full = Path.Combine(_watchDir, r.Rel);
            if (!File.Exists(full)) { SafeLog("[error] File not found: " + full); return false; }
            try
            {
                Process.Start(new ProcessStartInfo(full) { UseShellExecute = true });
                return true;
            }
            catch (Exception ex) { SafeLog("[error] " + ex.Message); return false; }
        }

        private void OpenSelectedDoc()
        {
            var rows = SelectedRows();
            if (rows.Count == 0) { SafeLog("[gui] Select a document row first."); return; }
            int opened = 0;
            foreach (var r in rows) if (OpenDocRow(r)) opened++;
            if (rows.Count > 1) SafeLog("[gui] Opened " + opened + " of " + rows.Count + " document(s).");
        }

        private void OpenSelectedFolder()
        {
            var rows = SelectedRows();
            if (rows.Count == 0) return;
            string dir;
            if (rows.Count == 1)
            {
                dir = Path.GetDirectoryName(Path.Combine(_watchDir, rows[0].Rel));
            }
            else
            {
                // Reveal the deepest folder all selected docs share.
                string common = Path.GetDirectoryName(Path.Combine(_watchDir, rows[0].Rel));
                foreach (var r in rows)
                {
                    string d = Path.GetDirectoryName(Path.Combine(_watchDir, r.Rel));
                    while (!string.IsNullOrEmpty(common) && !d.StartsWith(common, StringComparison.OrdinalIgnoreCase))
                        common = Path.GetDirectoryName(common);
                }
                dir = common;
            }
            if (!string.IsNullOrEmpty(dir) && Directory.Exists(dir))
                try { Process.Start("explorer.exe", dir); } catch { }
        }

        private void CopySelectedPath()
        {
            var rows = SelectedRows();
            if (rows.Count == 0) return;
            var sb = new StringBuilder();
            foreach (var r in rows)
            {
                if (sb.Length > 0) sb.Append("\r\n");
                sb.Append(Path.Combine(_watchDir, r.Rel));
            }
            try { Clipboard.SetText(sb.ToString()); SafeLog("[gui] " + rows.Count + " path(s) copied"); }
            catch { }
        }

        private void IgnoreOrRestoreSelected()
        {
            var rows = SelectedRows();
            if (rows.Count == 0) { SafeLog("[gui] Select a document row first."); return; }
            var args = new List<string[]>();
            foreach (var r in rows)
                args.Add(new[] { "health", _showIgnored ? "restore" : "ignore", r.Rel });
            string verb = _showIgnored ? "Restoring" : "Ignoring";
            StartBatchJob(verb + " " + rows.Count + " document(s)", args, true, _ignoreBtn);
        }

        // ---------------- jobs ----------------

        private void StartJob(string title, string[] hubArgs, bool refreshAfter, FlatButton srcBtn)
        {
            if (!File.Exists(_pythonExe))
            {
                SafeLog("[error] Python engine not found: " + _pythonExe);
                return;
            }
            if (_busy)
            {
                SafeLog("[hub] A task is already running - wait for it to finish.");
                return;
            }
            _busy = true;
            string origText = null;
            if (srcBtn != null)
            {
                origText = srcBtn.Text;
                srcBtn.Enabled = false;
                srcBtn.Text = "Working\u2026";
            }
            SafeLog("[hub] " + title + " ...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                int rc = RunStreaming(hubArgs);
                BeginInvokeIfReady(delegate
                {
                    _busy = false;
                    if (srcBtn != null) { srcBtn.Enabled = true; srcBtn.Text = origText; }
                    SafeLog("[hub] finished (exit " + rc + ")");
                    _lastRefresh = DateTime.Now;
                    if (refreshAfter)
                    {
                        _lastJson = null;
                        RefreshData();
                    }
                    else { UpdateStamp(); }
                });
            });
        }

        private void ConfirmThenStart(string title, string detail, string jobTitle, string[] args, FlatButton srcBtn = null)
        {
            DialogResult r = MessageBox.Show(this, detail, title,
                MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (r == DialogResult.Yes)
            {
                SelectPage(3);
                StartJob(jobTitle, args, true, srcBtn);
            }
        }

        // Runs a batch of hub commands in one worker (so the busy-guard stays
        // set for the whole set) and refreshes once at the end - used for acting
        // on every selected health doc at once.
        private void StartBatchJob(string title, List<string[]> argSets, bool refreshAfter, FlatButton srcBtn)
        {
            if (!File.Exists(_pythonExe))
            {
                SafeLog("[error] Python engine not found: " + _pythonExe);
                return;
            }
            if (_busy)
            {
                SafeLog("[hub] A task is already running - wait for it to finish.");
                return;
            }
            _busy = true;
            string origText = null;
            if (srcBtn != null)
            {
                origText = srcBtn.Text;
                srcBtn.Enabled = false;
                srcBtn.Text = "Working\u2026";
            }
            SafeLog("[hub] " + title + " ...");
            ThreadPool.QueueUserWorkItem(delegate
            {
                foreach (var a in argSets)
                    RunStreaming(a);
                BeginInvokeIfReady(delegate
                {
                    _busy = false;
                    if (srcBtn != null) { srcBtn.Enabled = true; srcBtn.Text = origText; }
                    SafeLog("[hub] finished (" + argSets.Count + " item(s))");
                    _lastRefresh = DateTime.Now;
                    if (refreshAfter) { _lastJson = null; RefreshData(); }
                    else UpdateStamp();
                });
            });
        }

        private ProcessStartInfo MakePsi(string[] hubArgs)
        {
            var sb = new StringBuilder();
            sb.Append("-u ").Append(Quote(_hubPy));
            foreach (string a in hubArgs) sb.Append(" ").Append(Quote(a));
            var psi = new ProcessStartInfo();
            psi.FileName = _pythonExe;
            psi.Arguments = sb.ToString();
            psi.WorkingDirectory = _baseDir;
            psi.UseShellExecute = false;
            psi.RedirectStandardInput = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.CreateNoWindow = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            try { psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1"; } catch { }
            return psi;
        }

        private static string Quote(string s)
        {
            return "\"" + s.Replace("\"", "\\\"") + "\"";
        }

        private int RunStreaming(string[] hubArgs)
        {
            try
            {
                using (Process p = Process.Start(MakePsi(hubArgs)))
                {
                    p.OutputDataReceived += delegate (object s, DataReceivedEventArgs e)
                    {
                        if (e.Data != null) SafeLog(e.Data);
                    };
                    p.ErrorDataReceived += delegate (object s, DataReceivedEventArgs e)
                    {
                        if (e.Data != null) SafeLog(e.Data);
                    };
                    p.BeginOutputReadLine();
                    p.BeginErrorReadLine();
                    p.WaitForExit();
                    return p.ExitCode;
                }
            }
            catch (Exception ex)
            {
                SafeLog("[error] " + ex.Message);
                return -1;
            }
        }

        private string RunCapture(string[] hubArgs)
        {
            try
            {
                using (Process p = Process.Start(MakePsi(hubArgs)))
                {
                    string so = p.StandardOutput.ReadToEnd();
                    string se = p.StandardError.ReadToEnd();
                    p.WaitForExit();
                    return string.IsNullOrEmpty(so) ? se : so;
                }
            }
            catch (Exception ex)
            {
                SafeLog("[error] " + ex.Message);
                return "";
            }
        }

        private void BeginInvokeIfReady(MethodInvoker action)
        {
            if (IsHandleCreated)
                BeginInvoke(action);
        }

        private void SafeLog(string line)
        {
            Action append = delegate
            {
                if (!IsHandleCreated || IsDisposed) return;
                if (_log == null) return;
                Color c = _theme.Text;
                string low = line.ToLowerInvariant();
                if (low.Contains("[error]") || low.Contains("fail") || low.Contains("traceback")) c = _theme.Danger;
                else if (low.Contains("ok") || low.Contains("finished (exit 0)") || low.Contains("success") || low.Contains("staged")) c = _theme.Ok;
                else if (low.StartsWith("[gui]")) c = _theme.Muted;
                _log.SelectionStart = _log.TextLength;
                _log.SelectionLength = 0;
                _log.SelectionColor = c;
                _log.AppendText("[" + DateTime.Now.ToString("HH:mm:ss") + "] " + line + Environment.NewLine);
                if (_log.TextLength > 400000) _log.Clear();
                if (_logEmpty != null) _logEmpty.Visible = _log.TextLength == 0;
                if (_autoscroll)
                    _log.SelectionStart = _log.TextLength;
                _log.ScrollToCaret();
            };
            if (InvokeRequired)
            {
                try { BeginInvoke(append); } catch (ObjectDisposedException) { } catch (InvalidOperationException) { }
            }
            else append();
        }

        // ---------------- json helpers ----------------

        private static string GetStr(Dictionary<string, object> d, string key)
        {
            if (d == null) return "";
            object v;
            return d.TryGetValue(key, out v) && v != null ? v.ToString() : "";
        }

        private static int GetInt(Dictionary<string, object> d, string key)
        {
            if (d == null) return 0;
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return 0;
            try { return Convert.ToInt32(v); }
            catch { return 0; }
        }

        private static double GetDouble(Dictionary<string, object> d, string key)
        {
            if (d == null) return -1;
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return -1;
            try { return Convert.ToDouble(v); }
            catch { return -1; }
        }

        private static bool GetBool(Dictionary<string, object> d, string key)
        {
            if (d == null) return false;
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return false;
            try { return Convert.ToBoolean(v); }
            catch { return false; }
        }

        private Dictionary<string, object> GetDict(Dictionary<string, object> d, string key)
        {
            if (d == null) return null;
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return null;
            var inner = v as Dictionary<string, object>;
            if (inner != null) return inner;
            try
            {
                var map = v as System.Collections.IDictionary;
                if (map != null)
                {
                    var converted = new Dictionary<string, object>();
                    foreach (System.Collections.DictionaryEntry entry in map)
                        converted[entry.Key.ToString()] = entry.Value;
                    return converted;
                }
            }
            catch { }
            return null;
        }

        private List<Dictionary<string, object>> GetList(Dictionary<string, object> d, string key)
        {
            if (d == null) return new List<Dictionary<string, object>>();
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return new List<Dictionary<string, object>>();
            var raw = v as System.Collections.IEnumerable;
            var result = new List<Dictionary<string, object>>();
            if (raw == null) return result;
            foreach (object item in raw)
            {
                var dict = item as Dictionary<string, object>;
                if (dict != null) result.Add(dict);
            }
            return result;
        }

        private List<string> GetStringList(Dictionary<string, object> d, string key)
        {
            var result = new List<string>();
            if (d == null) return result;
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return result;
            var raw = v as System.Collections.IEnumerable;
            if (raw == null) return result;
            foreach (object item in raw)
                if (item != null) result.Add(item.ToString());
            return result;
        }

        private Dictionary<string, object> LoadRawConfig()
        {
            try
            {
                string p = Path.Combine(_baseDir, "config.json");
                if (File.Exists(p))
                {
                    var res = _json.Deserialize<Dictionary<string, object>>(File.ReadAllText(p));
                    if (res != null) return res;
                }
            }
            catch (Exception ex)
            {
                SafeLog("[error] Failed to load config.json: " + ex.Message);
            }
            return new Dictionary<string, object>();
        }

        private void SaveRawConfig(Dictionary<string, object> cfg)
        {
            try
            {
                string p = Path.Combine(_baseDir, "config.json");
                string jsonStr = FormatJson(_json.Serialize(cfg));
                File.WriteAllText(p, jsonStr, Encoding.UTF8);
                SafeLog("[gui] Saved configuration to config.json");
                BuildAppsCards();
                RefreshData();
                ApplySettings();
            }
            catch (Exception ex)
            {
                SafeLog("[error] Failed to save config.json: " + ex.Message);
            }
        }

        private string ResolveVars(string val, Dictionary<string, object> cfg = null)
        {
            if (string.IsNullOrEmpty(val)) return "";
            if (cfg == null) cfg = LoadRawConfig();
            var vars = GetDict(cfg, "variables");
            for (int i = 0; i < 5; i++)
            {
                string prev = val;
                if (vars != null)
                {
                    foreach (var kv in vars)
                    {
                        string k = kv.Key;
                        string v = kv.Value != null ? kv.Value.ToString() : "";
                        val = val.Replace("${" + k + "}", v).Replace("%" + k + "%", v);
                    }
                }
                try
                {
                    val = Environment.ExpandEnvironmentVariables(val);
                }
                catch { }
                if (val == prev) break;
            }
            return val;
        }

        private static string FormatJson(string json)
        {
            if (string.IsNullOrEmpty(json)) return "";
            var sb = new StringBuilder();
            bool inQuote = false;
            bool escape = false;
            int indent = 0;
            for (int i = 0; i < json.Length; i++)
            {
                char ch = json[i];
                if (escape)
                {
                    sb.Append(ch);
                    escape = false;
                    continue;
                }
                if (ch == '\\')
                {
                    sb.Append(ch);
                    escape = true;
                    continue;
                }
                if (ch == '\"')
                {
                    inQuote = !inQuote;
                    sb.Append(ch);
                    continue;
                }
                if (inQuote)
                {
                    sb.Append(ch);
                    continue;
                }
                if (ch == '{' || ch == '[')
                {
                    sb.Append(ch);
                    sb.AppendLine();
                    indent += 2;
                    sb.Append(new string(' ', indent));
                }
                else if (ch == '}' || ch == ']')
                {
                    sb.AppendLine();
                    indent = Math.Max(0, indent - 2);
                    sb.Append(new string(' ', indent));
                    sb.Append(ch);
                }
                else if (ch == ',')
                {
                    sb.Append(ch);
                    sb.AppendLine();
                    sb.Append(new string(' ', indent));
                }
                else if (ch == ':')
                {
                    sb.Append(": ");
                }
                else if (!char.IsWhiteSpace(ch))
                {
                    sb.Append(ch);
                }
            }
            return sb.ToString();
        }

        // ---------------- keyboard ----------------

        private void OnKeyDown(object s, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.F5) { RefreshData(); e.Handled = true; return; }
            if (e.Control && e.KeyCode == Keys.F) { SelectPage(1); _search.Focus(); e.Handled = true; return; }
            if (_page == 1)
            {
                if (e.Control && e.KeyCode == Keys.A)
                {
                    if (ActiveControl == _search) return; // leave Ctrl+A to the search box
                    SelectAllDocs(); e.Handled = true; return;
                }
                if (e.KeyCode == Keys.Delete) { IgnoreOrRestoreSelected(); e.Handled = true; }
                else if (e.KeyCode == Keys.Enter) { OpenSelectedDoc(); e.Handled = true; }
            }
        }

        // ---------------- stat tile ----------------

        internal class StatTile : Card
        {
            private string _value = "";
            private string _caption = "";
            private string _icon = "";
            private Color _valueColor = Color.White;
            private readonly FlatButton _action;
            private readonly FlatButton _action2;

            public StatTile(string value, string caption, string actionText, string action2Text = null)
            {
                Radius = Dpi.Scaled(14);
                _value = value ?? "";
                _caption = caption ?? "";
                _valueColor = MainForm.T.Text;

                if (!string.IsNullOrEmpty(actionText))
                {
                    _action = new FlatButton();
                    _action.Kind = 3;
                    _action.Font = new Font("Segoe UI Semibold", 8.5f);
                    _action.Radius = Dpi.Scaled(7);
                    _action.Text = actionText;
                    int bw = Math.Max(Dpi.Scaled(50), TextRenderer.MeasureText(actionText, _action.Font).Width + Dpi.Scaled(14));
                    _action.Size = new Size(bw, Dpi.Scaled(26));
                    Controls.Add(_action);
                }

                if (!string.IsNullOrEmpty(action2Text))
                {
                    _action2 = new FlatButton();
                    _action2.Kind = 3;
                    _action2.Font = new Font("Segoe UI Semibold", 8.5f);
                    _action2.Radius = Dpi.Scaled(7);
                    _action2.Text = action2Text;
                    int bw = Math.Max(Dpi.Scaled(50), TextRenderer.MeasureText(action2Text, _action2.Font).Width + Dpi.Scaled(14));
                    _action2.Size = new Size(bw, Dpi.Scaled(26));
                    Controls.Add(_action2);
                }

                Resize += delegate { LayoutTile(); };
                LayoutTile();
            }

            private void LayoutTile()
            {
                int pad = Dpi.Scaled(14);
                int botPad = Dpi.Scaled(12);
                int botActionH = Dpi.Scaled(26);
                int right = Width - pad;
                if (_action != null)
                {
                    _action.Location = new Point(right - _action.Width, Height - botPad - botActionH);
                    right -= _action.Width + Dpi.Scaled(6);
                }
                if (_action2 != null)
                {
                    _action2.Location = new Point(right - _action2.Width, Height - botPad - botActionH);
                }
                Invalidate();
            }

            public string Value
            {
                get { return _value; }
                set { _value = value ?? ""; Invalidate(); }
            }

            public string Caption
            {
                get { return _caption; }
                set { _caption = value ?? ""; Invalidate(); }
            }

            public Color ValueColor
            {
                get { return _valueColor; }
                set { _valueColor = value; Invalidate(); }
            }

            public void SetIcon(string glyph)
            {
                _icon = glyph ?? "";
                Invalidate();
            }

            public FlatButton ActionButton
            {
                get { return _action; }
            }

            public FlatButton Action2Button
            {
                get { return _action2; }
            }

            public event EventHandler ActionClick
            {
                add { if (_action != null) _action.Click += value; }
                remove { if (_action != null) _action.Click -= value; }
            }

            public event EventHandler Action2Click
            {
                add { if (_action2 != null) _action2.Click += value; }
                remove { if (_action2 != null) _action2.Click -= value; }
            }

            protected override void OnPaint(PaintEventArgs e)
            {
                base.OnPaint(e);

                var g = e.Graphics;
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
                var t = MainForm.T;

                int pad = Dpi.Scaled(14);
                int topPad = Dpi.Scaled(12);
                int botPad = Dpi.Scaled(12);
                int botActionH = Dpi.Scaled(26);
                int botActionY = Height - botPad - botActionH;

                // 1. Draw Icon in top-right corner
                int iconW = 0;
                if (!string.IsNullOrEmpty(_icon))
                {
                    using (var iconFont = new Font("Segoe UI", 12.5f))
                    {
                        Size isz = TextRenderer.MeasureText(g, _icon, iconFont);
                        iconW = isz.Width + Dpi.Scaled(6);
                        var iconRect = new Rectangle(Width - pad - isz.Width, topPad + Dpi.Scaled(2), isz.Width, isz.Height);
                        Color ic = Color.FromArgb(100, t.Muted);
                        TextRenderer.DrawText(g, _icon, iconFont, iconRect, ic,
                            TextFormatFlags.Right | TextFormatFlags.Top | TextFormatFlags.NoPadding);
                    }
                }

                // 2. Action button reserved width at bottom-right
                int actionW = 0;
                if (_action != null && _action.Visible)
                {
                    actionW = _action.Width + Dpi.Scaled(8);
                }

                // 3. Draw Value in upper area
                if (!string.IsNullOrEmpty(_value))
                {
                    using (var valFont = new Font("Segoe UI Light", 19.5f))
                    {
                        Size vsz = TextRenderer.MeasureText(g, _value, valFont);
                        int maxValW = Math.Max(Dpi.Scaled(30), Width - pad * 2 - iconW);
                        int valH = vsz.Height + Dpi.Scaled(2);
                        var valRect = new Rectangle(pad, topPad, maxValW, valH);
                        TextRenderer.DrawText(g, _value, valFont, valRect, _valueColor,
                            TextFormatFlags.Left | TextFormatFlags.Top | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
                    }
                }

                // 4. Draw Caption in middle area across full width (never truncated by action button)
                if (!string.IsNullOrEmpty(_caption))
                {
                    using (var capFont = new Font("Segoe UI", 9.5f))
                    {
                        Size csz = TextRenderer.MeasureText(g, _caption, capFont);
                        int maxCapW = Math.Max(Dpi.Scaled(30), Width - pad * 2);
                        int capH = csz.Height + Dpi.Scaled(2);
                        int capY = topPad + Dpi.Scaled(32);
                        var capRect = new Rectangle(pad, capY, maxCapW, capH);
                        TextRenderer.DrawText(g, _caption, capFont, capRect, t.Muted,
                            TextFormatFlags.Left | TextFormatFlags.Top | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
                    }
                }
            }
        }

        internal class AppCard : Card
        {
            private readonly Label _path;

            public AppCard(string name, string target)
            {
                Width = Dpi.Scaled(270);
                Height = Dpi.Scaled(84);
                Margin = new Padding(0, 0, Dpi.Scaled(10), Dpi.Scaled(10));
                Cursor = Cursors.Hand;

                var t = MainForm.T;
                var title = new Label();
                title.Text = name;
                title.Font = new Font("Segoe UI Semibold", 12.5f);
                title.ForeColor = t.Text;
                title.BackColor = t.Surface;
                title.AutoSize = false;
                title.AutoEllipsis = true;
                title.TextAlign = ContentAlignment.MiddleLeft;
                title.Size = new Size(Width - Dpi.Scaled(110), Dpi.Scaled(24));
                title.Location = new Point(Dpi.Scaled(16), Dpi.Scaled(13));
                Controls.Add(title);

                _path = new Label();
                _path.Font = new Font("Segoe UI", 9f);
                _path.ForeColor = t.Muted;
                _path.BackColor = t.Surface;
                _path.AutoSize = false;
                _path.AutoEllipsis = true;
                _path.TextAlign = ContentAlignment.MiddleLeft;
                _path.Size = new Size(Width - Dpi.Scaled(32), Dpi.Scaled(18));
                _path.Location = new Point(Dpi.Scaled(16), Dpi.Scaled(46));
                _path.Text = target;
                Controls.Add(_path);

                var open = new Label();
                open.Font = new Font("Segoe UI Semibold", 9f);
                open.ForeColor = t.Accent;
                open.BackColor = t.Surface;
                open.AutoSize = true;
                open.Text = "Launch \u25b8";
                open.Location = new Point(Width - Dpi.Scaled(80), Dpi.Scaled(15));
                Controls.Add(open);
                Resize += delegate
                {
                    open.Location = new Point(Width - open.Width - Dpi.Scaled(16), Dpi.Scaled(15));
                    title.Width = Math.Max(Dpi.Scaled(60), Width - open.Width - Dpi.Scaled(48));
                    _path.Width = Width - Dpi.Scaled(32);
                };

                Paint += delegate (object s, PaintEventArgs e)
                {
                    var g = e.Graphics;
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    using (var pen = new Pen(MouseOver ? t.Accent : t.Line, MouseOver ? 1.4f : 1f))
                    using (var p2 = Ui.Round(new RectangleF(0.5f, 0.5f, Width - 1f, Height - 1f), Radius))
                        g.DrawPath(pen, p2);
                };
                MouseEnter += delegate { Invalidate(); };
                MouseLeave += delegate { Invalidate(); };
            }

            private bool MouseOver
            {
                get { return ClientRectangle.Contains(PointToClient(Cursor.Position)); }
            }
        }
    }

    // ---------------- configuration dialogs ----------------

    internal class StyledForm : Form
    {
        public StyledForm()
        {
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;
            Font = new Font("Segoe UI", 9.5f);
            BackColor = MainForm.T.Surface;
            ForeColor = MainForm.T.Text;
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            Native.ApplyTitleBarTheme(Handle, MainForm.T.Dark);
        }
    }

    internal class VariableEditDialog : StyledForm
    {
        public string VarName { get { return _nameBox.Text.Trim(); } }
        public string VarValue { get { return _valBox.Text.Trim(); } }

        private TextBox _nameBox;
        private TextBox _valBox;

        public VariableEditDialog(string name = "", string val = "", bool isNew = true)
        {
            Text = isNew ? "Add Global Variable" : "Edit Global Variable";
            ClientSize = new Size(Dpi.Scaled(480), Dpi.Scaled(240));

            var t = MainForm.T;
            int pad = Dpi.Scaled(20);
            int y = Dpi.Scaled(16);

            var titleLbl = new Label();
            titleLbl.Text = isNew ? "New Device / Folder Root" : "Edit Device / Folder Root";
            titleLbl.Font = new Font("Segoe UI Semibold", 12f);
            titleLbl.ForeColor = t.Text;
            titleLbl.Location = new Point(pad, y);
            titleLbl.AutoSize = true;
            Controls.Add(titleLbl);
            y += Dpi.Scaled(34);

            var nameLbl = new Label();
            nameLbl.Text = "Variable Name (e.g. DEV_ROOT, MEGA_ROOT):";
            nameLbl.ForeColor = t.Muted;
            nameLbl.Location = new Point(pad, y);
            nameLbl.AutoSize = true;
            Controls.Add(nameLbl);
            y += Dpi.Scaled(20);

            _nameBox = new TextBox();
            _nameBox.BorderStyle = BorderStyle.FixedSingle;
            _nameBox.BackColor = t.Surface2;
            _nameBox.ForeColor = t.Text;
            _nameBox.Location = new Point(pad, y);
            _nameBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            _nameBox.Text = name;
            _nameBox.ReadOnly = !isNew;
            Controls.Add(_nameBox);
            y += Dpi.Scaled(34);

            var valLbl = new Label();
            valLbl.Text = "Folder Path / Value on this device:";
            valLbl.ForeColor = t.Muted;
            valLbl.Location = new Point(pad, y);
            valLbl.AutoSize = true;
            Controls.Add(valLbl);
            y += Dpi.Scaled(20);

            int browseW = Dpi.Scaled(80);
            _valBox = new TextBox();
            _valBox.BorderStyle = BorderStyle.FixedSingle;
            _valBox.BackColor = t.Surface2;
            _valBox.ForeColor = t.Text;
            _valBox.Location = new Point(pad, y);
            _valBox.Size = new Size(ClientSize.Width - pad * 2 - browseW - Dpi.Scaled(8), Dpi.Scaled(24));
            _valBox.Text = val;
            Controls.Add(_valBox);

            var browseBtn = new FlatButton();
            browseBtn.Kind = 3;
            browseBtn.Text = "Browse…";
            browseBtn.Location = new Point(_valBox.Right + Dpi.Scaled(8), y - Dpi.Scaled(2));
            browseBtn.Size = new Size(browseW, Dpi.Scaled(28));
            browseBtn.Click += delegate
            {
                using (var fbd = new FolderBrowserDialog())
                {
                    fbd.Description = "Select Folder for " + _nameBox.Text;
                    if (Directory.Exists(_valBox.Text)) fbd.SelectedPath = _valBox.Text;
                    if (fbd.ShowDialog(this) == DialogResult.OK)
                        _valBox.Text = fbd.SelectedPath;
                }
            };
            Controls.Add(browseBtn);
            y += Dpi.Scaled(46);

            var saveBtn = new FlatButton();
            saveBtn.Kind = 1;
            saveBtn.Text = "Save";
            saveBtn.Size = new Size(Dpi.Scaled(90), Dpi.Scaled(32));
            saveBtn.Location = new Point(ClientSize.Width - pad - saveBtn.Width, y);
            saveBtn.Click += delegate
            {
                if (string.IsNullOrEmpty(VarName))
                {
                    MessageBox.Show(this, "Variable name cannot be empty.", "Validation", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                DialogResult = DialogResult.OK;
                Close();
            };
            Controls.Add(saveBtn);

            var cancelBtn = new FlatButton();
            cancelBtn.Kind = 0;
            cancelBtn.Text = "Cancel";
            cancelBtn.Size = new Size(Dpi.Scaled(80), Dpi.Scaled(32));
            cancelBtn.Location = new Point(saveBtn.Left - cancelBtn.Width - Dpi.Scaled(8), y);
            cancelBtn.Click += delegate { DialogResult = DialogResult.Cancel; Close(); };
            Controls.Add(cancelBtn);

            ClientSize = new Size(ClientSize.Width, y + saveBtn.Height + pad);
        }
    }

    internal class ProjectEditDialog : StyledForm
    {
        public string ProjName { get { return _nameBox.Text.Trim(); } }
        public string ProjPath { get { return _pathBox.Text.Trim(); } }
        public string BuildCmd { get { return _buildBox.Text.Trim(); } }
        public string ApkCmd { get { return _apkBox.Text.Trim(); } }
        public string DeployDir { get { return _deployDirBox.Text.Trim(); } }
        public string DeployExe { get { return _deployExeBox.Text.Trim(); } }
        public string BuildOutput { get { return _buildOutputBox.Text.Trim(); } }

        private TextBox _nameBox;
        private TextBox _pathBox;
        private TextBox _buildBox;
        private TextBox _apkBox;
        private TextBox _deployDirBox;
        private TextBox _deployExeBox;
        private TextBox _buildOutputBox;

        public ProjectEditDialog(string name = "", Dictionary<string, object> data = null, bool isNew = true)
        {
            Text = isNew ? "Add Project" : "Edit Project";
            ClientSize = new Size(Dpi.Scaled(560), Dpi.Scaled(480));

            var t = MainForm.T;
            int pad = Dpi.Scaled(20);
            int y = Dpi.Scaled(16);

            var titleLbl = new Label();
            titleLbl.Text = isNew ? "Configure New Project" : "Edit Project: " + name;
            titleLbl.Font = new Font("Segoe UI Semibold", 12f);
            titleLbl.ForeColor = t.Text;
            titleLbl.Location = new Point(pad, y);
            titleLbl.AutoSize = true;
            Controls.Add(titleLbl);
            y += Dpi.Scaled(32);

            var nameLbl = new Label();
            nameLbl.Text = "Project Identifier (lowercase, e.g. conduit):";
            nameLbl.ForeColor = t.Muted;
            nameLbl.Location = new Point(pad, y);
            nameLbl.AutoSize = true;
            Controls.Add(nameLbl);
            y += Dpi.Scaled(18);

            _nameBox = new TextBox();
            _nameBox.BorderStyle = BorderStyle.FixedSingle;
            _nameBox.BackColor = t.Surface2;
            _nameBox.ForeColor = t.Text;
            _nameBox.Location = new Point(pad, y);
            _nameBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            _nameBox.Text = name;
            _nameBox.ReadOnly = !isNew;
            Controls.Add(_nameBox);
            y += Dpi.Scaled(30);

            var pathLbl = new Label();
            pathLbl.Text = "Project Root Directory (can use ${DEV_ROOT}):";
            pathLbl.ForeColor = t.Muted;
            pathLbl.Location = new Point(pad, y);
            pathLbl.AutoSize = true;
            Controls.Add(pathLbl);
            y += Dpi.Scaled(18);

            int browseW = Dpi.Scaled(80);
            _pathBox = new TextBox();
            _pathBox.BorderStyle = BorderStyle.FixedSingle;
            _pathBox.BackColor = t.Surface2;
            _pathBox.ForeColor = t.Text;
            _pathBox.Location = new Point(pad, y);
            _pathBox.Size = new Size(ClientSize.Width - pad * 2 - browseW - Dpi.Scaled(8), Dpi.Scaled(24));
            string curPath = data != null && data.ContainsKey("path") ? data["path"].ToString() : "";
            _pathBox.Text = curPath;
            Controls.Add(_pathBox);

            var browsePathBtn = new FlatButton();
            browsePathBtn.Kind = 3;
            browsePathBtn.Text = "Browse…";
            browsePathBtn.Location = new Point(_pathBox.Right + Dpi.Scaled(8), y - Dpi.Scaled(2));
            browsePathBtn.Size = new Size(browseW, Dpi.Scaled(28));
            browsePathBtn.Click += delegate
            {
                using (var fbd = new FolderBrowserDialog())
                {
                    fbd.Description = "Select Project Root Folder";
                    if (Directory.Exists(_pathBox.Text)) fbd.SelectedPath = _pathBox.Text;
                    if (fbd.ShowDialog(this) == DialogResult.OK)
                        _pathBox.Text = fbd.SelectedPath;
                }
            };
            Controls.Add(browsePathBtn);
            y += Dpi.Scaled(30);

            var buildLbl = new Label();
            buildLbl.Text = "Build Command (Task):";
            buildLbl.ForeColor = t.Muted;
            buildLbl.Location = new Point(pad, y);
            buildLbl.AutoSize = true;
            Controls.Add(buildLbl);
            y += Dpi.Scaled(18);

            string curBuild = "";
            string curApk = "";
            if (data != null)
            {
                var tasks = data.ContainsKey("tasks") ? data["tasks"] as Dictionary<string, object> : null;
                if (tasks != null)
                {
                    if (tasks.ContainsKey("build")) curBuild = tasks["build"].ToString();
                    if (tasks.ContainsKey("build:apk")) curApk = tasks["build:apk"].ToString();
                }
                else if (data.ContainsKey("build_script"))
                {
                    curBuild = "powershell -NoProfile -ExecutionPolicy Bypass -File " + data["build_script"].ToString();
                }
            }

            _buildBox = new TextBox();
            _buildBox.BorderStyle = BorderStyle.FixedSingle;
            _buildBox.BackColor = t.Surface2;
            _buildBox.ForeColor = t.Text;
            _buildBox.Location = new Point(pad, y);
            _buildBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            _buildBox.Text = curBuild;
            Controls.Add(_buildBox);
            y += Dpi.Scaled(30);

            var apkLbl = new Label();
            apkLbl.Text = "APK / Mobile Build Command (Optional):";
            apkLbl.ForeColor = t.Muted;
            apkLbl.Location = new Point(pad, y);
            apkLbl.AutoSize = true;
            Controls.Add(apkLbl);
            y += Dpi.Scaled(18);

            _apkBox = new TextBox();
            _apkBox.BorderStyle = BorderStyle.FixedSingle;
            _apkBox.BackColor = t.Surface2;
            _apkBox.ForeColor = t.Text;
            _apkBox.Location = new Point(pad, y);
            _apkBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            _apkBox.Text = curApk;
            Controls.Add(_apkBox);
            y += Dpi.Scaled(30);

            var deployLbl = new Label();
            deployLbl.Text = "Deploy Directory (Optional):";
            deployLbl.ForeColor = t.Muted;
            deployLbl.Location = new Point(pad, y);
            deployLbl.AutoSize = true;
            Controls.Add(deployLbl);
            y += Dpi.Scaled(18);

            _deployDirBox = new TextBox();
            _deployDirBox.BorderStyle = BorderStyle.FixedSingle;
            _deployDirBox.BackColor = t.Surface2;
            _deployDirBox.ForeColor = t.Text;
            _deployDirBox.Location = new Point(pad, y);
            _deployDirBox.Size = new Size(ClientSize.Width - pad * 2 - browseW - Dpi.Scaled(8), Dpi.Scaled(24));
            _deployDirBox.Text = data != null && data.ContainsKey("deploy_dir") ? data["deploy_dir"].ToString() : "";
            Controls.Add(_deployDirBox);

            var browseDeployBtn = new FlatButton();
            browseDeployBtn.Kind = 3;
            browseDeployBtn.Text = "Browse…";
            browseDeployBtn.Location = new Point(_deployDirBox.Right + Dpi.Scaled(8), y - Dpi.Scaled(2));
            browseDeployBtn.Size = new Size(browseW, Dpi.Scaled(28));
            browseDeployBtn.Click += delegate
            {
                using (var fbd = new FolderBrowserDialog())
                {
                    fbd.Description = "Select Deploy Directory";
                    if (Directory.Exists(_deployDirBox.Text)) fbd.SelectedPath = _deployDirBox.Text;
                    if (fbd.ShowDialog(this) == DialogResult.OK)
                        _deployDirBox.Text = fbd.SelectedPath;
                }
            };
            Controls.Add(browseDeployBtn);
            y += Dpi.Scaled(30);

            int halfW = (ClientSize.Width - pad * 2 - Dpi.Scaled(12)) / 2;
            var outLbl = new Label();
            outLbl.Text = "Build Output Dir (rel):";
            outLbl.ForeColor = t.Muted;
            outLbl.Location = new Point(pad, y);
            outLbl.AutoSize = true;
            Controls.Add(outLbl);

            var exeLbl = new Label();
            exeLbl.Text = "Deploy Exe Name:";
            exeLbl.ForeColor = t.Muted;
            exeLbl.Location = new Point(pad + halfW + Dpi.Scaled(12), y);
            exeLbl.AutoSize = true;
            Controls.Add(exeLbl);
            y += Dpi.Scaled(18);

            _buildOutputBox = new TextBox();
            _buildOutputBox.BorderStyle = BorderStyle.FixedSingle;
            _buildOutputBox.BackColor = t.Surface2;
            _buildOutputBox.ForeColor = t.Text;
            _buildOutputBox.Location = new Point(pad, y);
            _buildOutputBox.Size = new Size(halfW, Dpi.Scaled(24));
            _buildOutputBox.Text = data != null && data.ContainsKey("build_output") ? data["build_output"].ToString() : "";
            Controls.Add(_buildOutputBox);

            _deployExeBox = new TextBox();
            _deployExeBox.BorderStyle = BorderStyle.FixedSingle;
            _deployExeBox.BackColor = t.Surface2;
            _deployExeBox.ForeColor = t.Text;
            _deployExeBox.Location = new Point(pad + halfW + Dpi.Scaled(12), y);
            _deployExeBox.Size = new Size(halfW, Dpi.Scaled(24));
            _deployExeBox.Text = data != null && data.ContainsKey("deploy_exe") ? data["deploy_exe"].ToString() : "";
            Controls.Add(_deployExeBox);
            y += Dpi.Scaled(40);

            var saveBtn = new FlatButton();
            saveBtn.Kind = 1;
            saveBtn.Text = "Save Project";
            saveBtn.Size = new Size(Dpi.Scaled(120), Dpi.Scaled(32));
            saveBtn.Location = new Point(ClientSize.Width - pad - saveBtn.Width, y);
            saveBtn.Click += delegate
            {
                if (string.IsNullOrEmpty(ProjName))
                {
                    MessageBox.Show(this, "Project identifier cannot be empty.", "Validation", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                if (string.IsNullOrEmpty(ProjPath))
                {
                    MessageBox.Show(this, "Project path cannot be empty.", "Validation", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                DialogResult = DialogResult.OK;
                Close();
            };
            Controls.Add(saveBtn);

            var cancelBtn = new FlatButton();
            cancelBtn.Kind = 0;
            cancelBtn.Text = "Cancel";
            cancelBtn.Size = new Size(Dpi.Scaled(80), Dpi.Scaled(32));
            cancelBtn.Location = new Point(saveBtn.Left - cancelBtn.Width - Dpi.Scaled(8), y);
            cancelBtn.Click += delegate { DialogResult = DialogResult.Cancel; Close(); };
            Controls.Add(cancelBtn);

            ClientSize = new Size(ClientSize.Width, y + saveBtn.Height + pad);
        }
    }

    internal class AppEditDialog : StyledForm
    {
        public string AppName { get { return _nameBox.Text.Trim(); } }
        public string TargetPath { get { return _targetBox.Text.Trim(); } }
        public string Args { get { return _argsBox.Text.Trim(); } }

        private TextBox _nameBox;
        private TextBox _targetBox;
        private TextBox _argsBox;

        public AppEditDialog(string name = "", Dictionary<string, object> data = null, bool isNew = true)
        {
            Text = isNew ? "Add App Shortcut" : "Edit App Shortcut";
            ClientSize = new Size(Dpi.Scaled(500), Dpi.Scaled(280));

            var t = MainForm.T;
            int pad = Dpi.Scaled(20);
            int y = Dpi.Scaled(16);

            var titleLbl = new Label();
            titleLbl.Text = isNew ? "New App Shortcut" : "Edit App: " + name;
            titleLbl.Font = new Font("Segoe UI Semibold", 12f);
            titleLbl.ForeColor = t.Text;
            titleLbl.Location = new Point(pad, y);
            titleLbl.AutoSize = true;
            Controls.Add(titleLbl);
            y += Dpi.Scaled(32);

            var nameLbl = new Label();
            nameLbl.Text = "App Name / Identifier:";
            nameLbl.ForeColor = t.Muted;
            nameLbl.Location = new Point(pad, y);
            nameLbl.AutoSize = true;
            Controls.Add(nameLbl);
            y += Dpi.Scaled(18);

            _nameBox = new TextBox();
            _nameBox.BorderStyle = BorderStyle.FixedSingle;
            _nameBox.BackColor = t.Surface2;
            _nameBox.ForeColor = t.Text;
            _nameBox.Location = new Point(pad, y);
            _nameBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            _nameBox.Text = name;
            _nameBox.ReadOnly = !isNew;
            Controls.Add(_nameBox);
            y += Dpi.Scaled(30);

            var targetLbl = new Label();
            targetLbl.Text = "Target Executable or Shortcut Path:";
            targetLbl.ForeColor = t.Muted;
            targetLbl.Location = new Point(pad, y);
            targetLbl.AutoSize = true;
            Controls.Add(targetLbl);
            y += Dpi.Scaled(18);

            int browseW = Dpi.Scaled(80);
            _targetBox = new TextBox();
            _targetBox.BorderStyle = BorderStyle.FixedSingle;
            _targetBox.BackColor = t.Surface2;
            _targetBox.ForeColor = t.Text;
            _targetBox.Location = new Point(pad, y);
            _targetBox.Size = new Size(ClientSize.Width - pad * 2 - browseW - Dpi.Scaled(8), Dpi.Scaled(24));
            _targetBox.Text = data != null && data.ContainsKey("target") ? data["target"].ToString() : "";
            Controls.Add(_targetBox);

            var browseBtn = new FlatButton();
            browseBtn.Kind = 3;
            browseBtn.Text = "Browse…";
            browseBtn.Location = new Point(_targetBox.Right + Dpi.Scaled(8), y - Dpi.Scaled(2));
            browseBtn.Size = new Size(browseW, Dpi.Scaled(28));
            browseBtn.Click += delegate
            {
                using (var ofd = new OpenFileDialog())
                {
                    ofd.Title = "Select Target Executable or Shortcut";
                    ofd.Filter = "Executables & Shortcuts (*.exe;*.lnk;*.bat;*.cmd;*.ps1)|*.exe;*.lnk;*.bat;*.cmd;*.ps1|All files (*.*)|*.*";
                    if (ofd.ShowDialog(this) == DialogResult.OK)
                        _targetBox.Text = ofd.FileName;
                }
            };
            Controls.Add(browseBtn);
            y += Dpi.Scaled(30);

            var argsLbl = new Label();
            argsLbl.Text = "Arguments (Optional, space-separated):";
            argsLbl.ForeColor = t.Muted;
            argsLbl.Location = new Point(pad, y);
            argsLbl.AutoSize = true;
            Controls.Add(argsLbl);
            y += Dpi.Scaled(18);

            _argsBox = new TextBox();
            _argsBox.BorderStyle = BorderStyle.FixedSingle;
            _argsBox.BackColor = t.Surface2;
            _argsBox.ForeColor = t.Text;
            _argsBox.Location = new Point(pad, y);
            _argsBox.Size = new Size(ClientSize.Width - pad * 2, Dpi.Scaled(24));
            if (data != null && data.ContainsKey("args"))
            {
                var al = data["args"] as System.Collections.IEnumerable;
                if (al != null)
                {
                    var sl = new List<string>();
                    foreach (var a in al) if (a != null) sl.Add(a.ToString());
                    _argsBox.Text = string.Join(" ", sl.ToArray());
                }
            }
            Controls.Add(_argsBox);
            y += Dpi.Scaled(40);

            var saveBtn = new FlatButton();
            saveBtn.Kind = 1;
            saveBtn.Text = "Save";
            saveBtn.Size = new Size(Dpi.Scaled(90), Dpi.Scaled(32));
            saveBtn.Location = new Point(ClientSize.Width - pad - saveBtn.Width, y);
            saveBtn.Click += delegate
            {
                if (string.IsNullOrEmpty(AppName))
                {
                    MessageBox.Show(this, "App name cannot be empty.", "Validation", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                if (string.IsNullOrEmpty(TargetPath))
                {
                    MessageBox.Show(this, "Target path cannot be empty.", "Validation", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                DialogResult = DialogResult.OK;
                Close();
            };
            Controls.Add(saveBtn);

            var cancelBtn = new FlatButton();
            cancelBtn.Kind = 0;
            cancelBtn.Text = "Cancel";
            cancelBtn.Size = new Size(Dpi.Scaled(80), Dpi.Scaled(32));
            cancelBtn.Location = new Point(saveBtn.Left - cancelBtn.Width - Dpi.Scaled(8), y);
            cancelBtn.Click += delegate { DialogResult = DialogResult.Cancel; Close(); };
            Controls.Add(cancelBtn);

            ClientSize = new Size(ClientSize.Width, y + saveBtn.Height + pad);
        }
    }

    public static class Program
    {
        [STAThread]
        public static void Main(string[] args)
        {
            try { Native.SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var g = Graphics.FromHwnd(IntPtr.Zero))
            {
                Dpi.Init(g);
            }
            if (args != null && args.Length > 1 && args[0] == "--screenshot")
            {
                try
                {
                    MainForm sf = new MainForm();
                    if (args.Length > 2)
                    {
                        int tab;
                        if (int.TryParse(args[2], out tab)) sf.PreselectTab(tab);
                    }
                    sf.Show();
                    for (int i = 0; i < 25; i++)
                    {
                        Application.DoEvents();
                        Thread.Sleep(100);
                    }
                    using (Bitmap bmp = new Bitmap(sf.Width, sf.Height))
                    {
                        sf.DrawToBitmap(bmp, new Rectangle(0, 0, sf.Width, sf.Height));
                        string outPath = Path.GetFullPath(args[1]);
                        string dir = Path.GetDirectoryName(outPath);
                        if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir)) Directory.CreateDirectory(dir);
                        bmp.Save(outPath, System.Drawing.Imaging.ImageFormat.Png);
                        Console.WriteLine("Saved screenshot to " + outPath);
                    }
                    sf.Close();
                }
                catch (Exception ex)
                {
                    Console.WriteLine("[screenshot-error] " + ex);
                }
                return;
            }
            MainForm form = new MainForm();
            if (args != null && args.Length > 0)
            {
                int idx;
                if (int.TryParse(args[0], out idx)) form.PreselectTab(idx);
            }
            // Single instance: a second normal launch just restores the running
            // window. The --screenshot tooling path above stays exempt.
            bool createdNew;
            using (var mutex = new Mutex(true, "Local\\HubGui.SingleInstance", out createdNew))
            {
                if (!createdNew)
                {
                    try
                    {
                        EventWaitHandle existing;
                        if (EventWaitHandle.TryOpenExisting("Local\\HubGui.Activate", out existing))
                        {
                            existing.Set();
                            existing.Dispose();
                        }
                    }
                    catch { }
                    return;
                }
                var activate = new EventWaitHandle(false, EventResetMode.AutoReset, "Local\\HubGui.Activate");
                ThreadPool.RegisterWaitForSingleObject(activate,
                    delegate
                    {
                        try
                        {
                            form.BeginInvoke((MethodInvoker)delegate { form.RestoreFromTray(); });
                        }
                        catch { }
                    },
                    null, -1, false);
                Application.Run(form);
                activate.Dispose();
            }
        }
    }
}
