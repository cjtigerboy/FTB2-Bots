// FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
// https://github.com/cjtigerboy/FTB2-Bots
//
// FTB2 Bots.exe: the Windows entry point for the portable app.
//
//   FTB2 Bots.exe              disc check (first run), then the game with bots
//   FTB2 Bots.exe --settings   open the app settings window and exit
//   FTB2 Bots.exe --selftest   run the bot self-test (no game), print and return its result
//   FTB2 Bots.exe --mark       write a map-report bookmark to data\logs\marks.jsonl
//
// Layout beside the exe: data\app\ (bot code), data\runtime\ (Python), data\ppsspp\
// (PPSSPP, unmodified, GPL-2.0+), data\iso\ (user's own disc copy), data\logs\, data\settings.json.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

static class Shell
{
    public const string Title = "FTB2 Bots";
    public static string Root, Data;
    static StreamWriter log;

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    public static void Log(string text)
    {
        try
        {
            if (log == null)
            {
                Directory.CreateDirectory(Path.Combine(Data, "logs"));
                log = new StreamWriter(Path.Combine(Data, "logs", "shell.log"), true, Encoding.UTF8);
                log.AutoFlush = true;
            }
            log.WriteLine(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + "  " + text);
        }
        catch (Exception) { }
    }

    public static void Fail(string text)
    {
        Log("FAIL " + text);
        MessageBox.Show(text, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    [STAThread]
    static int Main(string[] args)
    {
        Root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        Data = Path.Combine(Root, "data");
        bool selftest = Array.IndexOf(args, "--selftest") >= 0;
        bool settings = Array.IndexOf(args, "--settings") >= 0;
        StringBuilder pass = new StringBuilder();
        foreach (string a in args)
            if (a != "--no-intro" && a != "--settings")
                pass.Append(' ').Append(SetupForm.QuoteArg(a));

        try { SetProcessDPIAware(); } catch (Exception) { }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        if (!File.Exists(Path.Combine(Data, "runtime", "pythonw.exe")) || !Directory.Exists(AppDir))
        {
            MessageBox.Show("The data folder is missing or incomplete. Keep \"" + Title + ".exe\" next to its data folder (copy the whole folder, not just the exe).",
                            Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
        if (Array.IndexOf(args, "--mark") >= 0)                         // same as F9 in game (tests, scripts)
        {
            Marks.Mark();
            return 0;
        }
        if (settings)
        {
            SettingsForm.Open(null);
            return 0;
        }
        bool first;
        using (Mutex one = new Mutex(true, "Local\\FTB2BotsShell", out first))
        {
            if (!first)
            {
                Log("second start ignored: already running");
                return 0;
            }
            Log("start " + Version() + (selftest ? " selftest" : ""));
            if (!selftest) { LogTrim.Run(); AppSettings.EnsurePreset(); }
            int code = RunGame(pass.ToString(), selftest);
            Log("end, code " + code);
            return code;
        }
    }

    public static string Version()
    {
        object[] v = Assembly.GetExecutingAssembly().GetCustomAttributes(typeof(AssemblyInformationalVersionAttribute), false);
        return v.Length > 0 ? ((AssemblyInformationalVersionAttribute)v[0]).InformationalVersion : "dev";
    }

    public static string AppDir { get { return Path.Combine(Data, "app"); } }

    // ---- the disc image ------------------------------------------------------------------

    public static bool HaveDisc()
    {
        string dir = Path.Combine(Data, "iso");
        return Directory.Exists(dir) && (Directory.GetFiles(dir, "*.iso").Length > 0 || Directory.GetFiles(dir, "*.cso").Length > 0);
    }

    // ---- the game ------------------------------------------------------------------------

    public static Process StartLauncher(string pass, bool console)
    {
        ProcessStartInfo info = new ProcessStartInfo(Path.Combine(Data, "runtime", console ? "python.exe" : "pythonw.exe"),
                                                     "-I -B -m ftb2bots" + pass);
        info.WorkingDirectory = Data;
        info.UseShellExecute = false;
        if (console)
        {
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            info.CreateNoWindow = true;
        }
        Log("launcher:" + (pass.Length > 0 ? pass : " (no arguments)"));
        return Process.Start(info);
    }

    static int RunGame(string pass, bool selftest)
    {
        if (!selftest && !HaveDisc() && !SetupForm.Ask()) return 1;
        Process p = StartLauncher(pass, selftest);
        if (selftest)
        {
            string err = "";
            Thread drain = new Thread(delegate () { err = p.StandardError.ReadToEnd(); });
            drain.IsBackground = true;
            drain.Start();
            string output = p.StandardOutput.ReadToEnd();
            p.WaitForExit();
            drain.Join(5000);
            output += err;
            Log("selftest: " + output.Trim());
            Console.WriteLine(output.Trim());
            AttachedConsole.Write(output.Trim());
            return p.ExitCode;
        }
        return Guard(p, pass);
    }

    // While the game runs: crash guard and report key (guard.cs).
    static int Guard(Process launcher, string pass)
    {
        using (GuardContext g = new GuardContext(launcher, pass))
        {
            Application.Run(g);
            return g.ExitCode;
        }
    }
}

// Lets "FTB2 Bots.exe --selftest" print into the console it was started from (it is a window app).
static class AttachedConsole
{
    [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);
    public static void Write(string text)
    {
        try { if (AttachConsole(-1)) Console.Out.WriteLine(Environment.NewLine + text); } catch (Exception) { }
    }
}

static class Windows
{
    [DllImport("user32.dll")] static extern bool IsHungAppWindow(IntPtr h);

    public static bool Hung(IntPtr w) { return IsHungAppWindow(w); }

    // The PPSSPP that lives in our data folder, or null.
    public static Process GameProcess(string data)
    {
        string want = Path.GetFullPath(Path.Combine(data, "ppsspp")) + Path.DirectorySeparatorChar;
        foreach (Process p in Process.GetProcessesByName("PPSSPPWindows64"))
        {
            try
            {
                if (p.MainModule.FileName.StartsWith(want, StringComparison.OrdinalIgnoreCase)) return p;
            }
            catch (Exception) { }
            p.Dispose();
        }
        return null;
    }
}
