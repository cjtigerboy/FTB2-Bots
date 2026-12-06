// FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
//
// While the game runs: the crash guard, the report key and, before it starts, the log trim.
//
// Crash guard: the app's own PPSSPP (never any other) is watched once a second. If its window
// stops answering for 20 s in a row it is closed; if it ends with a crash code it is noted. In
// both cases, and when the launcher itself ends with an error after a session that ran for more
// than 90 s, the launcher is started again: the game comes back on its own and the player hosts
// again. At most 3 restarts per start of the app; a normal quit (PPSSPP closed by the player,
// exit code 0) ends everything as before.
//
// Report key: F9 anywhere while the game runs writes one line to data\logs\marks.jsonl: time,
// session folder, the map the room was last seen on and the player's last position from the
// position readout (logs\plugin\own-*.jsonl), and plays a short sound. For map reports.
//
// Log trim: only the app's own generated logs (data\logs\session-*, selftest-*), never saves,
// the memory stick, the position readout or settings.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Media;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

static class LogTrim
{
    const long CapBytes = 500L << 20;          // session folders together
    const int KeepSessions = 2;                // the newest ones are never touched here

    static long Size(DirectoryInfo d)
    {
        long n = 0;
        try { foreach (FileInfo f in d.EnumerateFiles("*", SearchOption.AllDirectories)) n += f.Length; } catch (Exception) { }
        return n;
    }

    public static void Run()
    {
        try
        {
            // the launcher's own pruning keeps 10 sessions (3 with bot logs) by default: 4 and 2 in the app
            Dictionary<string, object> d = AppSettings.Load();
            bool changed = false;
            if (AppSettings.Num(d, "keep_logs", 10) == 10) { d["keep_logs"] = 4; changed = true; }
            if (AppSettings.Num(d, "keep_bot_logs", 3) == 3) { d["keep_bot_logs"] = 2; changed = true; }
            if (changed && File.Exists(AppSettings.File)) AppSettings.Save(d);

            DirectoryInfo logs = new DirectoryInfo(Path.Combine(Shell.Data, "logs"));
            if (!logs.Exists) return;
            List<DirectoryInfo> tests = logs.GetDirectories("selftest-*").OrderBy(x => x.Name).ToList();
            for (int i = 0; i < tests.Count - 2; i++) Remove(tests[i]);
            List<DirectoryInfo> runs = logs.GetDirectories("session-*").OrderBy(x => x.Name).ToList();
            long total = 0;
            Dictionary<string, long> sizes = new Dictionary<string, long>();
            foreach (DirectoryInfo r in runs) { sizes[r.FullName] = Size(r); total += sizes[r.FullName]; }
            long before = total;
            // older sessions first lose their per-bot logs (the bulk), then go entirely
            for (int i = 0; i < runs.Count - KeepSessions && total > CapBytes; i++)
                foreach (FileInfo f in runs[i].GetFiles("bot-*.jsonl*", SearchOption.AllDirectories))
                {
                    try { total -= f.Length; f.Delete(); } catch (Exception) { }
                }
            for (int i = 0; i < runs.Count - KeepSessions && total > CapBytes; i++)
            {
                total -= Size(runs[i]);
                Remove(runs[i]);
            }
            if (before != total)
                Shell.Log(string.Format("log trim: sessions {0:0} MB -> {1:0} MB", before / 1048576.0, total / 1048576.0));
        }
        catch (Exception e) { Shell.Log("log trim: " + e.Message); }
    }

    static void Remove(DirectoryInfo d)
    {
        try { d.Delete(true); } catch (Exception) { }
    }
}

sealed class GuardContext : ApplicationContext
{
    const int MaxRestarts = 3;
    const int HangSeconds = 20;

    readonly string pass;
    readonly Timer timer = new Timer();
    readonly HotkeyWindow hotkey;
    Process launcher;
    Process game;
    DateTime started;
    int hung, restarts;
    bool killedHung;
    public int ExitCode;

    public GuardContext(Process first, string passArgs)
    {
        pass = passArgs;
        launcher = first;
        started = DateTime.Now;
        hotkey = new HotkeyWindow(Marks.Mark);
        timer.Interval = 1000;
        timer.Tick += delegate { Tick(); };
        timer.Start();
    }

