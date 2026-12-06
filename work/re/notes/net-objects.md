# FTB2 net object field tables (from registration code)

Columns: field index (wire fieldIndex in FieldUpdate), offset in the state struct, size per element, type code, count, flag from the add-to-object call (1/0), schedule function.
Type codes seen with sizes: 6 -> 4-byte (float), 5 -> 4-byte int, 3/2 -> 2-byte, 0/1 -> 1-byte. Exact meaning to be confirmed.

## BombState (sizeof 0x14) - 088ed958_FUN_088ed958

Callbacks (create, update, postupdate, destroy): FUN_088ec5bc, FUN_088ec74c, FUN_088ec8ac, FUN_088ec940

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 12 | 13 | 1 | None | FUN_088fd628 |
| 1 | 0x10 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 2 | 0x0C | 2 | 3 | 1 | None | FUN_088fd5e8 |
| 3 | 0x0E | 2 | 3 | 1 | None | FUN_088fd5e8 |

## GameState (sizeof 0x2C) - 088ee398_FUN_088ee398

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 4 | 5 | 1 | None | FUN_088fd568 |
| 1 | 0x04 | 4 | 5 | 1 | None | FUN_088fd568 |
| 2 | 0x08 | 4 | 5 | 1 | None | FUN_088fd568 |
| 3 | 0x0C | 4 | 5 | 1 | None | FUN_088fd568 |
| 4 | 0x10 | 2 | 3 | 1 | None | FUN_088fd5e8 |
| 5 | 0x12 | 1 | 1 | 16 | None | FUN_088fd5e8 |
| 6 | 0x22 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 7 | 0x23 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 8 | 0x24 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 9 | 0x25 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 10 | 0x26 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 11 | 0x27 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 12 | 0x28 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 13 | 0x29 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 14 | 0x2A | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 15 | 0x2B | 1 | 1 | 1 | None | FUN_088fd5e8 |

## GrenadeState (sizeof 0x24) - 088ef158_FUN_088ef158

Callbacks (create, update, postupdate, destroy): FUN_088eec00, FUN_088eecc4, FUN_088eee84, FUN_088eeea4

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 12 | 13 | 1 | None | FUN_088fd628 |
| 1 | 0x0C | 12 | 13 | 1 | None | FUN_088fd668 |
| 2 | 0x1A | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 3 | 0x18 | 2 | 3 | 1 | None | FUN_088fd568 |

## PersonaState (sizeof 0x5C) - 088eff28_FUN_088eff28

Callbacks (create, update, postupdate, destroy): FUN_088ef67c, FUN_088ef92c, FUN_088ef94c, FUN_088ef970

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 4 | 5 | 1 | None | FUN_088fd5e8 |
| 1 | 0x04 | 4 | 4 | 1 | None | FUN_088fd5e8 |
| 2 | 0x08 | 4 | 4 | 1 | None | FUN_088fd5a8 |
| 3 | 0x0C | 2 | 3 | 1 | None | FUN_088fd5a8 |
| 4 | 0x0E | 1 | 1 | 32 | None | FUN_088fd5e8 |
| 5 | 0x2E | 1 | 1 | 16 | None | FUN_088fd5a8 |
| 6 | 0x3E | 1 | 0 | 1 | None | FUN_088fd5e8 |
| 7 | 0x3F | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 8 | 0x40 | 1 | 1 | 1 | None | FUN_088fd5e8 |
| 9 | 0x41 | 1 | 1 | 1 | None | FUN_088fd5a8 |
| 10 | 0x42 | 1 | 0 | 1 | None | FUN_088fd5a8 |

## BlatherState (sizeof 0x8A) - 088f2e48_FUN_088f2e48

Callbacks (create, update, postupdate, destroy): FUN_088f2dc8, FUN_088f2de8, FUN_088f2e08, FUN_088f2e28

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 1 | 1 | 138 | None | FUN_088fd5a8 |

## PlatformState (sizeof 0x14) - 088f3ce4_FUN_088f3ce4

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 4 | 6 | 1 | None | FUN_088fd4e8 |
| 1 | 0x04 | 4 | 6 | 1 | None | FUN_088fd4e8 |
| 2 | 0x08 | 4 | 4 | 1 | None | FUN_088fd5a8 |
| 3 | 0x0C | 2 | 3 | 1 | None | FUN_088fd5a8 |
| 4 | 0x0E | 2 | 3 | 1 | None | FUN_088fd5a8 |
| 5 | 0x10 | 2 | 3 | 1 | None | FUN_088fd5a8 |

## SealState (sizeof 0x80) - 088f5704_FUN_088f5704

Callbacks (create, update, postupdate, destroy): FUN_088f674c, FUN_088f4344, FUN_088f43c4, FUN_088f4504

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|
| 0 | 0x00 | 4 | 6 | 1 | 1 | FUN_088fd3a8 |
| 1 | 0x04 | 4 | 6 | 1 | 1 | FUN_088fd3e8 |
| 2 | 0x08 | 4 | 6 | 1 | 1 | FUN_088fd3a8 |
| 3 | 0x14 | 4 | 5 | 1 | 0 | FUN_088fd568 |
| 4 | 0x18 | 4 | 5 | 1 | 0 | FUN_088fd5e8 |
| 5 | 0x0C | 4 | 5 | 1 | 0 | FUN_088fd568 |
| 6 | 0x10 | 4 | 5 | 1 | 0 | FUN_088fd568 |
| 7 | 0x30 | 2 | 3 | 1 | 0 | FUN_088fd568 |
| 8 | 0x1E | 2 | 3 | 1 | 0 | FUN_088fd568 |
| 9 | 0x2C | 2 | 3 | 1 | 0 | FUN_088fd568 |
| 10 | 0x2E | 2 | 3 | 1 | 0 | FUN_088fd5e8 |
| 11 | 0x1C | 2 | 2 | 1 | 1 | FUN_088fd528 |
| 12 | 0x20 | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 13 | 0x22 | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 14 | 0x24 | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 15 | 0x26 | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 16 | 0x28 | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 17 | 0x2A | 2 | 2 | 1 | 0 | FUN_088fd5e8 |
| 18 | 0x32 | 1 | 0 | 1 | 1 | FUN_088fd428 |
| 19 | 0x33 | 1 | 0 | 1 | 1 | FUN_088fd468 |
| 20 | 0x46 | 1 | 0 | 1 | 1 | FUN_088fd4a8 |
| 21 | 0x5A | 1 | 0 | 1 | 1 | FUN_088fd528 |
| 22 | 0x64 | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 23 | 0x59 | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 24 | 0x47 | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 25 | 0x5B | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 26 | 0x5C | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 27 | 0x5D | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 28 | 0x5E | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 29 | 0x5F | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 30 | 0x60 | 1 | 1 | 1 | 0 | FUN_088fd5e8 |
| 31 | 0x61 | 1 | 1 | 1 | 0 | FUN_088fd5e8 |
| 32 | 0x62 | 1 | 1 | 1 | 0 | FUN_088fd568 |
| 33 | 0x63 | 1 | 1 | 1 | 0 | FUN_088fd5a8 |
| 34 | 0x48 | 1 | 1 | 12 | 0 | FUN_088fd5e8 |
| 35 | 0x34 | 1 | 1 | 18 | 0 | FUN_088fd568 |
| 36 | 0x54 | 1 | 1 | 5 | 0 | FUN_088fd568 |

## ValveState (sizeof 0x40) - 088f7548_FUN_088f7548

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|

## ? (sizeof 0x0) - 08901ca4_FUN_08901ca4

| idx | offset | size | type | count | flag | schedule |
|---|---|---|---|---|---|---|

