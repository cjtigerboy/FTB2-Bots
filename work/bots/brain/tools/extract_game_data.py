"""Build data\\game_catalog.json from the unpacked game (read-only).

For every multiplayer map and mode it reads mission.rdr inside the mode
database and pulls out:
  - game_type
  - the SEAL and Mercenary armory lists (what each team may carry)
  - the character types each team may spawn as
  - the head / torso / pants textures loaded for multiplayer characters
  - the scoring table

It then joins the armory names with tools\\item_meta.py and checks every
on-screen name against the game's text database (STATES.ZDB).

Usage (from anywhere):
    python work\\bots\\brain\\tools\\extract_game_data.py
    python work\\bots\\brain\\tools\\extract_game_data.py --game-root <folder holding PSP_GAME>
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import zdb  # noqa: E402
import item_meta  # noqa: E402

MODE_FILES = ['SUP', 'DEM', 'EXT', 'FFA', 'INT', 'TAG', 'TAR', 'TOW']


def is_mp_map(name):
    return name.endswith('_MP') or name.startswith('MP_')


def flat_strings(value):
    out = []
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, list):
        for v in value:
            out.extend(flat_strings(v))
    return out


def read_mode(path):
    trees = zdb.zrdr_trees(path)
    if not trees:
        return None
    tree = trees[0]
    armory = zdb.find_key(tree, 'mission_armory')
    info = {
        'game_type': (flat_strings(zdb.find_key(tree, 'game_type')) or [None])[0],
        'seal_weapons': flat_strings(zdb.find_key(armory, 'seal_weapons')) if armory else [],
        'terr_weapons': flat_strings(zdb.find_key(armory, 'terr_weapons')) if armory else [],
        'chartypes': flat_strings(zdb.find_key(tree, 'mission_chartypes')),
    }
    scores = zdb.find_key(tree, 'mp_settings')
    if scores:
        info['scores'] = {k: (v[0] if isinstance(v, list) and v else v)
                          for k, v in zdb.pairs(scores).items()}
    textures = zdb.find_key(zdb.find_key(tree, 'mission_textures'), 'textures') or []
    info['textures'] = [flat_strings(zdb.find_key(t, 'name'))[0] for t in textures
                        if zdb.find_key(t, 'name')]
    return info


def texture_groups(names):
    """Sort character texture names into head / torso / pants lists."""
    groups = {'head': [], 'torso': [], 'pants': []}
    for n in names:
        low = n.lower()
        stem = n.rsplit('.', 1)[0]
        if 'loadscreen' in low or 'tile' in low:
            continue
        if 'head' in low or 'face' in low or 'balaclava' in low:
            groups['head'].append(stem)
        elif 'torso' in low:
            groups['torso'].append(stem)
        elif 'pants' in low:
            groups['pants'].append(stem)
    return groups


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    default_root = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
    ap.add_argument('--game-root', default=default_root,
                    help='folder that holds PSP_GAME (default: project root)')
    ap.add_argument('--run-dir', default=None,
                    help='direct path to PSP_GAME/USRDIR/RUN (overrides --game-root)')
    ap.add_argument('--out', default=os.path.join(HERE, '..', 'data', 'game_catalog.json'))
    args = ap.parse_args()

    run = os.path.abspath(args.run_dir) if args.run_dir else os.path.join(args.game_root, 'PSP_GAME', 'USRDIR', 'RUN')
    if not os.path.isdir(run):
        sys.exit('game data not found under %s' % run)

    with open(os.path.join(run, 'STATES.ZDB'), 'rb') as fh:
        loc_text = set(zdb.ascii_strings(fh.read(), 2))
    loc_upper = {s.upper() for s in loc_text}

    maps = {}
    all_textures = []
    for name in sorted(os.listdir(run)):
        folder = os.path.join(run, name)
        if not os.path.isdir(folder) or not is_mp_map(name):
            continue
        modes = {}
        for fname in sorted(os.listdir(folder)):
            # DAM_MP has DEM.ZDB; the four MP_* maps prefix a map code (PM41DEM.ZDB)
            base, ext = os.path.splitext(fname)
            if ext.upper() != '.ZDB' or base.upper().startswith('VCOMMON'):
                continue
            stem = base[-3:].upper()
            if stem not in MODE_FILES or not (len(base) == 3 or base[:-3].isalnum()):
                continue
            path = os.path.join(folder, fname)
            info = read_mode(path)
            if info is None:
                continue
            for t in info.pop('textures'):
                if t not in all_textures:
                    all_textures.append(t)
            modes[stem] = info
        if modes:
            maps[name] = modes

    used = []
    for modes in maps.values():
        for info in modes.values():
            for item in info['seal_weapons'] + info['terr_weapons']:
                if item not in used:
                    used.append(item)

    items = {}
    unknown = []
    for name in used:
        meta = item_meta.ITEMS.get(name)
        if meta is None:
            unknown.append(name)
            continue
        entry = dict(meta)
        loc = entry.pop('loc')
        entry['display_checked'] = bool(loc) and (loc in loc_text or loc.upper() in loc_upper)
        items[name] = entry

    chartypes = []
    game_types = {}
    for modes in maps.values():
        for stem, info in modes.items():
            game_types.setdefault(stem, info['game_type'])
            for c in info['chartypes']:
                if c not in chartypes:
                    chartypes.append(c)

    catalog = {
        'game': 'SOCOM U.S. Navy SEALs Fireteam Bravo 2 (UCUS-98645)',
        'source': 'PSP_GAME/USRDIR/RUN/<map>/<mode>.ZDB mission.rdr, STATES.ZDB',
        'teams': {'seal': 'SEALs', 'terr': 'Mercenaries'},
        'slots': ['primary', 'attach_primary', 'secondary', 'attach_secondary',
                  'equip1', 'equip2', 'equip3'],
        'modes': game_types,
        'chartypes': {
            'seal': [c for c in chartypes if c.startswith('seal')],
            'terr': [c for c in chartypes if c.startswith('terr')],
        },
        'textures': texture_groups(all_textures),
        'items': items,
        'attach_by_class': item_meta.ATTACH_BY_CLASS,
        'attach_by_weapon': item_meta.ATTACH_BY_WEAPON,
        'maps': maps,
    }

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(catalog, fh, indent=1, sort_keys=False)
        fh.write('\n')

    unchecked = sorted(k for k, v in items.items() if v['kind'] != 'empty' and not v['display_checked'])
    print('maps: %d  modes: %s' % (len(maps), game_types))
    print('items: %d  chartypes: %s' % (len(items), catalog['chartypes']))
    print('textures: head %d torso %d pants %d' % tuple(len(catalog['textures'][k]) for k in ('head', 'torso', 'pants')))
    if unknown:
        print('NOT IN item_meta.py (add them): %s' % unknown)
    if unchecked:
        print('on-screen name not found in game text: %s' % unchecked)
    print('wrote %s' % out)
    return 1 if unknown else 0


if __name__ == '__main__':
    sys.exit(main())
