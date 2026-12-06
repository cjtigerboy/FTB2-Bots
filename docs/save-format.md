# Profile save format (SOCOMFT2.BIN)

How the game's profile save is stored, checked and encrypted, and how to change Command Equity in it.
Tools: `work\save\psp_save.py` (cipher and hashes), `work\save\set_ce.py` (show or set Command Equity).

## Files

`memstick\PSP\SAVEDATA\UCUS98645\` holds `SOCOMFT2.BIN` (73,148 bytes: 16-byte header + 73,132 bytes of
encrypted record), `PARAM.SFO` (4,912 bytes) and the icon, picture and sound files. Only the first two
change when the profile changes.

## The record (after decryption, 0x11DAC bytes)

| Offset | Type | What |
|---|---|---|
| 0x00 | u32 | version, 0x33 (FUN_08b5f49c) |
| 0x04 | u32 | CRC32 (standard, same as zlib) of the whole record with this field zeroed (FUN_08b61274, FUN_0888fe4c) |
| 0x08 | 16 bytes | MAC address of the console that wrote it: 6 bytes, then zeros |
| 0x18 | u32 | current profile index (0) |
| 0x30 | 0x11D70 bytes | the profile |
| 0x11DA8 | u32 | flags; bit 0 is set after loading when the MAC check passes |

In memory the record sits at 0x08D03210 (Ghidra address; add 0x3A00 for the address in PPSSPP).

## The profile (offsets from 0x30)

| Offset | Type | What |
|---|---|---|
| 0x00 | u32 | 0x2A |
| 0x04, 0x24 | 32 bytes each | profile name, twice |
| 0x168 | 3 x 0x4628 bytes | per-slot data |
| 0xD3E0 | bytes | one flag byte per unlockable |
| 0x119B0 | u16, u16 | a counter, and a value that starts at 1 |
| 0x119B4 | s32 | **Command Equity**. Every change goes through FUN_08b5e564, which limits it to 0..999999 (FUN_088beb7c) |
| 0x119B8 | s32 | Local Influence, limited to -50..800 (FUN_088beba4) |
| 0x119BC | 64 x (u32, u32) | items bought: (count, item id). 0x11BBC: how many entries are used |
| 0x11CD3 | bit table | customization options and extras bought with Command Equity (FUN_089d4a34) |

What the game does with Command Equity: the armory compares an item's cost with the field at 0x119B4
(FUN_08804fb0), a purchase adds the item to the list and subtracts the cost, and a customization purchase
sets its bit in the table at 0x11CD3 and subtracts the cost. There is no second copy of the amount in the
save and no "total earned" check, so a profile with 999,999 can buy everything in the menus.

## Encryption

The game passes a 16-byte game key to the PSP save utility (referenced by `FUN_08860f68`). PARAM.SFO marks the save as mode 0x41 (hash mode 5).

- Header: the first 16 bytes of the file. Seed = AES-decrypt(console key 0x12, header xor game key xor
  constant A) xor constant B, first 12 bytes kept.
- Key stream block i (from 1) = AES-decrypt(console key 0x64, seed + i as u32) xor (seed + (i-1) as u32);
  for i = 1 the second term is 16 zero bytes. Data = file bytes after the header xor the stream. The file
  is not padded: the last block is cut at the record's length.
- File hash (PARAM.SFO, SAVEDATA_FILE_LIST: 13-byte file name, then 16 bytes): CMAC with console key 0x10
  over the header and the encrypted data (zero-padded to 16), xor constant C, xor game key, one more AES
  encryption.
- PARAM.SFO hashes its own bytes into SAVEDATA_PARAMS: byte 0 = 0x41; +0x20 = sixteen 0x01 bytes (the
  console-bound hash, which an emulator cannot make); +0x70 = CMAC (key 0x10) of the file xor constant C,
  taken while +0x10 is still zero; +0x10 = CMAC with console key 0x03 of the file after that.

Console keys and the game key are **not** bundled in this repository. Copy
`work\save\psp_keys.example.json` to `work\save\psp_keys.json` and fill in your own keys (or set
`PSP_SAVE_*` / `FTB2_SAVE_GAME_KEY` environment variables or pass `--keys` / `--game-key` to `set_ce.py`).

## Setting Command Equity and Local Influence

    python work\save\set_ce.py <save folder>
    python work\save\set_ce.py <save folder> --ce 999999
    python work\save\set_ce.py <save folder> --li 800

The first form only reads. The others (--ce and --li can be combined) copy the whole save folder to
`work\save\backups\` first (or to `--backup`), change only the four bytes of each value asked for and the
CRC, encrypt with a fresh header, update the hashes and read the result back. The tool refuses to write while a PPSSPP from the same folder tree is running,
and it stops without writing if any other byte of the record would change.

Never point it at your system `Documents\PPSSPP` folder; the portable package's save lives in its own `ppsspp\memstick\PSP\SAVEDATA\UCUS98645` directory.
