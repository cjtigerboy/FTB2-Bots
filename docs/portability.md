# Portability

The finished product is one self-contained folder that can be copied to a USB stick and run on any Windows PC with the user's ISO. All threads follow these rules for runtime code and data.

## Rules

- No absolute paths anywhere in runtime code or data. Resolve everything relative to the package root (the folder holding the launcher).
- No system installs, no registry, no admin rights, no reliance on PATH.
- No system Python, Java, or anything from work\tools that is a dev tool. Ghidra, the JDKs and the reference sources are dev-only and are not shipped.
- Runtime dependencies must be vendorable into the folder: embeddable Python plus pure-Python packages or bundled wheels.
- Config lives in relative ini/json files inside the package.
- The ISO path is the only user-supplied input. Default: an `iso\` folder next to the launcher.
- Saves, logs and caches are written inside the package folder.
- Packaging happens after the bots are playable.

## Package layout (planned)

```
ftb2-bots\
  launcher (one entry point)
  ppsspp\          portable PPSSPP with its own memstick
  python\          embeddable Python runtime
  bots\            bot code (net, brain), nav data
  iso\             user puts the ISO here (default)
  logs\  saves\
```

## Dev tools vs shipped parts

- work\bots\net\rig\launch_instance.py (hidden-desktop launcher) and ppsspp_dbg.py are dev/test tools for capture and automation. In the shipped product the player's PPSSPP runs visibly as normal and only the bot processes run in the background.
- Dev and rig scripts may take paths as arguments or derive them from the repo root; they never hard-code a user folder.