    void Tick()
    {
        try
        {
            if (game == null || game.HasExited)
            {
                Process found = Windows.GameProcess(Shell.Data);
                if (found != null) { if (game != null) game.Dispose(); game = found; hung = 0; }
            }
            if (game != null && !game.HasExited)
            {
                IntPtr w = game.MainWindowHandle;
                hung = w != IntPtr.Zero && Windows.Hung(w) ? hung + 1 : 0;
                if (hung >= HangSeconds && restarts < MaxRestarts)
                {
                    Shell.Log("crash guard: the game stopped answering for " + hung + " s; closing it");
                    killedHung = true;
                    try { game.Kill(); } catch (Exception e) { Shell.Log("crash guard: " + e.Message); }
                    hung = 0;
                }
            }
            if (!launcher.HasExited) return;
            launcher.WaitForExit();
            int code = launcher.ExitCode;
            int gameCode = 0;
            try { if (game != null && game.HasExited) gameCode = game.ExitCode; } catch (Exception) { }
            double ran = (DateTime.Now - started).TotalSeconds;
            bool crashed = killedHung || (gameCode != 0 && ran > 30) || (code != 0 && ran > 90);
            Shell.Log(string.Format("session ended: launcher {0}, game {1}, {2:0} s{3}", code, gameCode, ran,
                                    crashed ? ", crash" : ""));
            if (crashed && restarts < MaxRestarts)
            {
                restarts++;
                killedHung = false;
                if (game != null) { game.Dispose(); game = null; }
                Shell.Log("crash guard: restart " + restarts + " of " + MaxRestarts);
                launcher = Shell.StartLauncher(pass, false);
                started = DateTime.Now;
                return;
            }
            ExitCode = code;
            ExitThread();
        }
        catch (Exception e)
        {
            Shell.Log("guard: " + e.Message);
        }
    }

    protected override void ExitThreadCore()
    {
        timer.Stop();
        hotkey.Dispose();
        base.ExitThreadCore();
    }
}

sealed class HotkeyWindow : NativeWindow, IDisposable
{
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h, int id, uint mods, uint vk);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h, int id);
    const int WM_HOTKEY = 0x0312, Id = 0x4F31;
    const uint VK_F9 = 0x78, MOD_NOREPEAT = 0x4000;
    readonly Action onPress;
    readonly bool ok;

    public HotkeyWindow(Action press)
    {
        onPress = press;
        CreateParams cp = new CreateParams();
        cp.Parent = new IntPtr(-3);          // message-only window
        CreateHandle(cp);
        try { ok = RegisterHotKey(Handle, Id, MOD_NOREPEAT, VK_F9); } catch (Exception) { ok = false; }
        Shell.Log(ok ? "report key: F9" : "report key: F9 is taken by another program");
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WM_HOTKEY && m.WParam.ToInt32() == Id) { try { onPress(); } catch (Exception) { } }
        base.WndProc(ref m);
    }

    public void Dispose()
    {
        try { if (ok) UnregisterHotKey(Handle, Id); } catch (Exception) { }
        DestroyHandle();
    }
}

static class Marks
{
    static string LastLine(FileInfo f)
    {
        using (FileStream s = new FileStream(f.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
        {
            long len = s.Length;
            int take = (int)Math.Min(len, 8192);
            s.Seek(len - take, SeekOrigin.Begin);
            byte[] buf = new byte[take];
            int n = s.Read(buf, 0, take);
            string[] lines = Encoding.UTF8.GetString(buf, 0, n).Split('\n');
            for (int i = lines.Length - 1; i >= 0; i--)
                if (lines[i].Trim().Length > 0) return lines[i].Trim();
        }
        return null;
    }

    static FileInfo Newest(DirectoryInfo d, string pattern)
    {
        if (!d.Exists) return null;
        return d.GetFiles(pattern).OrderByDescending(f => f.LastWriteTimeUtc).FirstOrDefault();
    }

    static string Esc(string s)
    {
        return s == null ? "null" : "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    }

    static string LastMap(DirectoryInfo session)
    {
        FileInfo log = session == null ? null : new FileInfo(Path.Combine(session.FullName, "session.log"));
        if (log == null || !log.Exists) return null;
        string found = null;
        using (FileStream s = new FileStream(log.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
        using (StreamReader r = new StreamReader(s))
        {
            string line;
            while ((line = r.ReadLine()) != null)
            {
                int at = line.IndexOf("Game is ", StringComparison.Ordinal);
                if (at >= 0) found = line.Substring(at + 8).Trim().TrimEnd('"', ')', ',');
            }
        }
        return found;
    }

    public static void Mark()
    {
        DirectoryInfo logs = new DirectoryInfo(Path.Combine(Shell.Data, "logs"));
        DirectoryInfo session = logs.Exists ? logs.GetDirectories("session-*").OrderBy(x => x.Name).LastOrDefault() : null;
        string pos = null;
        try
        {
            FileInfo own = Newest(new DirectoryInfo(Path.Combine(logs.FullName, "plugin")), "own-*.jsonl");
            if (own != null && (DateTime.UtcNow - own.LastWriteTimeUtc).TotalSeconds < 120) pos = LastLine(own);
        }
        catch (Exception) { }
        string map = null;
        try { map = LastMap(session); } catch (Exception) { }
        double unix = (DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
        string line = string.Format(System.Globalization.CultureInfo.InvariantCulture,
            "{{\"t\": {0:0.0}, \"local\": {1}, \"session\": {2}, \"map\": {3}, \"own\": {4}}}",
            unix, Esc(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")), Esc(session == null ? null : session.Name), Esc(map),
            pos != null && pos.StartsWith("{") ? pos : "null");
        Directory.CreateDirectory(logs.FullName);
        File.AppendAllText(Path.Combine(logs.FullName, "marks.jsonl"), line + "\n", new UTF8Encoding(false));
        Shell.Log("report mark" + (map != null ? " on " + map : "") + (pos != null ? " with position" : ""));
        try { SystemSounds.Asterisk.Play(); } catch (Exception) { }
    }
}
