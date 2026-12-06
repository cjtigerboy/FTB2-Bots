"""Decode the weapon table (GLOBAL.ZDB, chunk WEAP "weapons/wep_weapon.rdr") to JSON.

weapons.py <RUN dir> <out.json>

The chunk is a memory image: a header of vectors (begin, end, capacity, byte size; offsets from the
chunk start), each vector a list of record offsets. Vectors used here:
  0x64 weapons (53)   0x74 ammo types (39)   0x84 equipment (6)   0x94 attachments (19)
Every record starts with the same item header: +0x0C name text key, +0x4C description text key,
+0x18C item id (the weapon byte of the network Hit message), +0x190 CRC32 of the internal name.
Text keys resolve through STATES.ZDB (LOCZ: sorted CRC32(key) -> string offset).
Field notes marked "?" are read from the data but not confirmed in the game code.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav", "tools"))
from zdb import Zdb  # noqa: E402

# Internal names seen in mission files and in leftover source text inside the chunk.
NAMES = """M4A1 M16A2 SCAR_H SCAR_L XM8 AK_47 SHORTY STG_77 VEKTOR RPK74 M60E3 BROWNING SASR L96A1
M1_GARAND M40A1 M87ELR SR_25 VINTOREZ FN303 9MM_SUB F90 HK5 MP7 SKORPION THOMPSON UMP SUPER90 MAG7
SPAS15 CROSSBOW R_CROSSBOW AN_M8 HE MARK141 M67 C4 CLAYMORE PMN SATCHEL AT_4 RPG_7 MEDKIT MPFLAG
SUPPLYDROP EXPLOSION AIRBOMB double_ammo BODY_ARMOR EMPTY_EQUIP EMPTY_ATTACH_PRIM EMPTY_ATTACH_SECO
m203_frag_attachment m203_smoke_attachment m203_he_attachment XM25_frag_attachment
ag36_frag_attachment xm26 tishina low_mag_scope high_mag_scope variable_scope red_dot_scope
rifle_laser longsilencer shortsilencer secondarysilencer thermalscope dbars
9x19mm 9x39mm 45ACP 57x28mm 556x45mm 545x39mm 762x51mm 762x39mm 762x63mm bolts 12_gauge 50BMG
m203_frag m203_smoke m203_he at4_rocket fn303_ammo MM1 TEAR_GAS STINGER MPBOMB AIRSTRIKE
BINOCULARS DIGICAM 762x54mm 32ACP medkit_ammo stinger ag36_frag XM25_frag tishina_frag rpg_rocket""".split()
CRC = {zlib.crc32(n.encode()) & 0xFFFFFFFF: n for n in NAMES}

# Item id ranges -> class (FUN_08b1d188 returns the first id of the range).
CLASSES = [(4, "pistol"), (0x1F, "smg"), (0x33, "assault_rifle"), (0x51, "shotgun"), (0x5B, "machine_gun"),
           (0x65, "sniper"), (0x79, "grenade"), (0x87, "grenade_launcher"), (0x8F, "rocket_launcher"),
           (0x97, "placed_explosive"), (0xA4, "launcher_attachment"), (0xB9, "class_b9"),
           (0xBE, "equipment"), (0xDB, "armor"), (0xDD, "class_dd"), (0xE6, "empty"), (0xFC, "class_fc"),
           (0xFE, "none")]
FIRE_MODES = [(1, "single"), (2, "burst2"), (4, "burst3"), (8, "auto")]


def item_class(i):
    name = "none"
    for first, n in CLASSES:
        if i >= first:
            name = n
    return name


class Blob:
    def __init__(self, d):
        self.d = d

    def u8(self, o):
        return self.d[o]

    def u16(self, o):
        return struct.unpack_from("<H", self.d, o)[0]

    def s16(self, o):
        return struct.unpack_from("<h", self.d, o)[0]

    def u32(self, o):
        return struct.unpack_from("<I", self.d, o)[0]

    def f32(self, o):
        return round(struct.unpack_from("<f", self.d, o)[0], 5)

    def cstr(self, o, n):
        return self.d[o:o + n].split(b"\0")[0].decode("latin1")

    def vec(self, o):
        b, e = self.u32(o), self.u32(o + 4)
        return [self.u32(p) for p in range(b, e, 4)]


class Locz:
    def __init__(self, d):
        self.d = d
        t = struct.unpack_from("<I", d, 0x28)[0]
        n = (len(d) - t) // 8
        self.tab = dict(struct.unpack_from("<II", d, t + 8 * i) for i in range(n))

    def text(self, key):
        if not key:
            return ""
        o = self.tab.get(zlib.crc32(key.encode()) & 0xFFFFFFFF)
        if o is None:
            return ""
        return self.d[o:self.d.index(b"\0", o)].decode("latin1")


def header(b, p, loc):
    name_key = b.cstr(p + 0x0C, 0x40)
    crc = b.u32(p + 0x190)
    return {
        "id": b.u32(p + 0x18C),
        "name": CRC.get(crc, ""),
        "name_crc": "%08x" % crc,
        "display": loc.text(name_key),
        "class": item_class(b.u32(p + 0x18C)),
    }


def stance(b, s):
    return {
        "unk0": b.u8(s),
        "target_min": b.u8(s + 0x0A) * 0.25,
        "target_max": b.u8(s + 0x0B),
        "scope_accuracy_mod": struct.unpack_from("<b", b.d, s + 0x0C)[0] / 100.0,
        "base_cone_angle": b.u8(s + 0x15),
        "max_cone_angle": b.u8(s + 0x16),
        "cone_recovery_rate": b.u8(s + 0x17),
        "shot_multiplier": b.u16(s + 0x1A) / 1000.0,
        "base_y_kick?": b.u8(s + 0x1C),
        "random_y_add?": b.u8(s + 0x1D),
        "random_x_add?": b.u8(s + 0x1E),
        "kick_recovery_rate?": b.f32(s + 0x20),
        "kick_rate?": b.f32(s + 0x24),
    }


def weapon(b, p, loc, ammo):
    w = header(b, p, loc)
    h = b.u32(p + 0x19C)                      # firing parameters
    a = b.u32(h + 4)
    mags = b.u32(h + 0x10)
    f14 = b.u32(h + 0x14)
    modes = f14 & 0xF
    am = ammo[a] if a < len(ammo) else {}
    w.update({
        "ammo": am.get("name") or "ammo_%d" % a,
        "ammo_index": a,
        "mags": mags & 0x7FFF,
        "rounds_per_mag": (mags >> 15) & 0xFFFF,
        "fire_modes": [n for bit, n in FIRE_MODES if modes & bit],
        "default_mode": ("burst3" if modes & 4 else "burst2" if modes & 2 else "auto" if modes & 8 else "single"),
        "cycle_after_shot_flag": bool(f14 & 0x10),
        "fire_delay_ms": b.u16(h + 0x18),
        "rpm": round(60000.0 / b.u16(h + 0x18)) if b.u16(h + 0x18) else 0,
        "reload_time_ms": b.u16(h + 0x1A),   # 0 = length of the reload animation
        "first_shot_scale": b.u16(h + 0x1C) / 1000.0,
        "damage_scale_sp": b.u16(h + 0x08) / 1000.0,
        "damage_scale_mp": b.u16(h + 0x0C) / 1000.0,
        "explosion_scale_sp": b.u16(h + 0x0A) / 1000.0,
        "explosion_scale_mp": b.u16(h + 0x0E) / 1000.0,
        "volume": round(b.u8(h + 0x1E) / 255.0, 3),
        "recoil_pct": round(b.u8(h + 0x1F) / 255.0, 3),
        "accuracy": round(b.u8(h + 0x20) / 255.0, 3),
        "psp_accuracy": round(b.u8(h + 0x21) / 255.0, 3),
        "psp_accuracy_min": round(b.u8(h + 0x22) / 255.0, 3),
        "slowdown_sp": b.u8(h + 0x23) / 100.0,
        "slowdown_mp": ((f14 >> 6) & 0xFF) / 100.0,
        "cone_dilation_scale": b.f32(h + 0x24),
        "max_range": b.f32(h + 0x28),
        "effective_range": b.f32(h + 0x2C),
        "lock_range": b.f32(h + 0x30),
        "max_speed_cone_multiplier": b.f32(h + 0x34),
        "stances": {n: stance(b, h + 0x64 + 0x28 * i) for i, n in enumerate(("stand", "crouch", "prone"))},
    })
    # derived, in the units the network Hit message carries
    for mode in ("sp", "mp"):
        w["bullet_damage_" + mode] = round(w["damage_scale_" + mode] * am.get("impact_" + mode, 0.0), 3)
        w["blast_damage_" + mode] = round(w["explosion_scale_" + mode] * am.get("blast_damage_" + mode, 0.0), 3)
    w["blast_radius_mp"] = am.get("blast_radius_mp", 0)
    w["hit_damage_byte_mp"] = max(0, min(255, int(w["bullet_damage_mp"] * 2.0)))
    w["hit_byte6"] = am.get("hit_byte6", 0)
    return w


def ammo_rec(b, p, i):
    a8, ac = b.u32(p + 0x1A8), b.u32(p + 0x1AC)
    k = b.s16(p + 0x1B2) / 1000.0
    return {
        "index": i,
        "name": CRC.get(b.u32(p + 0x190), ""),
        "name_crc": "%08x" % b.u32(p + 0x190),
        "type_id": b.u32(p + 0x1CC),
        "impact_sp": ((a8 & 0x1FFFC) >> 2) / 100.0,
        "impact_mp": ((ac & 0xFFFE) >> 1) / 100.0,
        "flag_sp": a8 & 3,
        "flag_mp": ac & 1,
        "field_1a8_hi?": a8 >> 17,
        "blast_damage_sp": b.u16(p + 0x19C) / 100.0,
        "blast_radius_sp": b.u16(p + 0x19E),
        "blast_damage_mp": b.u16(p + 0x1A0) / 100.0,
        "blast_radius_mp": b.u16(p + 0x1A2),
        "speed?": b.f32(p + 0x1A4),
        "fuse_ms?": b.s16(p + 0x1B0),
        "hit_param": k,
        "hit_byte6": max(0, min(255, int(k * 20.0))),
        "floats_1b4?": [b.f32(p + 0x1B4), b.f32(p + 0x1B8)],
        "u16_1bc?": [b.u16(p + 0x1BC), b.u16(p + 0x1BE)],
        "spread_bytes_1c0?": b.d[p + 0x1C0:p + 0x1C8].hex(),
    }


def attachment(b, p, loc):
    w = header(b, p, loc)
    w.update({
        "weight?": b.f32(p + 0x188),
        "effective_range_mult": b.f32(p + 0x1BC),
        "max_range_mult": b.f32(p + 0x1C0),
        "raw_19c": b.d[p + 0x19C:p + 0x1D0].hex(),
    })
    return w


def main(run, out):
    g = Zdb(os.path.join(run, "GLOBAL.ZDB"))
    b = Blob(g.data(g.find("WEAP")[0]))
    s = Zdb(os.path.join(run, "STATES.ZDB"))
    loc = Locz(s.data(s.find("LOCZ")[0]))
    ammo = [ammo_rec(b, p, i) for i, p in enumerate(b.vec(0x74))]
    weapons = [weapon(b, p, loc, ammo) for p in b.vec(0x64)]
    equipment = []
    for p in b.vec(0x84):
        e = header(b, p, loc)
        e["weight?"] = b.f32(p + 0x188)
        equipment.append(e)
    # Loadout indexes (FUN_08b1afe0): the weapon list is primaries, then secondaries, then
    # equipment-type weapons; the equipment index runs on into the equipment list.
    n_pri, n_sec, n_equip, _n_att = (b.u32(0x34), b.u32(0x38), b.u32(0x3C), b.u32(0x40))
    n_equip_weapons = n_equip - len(equipment)
    for i, w in enumerate(weapons):
        if i < n_pri:
            w["slot"], w["loadout_index"] = "primary", i
        elif i < n_pri + n_sec:
            w["slot"], w["loadout_index"] = "secondary", i - n_pri
        elif i < n_pri + n_sec + n_equip_weapons:
            w["slot"], w["loadout_index"] = "equipment", i - n_pri - n_sec
        else:
            w["slot"], w["loadout_index"] = "none", -1
    for i, e in enumerate(equipment):
        e["slot"], e["loadout_index"] = "equipment", n_equip_weapons + i
    attachments = [attachment(b, p, loc) for p in b.vec(0x94)]
    for i, a in enumerate(attachments):
        a["slot"], a["loadout_index"] = "attachment", i
    defaults = {"seal": b.d[0x154:0x15C].hex(), "terr": b.d[0x15C:0x164].hex()}
    doc = {
        "game": "SOCOM U.S. Navy SEALs Fireteam Bravo 2 (UCUS-98645)",
        "source": "PSP_GAME/USRDIR/RUN/GLOBAL.ZDB WEAP, STATES.ZDB LOCZ",
        "units": "ranges and radii in game units (10 per metre); damage in the game's own units "
                 "(1.0 = 14 health points; Hit message byte = damage * 2)",
        "weapons": weapons,
        "ammo": ammo,
        "attachments": attachments,
        "equipment": equipment,
        "default_loadouts": defaults,
        "stance_blocks": "stances.stand / crouch / prone are blocks 0 / 1 / 2, named STANCE_STAND, STANCE_CROUCH "
                         "and STANCE_PRONE in the weapon source text (checked by their TARGET_MAX values). The "
                         "game picks the block by posture index (FUN_08a2177c -> FUN_08b1c858), and the names "
                         "are offset by one: a standing soldier reads posture index 1 (measured on live "
                         "bodies by the network thread), so a standing soldier uses the block named crouch "
                         "and a crouched soldier (index 0) uses the block named stand. Index 1 falls back to "
                         "block 0 while flag 0x400000 at soldier +0x324 is set; what sets that flag, and the "
                         "indexes while moving, crouched and prone on a live host, are not read yet.",
    }
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("weapons %d ammo %d attachments %d equipment %d" % (
        len(weapons), len(ammo), len(doc["attachments"]), len(equipment)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
