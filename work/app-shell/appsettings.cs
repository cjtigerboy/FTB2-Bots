// FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
//
// The app's settings window (open via "FTB2 Bots.exe --settings"): bots in the room, seats left
// open, graphics, full screen, controller layout. It edits data\settings.json, the file the
// launcher reads (keys it does not know are ignored there), and keeps every other key as it is.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

static class Palette
{
    public static readonly Color White = Color.FromArgb(242, 242, 242);
    public static readonly Color Grey = Color.FromArgb(150, 150, 150);
    public static readonly Color Khaki = Color.FromArgb(230, 230, 230);
    public static readonly Color KhakiDim = Color.FromArgb(130, 130, 130);
    public static readonly Color Olive = Color.FromArgb(40, 40, 40);
    public static readonly Color Amber = Color.FromArgb(255, 255, 255);
}

static class AppSettings
{
    public static string File { get { return Path.Combine(Shell.Data, "settings.json"); } }

    public static Dictionary<string, object> Load()
    {
        try
        {
            if (System.IO.File.Exists(File))
            {
                object o = new JavaScriptSerializer().DeserializeObject(System.IO.File.ReadAllText(File).TrimStart('﻿'));
                Dictionary<string, object> d = o as Dictionary<string, object>;
                if (d != null) return d;
            }
        }
        catch (Exception e) { Shell.Log("settings.json unreadable: " + e.Message); }
        return new Dictionary<string, object>();
    }

    public static void Save(Dictionary<string, object> d)
    {
        string json = new JavaScriptSerializer().Serialize(d);
        // one key per line, readable in Notepad
        StringBuilder b = new StringBuilder();
        int depth = 0;
        bool inStr = false;
        for (int i = 0; i < json.Length; i++)
        {
            char c = json[i];
            if (c == '"' && (i == 0 || json[i - 1] != '\\')) inStr = !inStr;
            if (inStr) { b.Append(c); continue; }
            if (c == '{') { depth++; b.Append("{\r\n ").Append(new string(' ', depth - 1)); }
            else if (c == '}') { depth--; b.Append("\r\n").Append(new string(' ', depth)).Append('}'); }
            else if (c == ',') b.Append(",\r\n ").Append(new string(' ', depth - 1));
            else if (c == ':') b.Append(": ");
            else b.Append(c);
        }
        string tmp = File + ".tmp";
        System.IO.File.WriteAllText(tmp, b.ToString() + "\r\n", new UTF8Encoding(false));
        if (System.IO.File.Exists(File)) System.IO.File.Delete(File);
        System.IO.File.Move(tmp, File);
    }

    public static double Num(Dictionary<string, object> d, string key, double dflt)
    {
        object v;
        if (!d.TryGetValue(key, out v) || v == null) return dflt;
        try { return Convert.ToDouble(v, System.Globalization.CultureInfo.InvariantCulture); } catch (Exception) { return dflt; }
    }

    public static bool Flag(Dictionary<string, object> d, string key, bool dflt)
    {
        object v;
        if (!d.TryGetValue(key, out v) || !(v is bool)) return dflt;
        return (bool)v;
    }

    public static string Str(Dictionary<string, object> d, string key, string dflt)
    {
        object v;
        return d.TryGetValue(key, out v) && v is string ? (string)v : dflt;
    }

    // ---- controller preset ----------------------------------------------------------------

    public static string Controls
    {
        get { return Path.Combine(Shell.Data, "ppsspp", "memstick", "PSP", "SYSTEM", "controls.ini"); }
    }

    const string Marker = "FTB2 Bots controller preset";

