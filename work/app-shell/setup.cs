// FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
//
// First start without a disc image: the player picks their own FTB2 ISO (US, UCUS-98645).
// app\isotools\isosetup.py checks it (disc id, the game program's fingerprint), copies it to
// data\iso\FTB2.iso and patches only that private copy. The player's own file is only read.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

sealed class SetupForm : Form
{
    readonly Label status = new Label();
    readonly ProgressBar bar = new ProgressBar();
    readonly Button pick = new Button();
    readonly Button cancel = new Button();
    volatile bool busy;

    public static bool Ask() { return Ask(null); }

    public static bool Ask(IWin32Window owner)
    {
        using (SetupForm f = new SetupForm())
            return (owner == null ? f.ShowDialog() : f.ShowDialog(owner)) == DialogResult.OK && Shell.HaveDisc();
    }

    static Button Styled(Button b, string text, bool primary)
    {
        b.Text = text;
        b.FlatStyle = FlatStyle.Flat;
        b.FlatAppearance.BorderColor = Palette.KhakiDim;
        b.BackColor = primary ? Palette.Olive : Color.FromArgb(20, 24, 20);
        b.ForeColor = Palette.Khaki;
        b.Font = new Font("Segoe UI", 10f, FontStyle.Bold);
        b.Size = new Size(170, 38);
        return b;
    }

    SetupForm()
    {
        Text = Shell.Title + " - your game disc";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        TopMost = true;
        ClientSize = new Size(620, 330);
        BackColor = Color.FromArgb(12, 15, 13);
        ForeColor = Palette.Khaki;
        Font = new Font("Segoe UI", 10f);

        Label head = new Label();
        head.Text = "BRING YOUR OWN DISC";
        head.Font = new Font("Segoe UI", 16f, FontStyle.Bold);
        head.ForeColor = Palette.Amber;
        head.SetBounds(28, 22, 560, 34);

        Label body = new Label();
        body.Text = "Choose your own copy of SOCOM U.S. Navy SEALs Fireteam Bravo 2 for PSP as an ISO file "
                  + "(US release, UCUS-98645).\n\nIt is checked, then copied into this app's data folder, and only that "
                  + "private copy is patched for bot play. Your file is never changed. The copy needs about 1 GB of free space.";
        body.SetBounds(28, 64, 564, 120);

        status.Text = "No disc chosen yet.";
        status.ForeColor = Palette.KhakiDim;
        status.SetBounds(28, 190, 564, 40);

        bar.SetBounds(28, 232, 564, 14);
        bar.Maximum = 100;

        Styled(pick, "Choose ISO...", true).Location = new Point(28, 270);
        Styled(cancel, "Quit", false).Location = new Point(422, 270);
        pick.Click += delegate { Choose(); };
        cancel.Click += delegate { if (!busy) { DialogResult = DialogResult.Cancel; Close(); } };
        Controls.AddRange(new Control[] { head, body, status, bar, pick, cancel });
        try { Icon = Icon.ExtractAssociatedIcon(System.Reflection.Assembly.GetExecutingAssembly().Location); } catch (Exception) { }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (busy) e.Cancel = true;
        base.OnFormClosing(e);
    }

    void Choose()
    {
        string src;
        using (OpenFileDialog d = new OpenFileDialog())
        {
            d.Title = "Your SOCOM FTB2 ISO (UCUS-98645)";
            d.Filter = "PSP disc image (*.iso)|*.iso|All files (*.*)|*.*";
            d.CheckFileExists = true;
            if (d.ShowDialog(this) != DialogResult.OK) return;
            src = d.FileName;
        }
        busy = true;
        pick.Enabled = cancel.Enabled = false;
        bar.Value = 0;
        status.ForeColor = Palette.Khaki;
        status.Text = "Checking " + Path.GetFileName(src) + " ...";
        Shell.Log("disc setup from a chosen file");
        Thread t = new Thread(delegate () { Run(src); });
        t.IsBackground = true;
        t.Start();
    }

    void Ui(MethodInvoker m) { try { BeginInvoke(m); } catch (Exception) { } }

    public static string QuoteArg(string arg)
    {
        if (arg == null) return "\"\"";
        if (arg.Length > 0 && arg.IndexOfAny(new char[] { ' ', '\t', '\n', '\v', '"' }) < 0) return arg;
        StringBuilder sb = new StringBuilder();
        sb.Append('"');
        int slashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { slashes++; }
            else if (c == '"') { sb.Append('\\', slashes * 2 + 1).Append('"'); slashes = 0; }
            else { sb.Append('\\', slashes).Append(c); slashes = 0; }
        }
        sb.Append('\\', slashes * 2).Append('"');
        return sb.ToString();
    }

    void Run(string src)
    {
        string result = null;
        bool ok = false;
        try
        {
            string tool = Path.Combine(Shell.AppDir, "isotools", "isosetup.pyc");
            if (!File.Exists(tool)) tool = Path.Combine(Shell.AppDir, "isotools", "isosetup.py");
            string dstIso = Path.Combine(Shell.Data, "iso", "FTB2.iso");
            ProcessStartInfo info = new ProcessStartInfo(Path.Combine(Shell.Data, "runtime", "python.exe"),
                "-I -B " + QuoteArg(tool) + " " + QuoteArg(src) + " " + QuoteArg(dstIso));
            info.WorkingDirectory = Shell.Data;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            using (Process p = Process.Start(info))
            {
                string err = "";
                Thread drain = new Thread(delegate () { err = p.StandardError.ReadToEnd(); });
                drain.IsBackground = true;
                drain.Start();
                string line;
                while ((line = p.StandardOutput.ReadLine()) != null)
                {
                    string l = line.Trim();
                    if (l.StartsWith("PROGRESS "))
                    {
                        int v;
                        if (int.TryParse(l.Substring(9), out v)) Ui(delegate { bar.Value = Math.Max(0, Math.Min(100, v)); });
                    }
                    else if (l.StartsWith("STEP ")) { string s = l.Substring(5); Ui(delegate { status.Text = s; }); }
                    else if (l.StartsWith("OK")) { ok = true; result = l.Length > 3 ? l.Substring(3) : "Ready."; }
                    else if (l.StartsWith("FAIL ")) result = l.Substring(5);
                }
                p.WaitForExit();
                drain.Join(5000);
                if (p.ExitCode != 0) ok = false;
                if (!ok && result == null) result = "The check stopped unexpectedly. " + err.Trim();
            }
        }
        catch (Exception e) { result = e.Message; }
        Shell.Log("disc setup: " + (ok ? "OK " : "FAIL ") + result);
        Ui(delegate
        {
            busy = false;
            if (ok)
            {
                bar.Value = 100;
                status.Text = result;
                DialogResult = DialogResult.OK;
                Close();
            }
            else
            {
                status.ForeColor = Palette.Amber;
                status.Text = result;
                pick.Enabled = cancel.Enabled = true;
            }
        });
    }
}
