"""Team kills for a card (FTB227):
  python3 -m rig.ff_lines <run folder> [--host-team seal|terr] [--host 4]

- bot deaths whose killer is on the bot's own team: by a blast (a "grenade ... went off" or
  "explosive ... went off" note in the second before the death) and by Hits
- blasts and Hits of team mates the bots did not take ("spared (friendly fire off)" notes)

With friendly fire off in the room and the switch friendly_fire_rule on, both team kill counts
should read 0. Teams: each bot's "spawned soldier N" notes and stats.json per_bot; the host's
soldier (4 unless --host) is on --host-team (the rig host is always a SEAL).
"""
import glob
import json
import os
import re
import sys

BLAST_S = 1.0


def bot_notes(path):
    out = []
    for line in open(path, errors='replace'):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get('ev') == 'note' and isinstance(d.get('text'), str):
            out.append((float(d.get('t', 0.0)), d['text']))
    return out


def main(argv):
    run = argv[0]
    host_team = argv[argv.index('--host-team') + 1] if '--host-team' in argv else 'seal'
    host = int(argv[argv.index('--host') + 1]) if '--host' in argv else 4
    team_of_bot = {}
    try:
        for row in json.load(open(os.path.join(run, 'stats.json'), encoding='utf-8')).get('per_bot', []):
            team_of_bot[row['number']] = row.get('team')
    except (OSError, ValueError):
        pass
    soldier_team = {host: host_team}
    notes = {}
    for f in sorted(glob.glob(os.path.join(run, 'bot-*.notes.jsonl'))):
        b = int(os.path.basename(f)[4:6])
        notes[b] = bot_notes(f)
        for _, x in notes[b]:
            m = re.match(r'spawned soldier (\d+)', x)
            if m and team_of_bot.get(b):
                soldier_team[int(m.group(1))] = team_of_bot[b]
    blast_tk = hit_tk = deaths = 0
    by_host = selfk = 0
    spared_blasts = spared_hits = 0
    for b, ns in notes.items():
        mine = team_of_bot.get(b)
        last_blast = -99.0
        own = None
        for t, x in ns:
            m = re.match(r'spawned soldier (\d+)', x)
            if m:
                own = int(m.group(1))
            elif re.match(r'(grenade|explosive) \d+ .*went off', x):
                last_blast = t
            elif x.startswith('blast ') and 'spared (friendly fire off)' in x:
                spared_blasts += 1
            elif x.startswith('hit from team mate') and 'spared' in x:
                spared_hits += 1
            elif x.startswith('killed by '):
                deaths += 1
                try:
                    k = int(x.split()[2])
                except (IndexError, ValueError):
                    continue
                if k == own:
                    selfk += 1
                    continue
                if mine is None or soldier_team.get(k) != mine:
                    continue
                if t - last_blast <= BLAST_S:
                    blast_tk += 1
                else:
                    hit_tk += 1
                by_host += k == host
    print('- team kills of bots: by a team mate\'s blast %d, by a team mate\'s Hits %d, %d of them by the host; '
          'own blast %d; of %d bot deaths. Team mates\' blasts spared %d, Hits spared %d (friendly fire off)' % (
              blast_tk, hit_tk, by_host, selfk, deaths, spared_blasts, spared_hits))


if __name__ == '__main__':
    main(sys.argv[1:])