    static byte[] Preset()
    {
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("controls-psp.ini"))
        {
            if (s == null) throw new IOException("preset missing from the app");
            MemoryStream m = new MemoryStream();
            s.CopyTo(m);
            return m.ToArray();
        }
    }

    static bool IsPreset(string path)
    {
        try { return System.IO.File.Exists(path) && System.IO.File.ReadAllText(path).Contains(Marker); }
        catch (Exception) { return false; }
    }

    // Puts the PSP layout in place; the player's own mapping is kept as controls.ini.mine (once).
    // An older preset of ours is simply replaced.
    public static void ApplyPreset()
    {
        byte[] data = Preset();
        Directory.CreateDirectory(Path.GetDirectoryName(Controls));
        string mine = Controls + ".mine";
        if (System.IO.File.Exists(Controls) && !System.IO.File.Exists(mine) && !IsPreset(Controls)) System.IO.File.Copy(Controls, mine);
        System.IO.File.WriteAllBytes(Controls, data);
        Shell.Log("controller preset applied (PSP layout)");
    }

    // ours: the app put the preset in place (PPSSPP may have rewritten it since, without our marker)
    public static bool RestoreMine(bool ours)
    {
        string mine = Controls + ".mine";
        if (!System.IO.File.Exists(mine))
        {
            if ((ours || IsPreset(Controls)) && System.IO.File.Exists(Controls)) System.IO.File.Delete(Controls);  // no own mapping: the launcher copies the player's again
            return false;
        }
        System.IO.File.Copy(mine, Controls, true);
        System.IO.File.Delete(mine);
        Shell.Log("own controller mapping restored");
        return true;
    }

    public static bool PresetOn() { return System.IO.File.Exists(Controls + ".mine") || IsPreset(Controls); }

    // Which preset was put in place last (settings key pad_preset_applied). Raised when the preset
    // changes, so it is written again once; otherwise the file is left alone, and remapping in
    // PPSSPP (which rewrites controls.ini) sticks.
    const int PresetVersion = 2;                      // 2 = FTB477 PSP layout

    // At every start: the PSP layout unless the player picked their own mapping (pad_preset false).
    public static void EnsurePreset()
    {
        try
        {
            Dictionary<string, object> d = Load();
            bool want = Flag(d, "pad_preset", true);
            int applied = (int)Num(d, "pad_preset_applied", 0);
            if (want && applied != PresetVersion)
            {
                ApplyPreset();
                d["pad_preset_applied"] = PresetVersion;
                if (System.IO.File.Exists(File)) Save(d);          // the launcher writes the file first; never start it here
            }
            else if (!want && (applied != 0 || PresetOn()))
            {
                RestoreMine(applied != 0);
                d.Remove("pad_preset_applied");
                if (System.IO.File.Exists(File)) Save(d);
            }
        }
        catch (Exception e) { Shell.Log("controller preset: " + e.Message); }
    }
}

sealed class SettingsForm : Form
{
    readonly ComboBox bots = new ComboBox(), seats = new ComboBox(), graphics = new ComboBox(),
                      pad = new ComboBox();
    readonly CheckBox full = new CheckBox();
    readonly Dictionary<string, object> d = AppSettings.Load();

    public static void Open(IWin32Window owner)
    {
        using (SettingsForm f = new SettingsForm()) f.ShowDialog(owner);
    }

    Label Row(string text, int y)
    {
        Label l = new Label();
        l.Text = text;
        l.ForeColor = Palette.KhakiDim;
        l.SetBounds(28, y + 4, 200, 26);
        Controls.Add(l);
        return l;
    }

    void Box(ComboBox c, int y, object[] items, int index)
    {
        c.DropDownStyle = ComboBoxStyle.DropDownList;
        c.FlatStyle = FlatStyle.Flat;
        c.BackColor = Color.FromArgb(24, 24, 24);
        c.ForeColor = Palette.White;
        c.Items.AddRange(items);
        c.SelectedIndex = Math.Max(0, Math.Min(items.Length - 1, index));
        c.SetBounds(230, y, 330, 28);
        Controls.Add(c);
    }

