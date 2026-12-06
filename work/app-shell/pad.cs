// FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.
//
// Gamepad input for the settings window. XInput pads (Xbox and most modern pads)
// through xinput1_4 / xinput1_3 / xinput9_1_0, older DirectInput pads through winmm's joystick
// calls (every pad Windows sees as a game controller). Polled from the forms' timers; only
// buttons newly pressed since the last poll count, so a button held at start does nothing.
using System;
using System.Runtime.InteropServices;

[Flags]
enum PadButton
{
    None = 0, Up = 1, Down = 2, Left = 4, Right = 8, Start = 16, Back = 32,
    A = 64, B = 128, X = 256, Y = 512, Shoulder = 1024, Other = 2048
}

sealed class Pad
{
    [StructLayout(LayoutKind.Sequential)]
    struct XState
    {
        public uint Packet;
        public ushort Buttons;
        public byte LT, RT;
        public short LX, LY, RX, RY;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct JoyInfoEx
    {
        public int Size, Flags, X, Y, Z, R, U, V, Buttons, ButtonNumber, POV, Reserved1, Reserved2;
    }

    [DllImport("xinput1_4.dll", EntryPoint = "XInputGetState")] static extern int X14(int i, out XState s);
    [DllImport("xinput1_3.dll", EntryPoint = "XInputGetState")] static extern int X13(int i, out XState s);
    [DllImport("xinput9_1_0.dll", EntryPoint = "XInputGetState")] static extern int X910(int i, out XState s);
    [DllImport("winmm.dll")] static extern int joyGetPosEx(int id, ref JoyInfoEx info);
    [DllImport("winmm.dll")] static extern int joyGetNumDevs();

    const int JOY_RETURNALL = 0xFF;
    const int Dead = 12000;
    static int xapi = -1;                        // which xinput dll answers: 0, 1, 2; 3 = none
    int joyDevs = -1;
    PadButton last;
    bool primed;
    int joyMiss;

    static bool XGet(int i, out XState s)
    {
        s = new XState();
        for (; xapi < 3; xapi++)
        {
            try
            {
                if (xapi < 0) xapi = 0;
                int r = xapi == 0 ? X14(i, out s) : xapi == 1 ? X13(i, out s) : X910(i, out s);
                return r == 0;
            }
            catch (DllNotFoundException) { }
            catch (EntryPointNotFoundException) { }
        }
        return false;
    }

    PadButton Read()
    {
        PadButton b = PadButton.None;
        try
        {
            for (int i = 0; i < 4 && xapi < 3; i++)
            {
                XState s;
                if (!XGet(i, out s)) continue;
                ushort w = s.Buttons;
                if ((w & 0x0001) != 0 || s.LY > Dead) b |= PadButton.Up;
                if ((w & 0x0002) != 0 || s.LY < -Dead) b |= PadButton.Down;
                if ((w & 0x0004) != 0 || s.LX < -Dead) b |= PadButton.Left;
                if ((w & 0x0008) != 0 || s.LX > Dead) b |= PadButton.Right;
                if ((w & 0x0010) != 0) b |= PadButton.Start;
                if ((w & 0x0020) != 0) b |= PadButton.Back;
                if ((w & 0x00C0) != 0) b |= PadButton.Other;       // stick clicks
                if ((w & 0x0300) != 0 || s.LT > 100 || s.RT > 100) b |= PadButton.Shoulder;
                if ((w & 0x1000) != 0) b |= PadButton.A;
                if ((w & 0x2000) != 0) b |= PadButton.B;
                if ((w & 0x4000) != 0) b |= PadButton.X;
                if ((w & 0x8000) != 0) b |= PadButton.Y;
            }
        }
        catch (Exception) { xapi = 3; }

        // DirectInput pads; an XInput pad shows up here too, which does no harm
        try
        {
            if (joyDevs < 0) joyDevs = Math.Min(16, joyGetNumDevs());
            if (joyMiss > 0) { joyMiss--; return b; }    // no pad plugged in: look again in ~1 s
            bool any = false;
            for (int id = 0; id < joyDevs; id++)
            {
                JoyInfoEx j = new JoyInfoEx();
                j.Size = Marshal.SizeOf(typeof(JoyInfoEx));
                j.Flags = JOY_RETURNALL;
                if (joyGetPosEx(id, ref j) != 0) continue;
                any = true;
                int bt = j.Buttons;
                if ((bt & 1) != 0) b |= PadButton.A;
                if ((bt & 2) != 0) b |= PadButton.B;
                if ((bt & 4) != 0) b |= PadButton.X;
                if ((bt & 8) != 0) b |= PadButton.Y;
                if ((bt & 0x30) != 0) b |= PadButton.Shoulder;
                if ((bt & 0x40) != 0) b |= PadButton.Back;
                if ((bt & 0x80) != 0) b |= PadButton.Start;
                if ((bt & ~0xFF) != 0) b |= PadButton.Other;
                if (j.Y < 16384) b |= PadButton.Up;
                if (j.Y > 49151) b |= PadButton.Down;
                if (j.X < 16384) b |= PadButton.Left;
                if (j.X > 49151) b |= PadButton.Right;
                int pov = j.POV;                              // hundredths of a degree, 65535 = centred
                if (pov != 65535 && pov >= 0)
                {
                    if (pov >= 31500 || pov <= 4500) b |= PadButton.Up;
                    if (pov >= 4500 && pov <= 13500) b |= PadButton.Right;
                    if (pov >= 13500 && pov <= 22500) b |= PadButton.Down;
                    if (pov >= 22500 && pov <= 31500) b |= PadButton.Left;
                }
            }
            if (!any) joyMiss = 60;
        }
        catch (Exception) { joyDevs = 0; }
        return b;
    }

    // Buttons pressed since the last call. The first call only takes the starting state.
    public PadButton Pressed()
    {
        PadButton now = Read();
        PadButton fresh = primed ? now & ~last : PadButton.None;
        last = now;
        primed = true;
        return fresh;
    }

    // After a dialog: whatever is held now (the button that closed it) does not count.
    public void Reset() { primed = false; }
}