    SettingsForm()
    {
        Text = Shell.Title + " - settings";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        TopMost = true;
        ClientSize = new Size(600, 398);
        BackColor = Color.Black;
        ForeColor = Palette.White;
        Font = new Font("Segoe UI", 10.5f);
        try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch (Exception) { }

        Label head = new Label();
        head.Text = "SETTINGS";
        head.Font = new Font("Segoe UI", 16f, FontStyle.Bold);
        head.SetBounds(26, 18, 400, 34);
        Controls.Add(head);

        object botsVal;
        d.TryGetValue("bots", out botsVal);
        object[] botItems = new object[16];
        botItems[0] = "Fill the room";
        for (int i = 1; i <= 15; i++) botItems[i] = i.ToString();
        int botIndex = botsVal == null ? 0 : (int)Math.Max(1, Math.Min(15, AppSettings.Num(d, "bots", 0)));
        Row("Bots in your room", 70); Box(bots, 70, botItems, botIndex);

        Row("Seats left open", 112);
        Box(seats, 112, new object[] { "0", "1", "2", "3", "4" }, (int)AppSettings.Num(d, "free_slots", 0));

        // FTB529: no bot skill row; every bot plays at Veteran (FTB522)
        string gfx = AppSettings.Str(d, "graphics", "best");
        Row("Graphics", 154);
        Box(graphics, 154, new object[] { "Best", "Standard", "Compatibility (older graphics cards)" },
            gfx == "standard" ? 1 : gfx == "compatibility" ? 2 : 0);

        Row("Controller", 196);
        Box(pad, 196, new object[] { "My own mapping", "PSP layout (as on the PSP)" }, AppSettings.Flag(d, "pad_preset", true) ? 1 : 0);

        full.Text = "Full screen";
        full.Checked = AppSettings.Flag(d, "fullscreen", true);
        full.SetBounds(230, 240, 330, 26);
        Controls.Add(full);

        Label note = new Label();
        note.Text = "Maps and the map rotation are set in the game: AD HOC > Create Game > Add Map. "
                  + "Changes apply from the next game start. Pad: up/down row, left/right value, Start saves, B cancels.";
        note.ForeColor = Palette.Grey;
        note.SetBounds(28, 274, 540, 58);
        Controls.Add(note);

        Button save = new Button(), cancel = new Button();
        foreach (Button b in new Button[] { save, cancel })
        {
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderColor = Palette.Grey;
            b.ForeColor = Palette.White;
            b.BackColor = Color.FromArgb(30, 30, 30);
            b.Size = new Size(150, 36);
            Controls.Add(b);
        }
        save.Text = "Save";
        save.Location = new Point(258, 340);
        cancel.Text = "Cancel";
        cancel.Location = new Point(420, 340);
        save.Click += delegate { Store(); Close(); };
        cancel.Click += delegate { Close(); };
        AcceptButton = save;
        CancelButton = cancel;

        // pad: up/down moves between rows, left/right changes the value, A toggles or presses,
        // Start saves, B cancels
        padTimer.Interval = 30;
        padTimer.Tick += delegate { PollPad(save, cancel); };
        Shown += delegate { padTimer.Start(); };
        FormClosed += delegate { padTimer.Stop(); padTimer.Dispose(); };
    }

    readonly Pad gamepad = new Pad();
    readonly Timer padTimer = new Timer();

    void PollPad(Button save, Button cancel)
    {
        PadButton b = gamepad.Pressed();
        if (b == PadButton.None) return;
        Control c = ActiveControl;
        if ((b & PadButton.B) != 0) { cancel.PerformClick(); return; }
        if ((b & PadButton.Start) != 0) { save.PerformClick(); return; }
        if ((b & PadButton.Up) != 0) SelectNextControl(c, false, true, true, true);
        if ((b & PadButton.Down) != 0) SelectNextControl(c, true, true, true, true);
        int step = (b & PadButton.Right) != 0 ? 1 : (b & PadButton.Left) != 0 ? -1 : 0;
        ComboBox box = c as ComboBox;
        CheckBox chk = c as CheckBox;
        Button btn = c as Button;
        if (box != null && step != 0)
            box.SelectedIndex = Math.Max(0, Math.Min(box.Items.Count - 1, box.SelectedIndex + step));
        if ((b & PadButton.A) != 0)
        {
            if (box != null) box.SelectedIndex = (box.SelectedIndex + 1) % box.Items.Count;
            else if (chk != null) chk.Checked = !chk.Checked;
            else if (btn != null) btn.PerformClick();
        }
        else if (chk != null && step != 0) chk.Checked = !chk.Checked;
        else if (btn != null && step != 0) SelectNextControl(c, step > 0, true, true, true);
    }

    void Store()
    {
        if (bots.SelectedIndex == 0) d["bots"] = null; else d["bots"] = bots.SelectedIndex;
        d["free_slots"] = seats.SelectedIndex;
        d["graphics"] = graphics.SelectedIndex == 1 ? "standard" : graphics.SelectedIndex == 2 ? "compatibility" : "best";
        d["fullscreen"] = full.Checked;
        d["pad_preset"] = pad.SelectedIndex == 1;
        try
        {
            AppSettings.Save(d);
            Shell.Log(string.Format("settings saved: bots {0}, open {1}, graphics {2}", d["bots"] ?? "fill",
                                    d["free_slots"], d["graphics"]));
        }
        catch (Exception e) { Shell.Fail("Could not save the settings: " + e.Message); }
        AppSettings.EnsurePreset();

    }
}
