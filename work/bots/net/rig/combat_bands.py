"""Hit rate by distance band, the human (object 4) against the bots, from a PC session run.

  python3 combat_bands.py <work/bots/net> <run dir with every bot's notes> <dir with bot-01.jsonl raw> [...pairs]

Rounds: shot counter (field 33) steps in each soldier's stream as bot 01 received it, banded by
the distance to the nearest living enemy at that moment. Hits: every bot's notes ("hit V at D m"
for the bot's own, "hit by 4" for the human's; the human's distance from the two streams). The
same path for both sides. Also: the human's stance when bots hit him or he hits them, his time
share in each stance, and kills and deaths by his stance.
"""
import bisect
import collections
import glob
import json
import math
import os
import re
import statistics
import sys

sys.path.insert(0, '/mnt/project-files/cloud/smooth')
NET = sys.argv[1]
ARGS = sys.argv[2:]
sys.argv = sys.argv[:1]
import smooth_lines as S  # noqa: E402

BANDS = ((0, 5), (5, 12), (12, 25), (25, 40), (40, 999))
STANCE = {2: 'stand', 1: 'crouch', 3: 'prone'}


def band(d):
    for lo, hi in BANDS:
        if lo <= d < hi:
            return '%d-%s m' % (lo, hi if hi < 999 else '')
    return None


class Track:
    def __init__(self, seq):
        self.t, self.x, self.z, self.alive = [], [], [], []
        self.st_t, self.st = [], []
        self.shots = []
        self.team = None
        P, c33, alive = {}, None, True
        for t, fl, full in seq:
            if 5 in fl and isinstance(fl[5], int) and fl[5]:
                self.team = fl[5]
            if 30 in fl:
                alive = fl[30] == 1
            if full:
                alive = True if 30 not in fl else alive
            if 0 in fl:
                P['x'] = fl[0]
            if 2 in fl:
                P['z'] = fl[2]
            if 'x' in P and 'z' in P and (0 in fl or 2 in fl or 30 in fl):
                self.t.append(t); self.x.append(P['x'] / 10.0); self.z.append(P['z'] / 10.0); self.alive.append(alive)
            if 36 in fl and isinstance(fl[36], (list, tuple)) and fl[36]:
                s = fl[36][0]
                if s in STANCE:
                    self.st_t.append(t); self.st.append(STANCE[s])
                elif s == 11:
                    self.st_t.append(t); self.st.append('dead')
            if 33 in fl and isinstance(fl[33], int):
                if c33 is not None and fl[33] != c33:
                    n = (fl[33] - c33) % 256
                    if 0 < n < 40 and alive:
                        self.shots.append((t, n))
                c33 = fl[33]

    def at(self, t, stale=3.0):
        i = bisect.bisect_right(self.t, t) - 1
        if i < 0 or t - self.t[i] > stale or not self.alive[i]:
            return None
        return self.x[i], self.z[i]

    def stance(self, t):
        i = bisect.bisect_right(self.st_t, t) - 1
        return self.st[i] if i >= 0 else 'stand'


def notes_of(run):
    out = {}
    for f in sorted(glob.glob(os.path.join(run, 'bot-*.notes.jsonl'))):
        n = int(os.path.basename(f)[4:6])
        rows = []
        for line in open(f, encoding='utf-8', errors='replace'):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get('ev') == 'note':
                rows.append((r['t'], r.get('text', '')))
        out[n] = rows
    return out


def offset(rows_n, rows_1):
    a = [t for t, x in rows_n if x.startswith('new round')]
    b = [t for t, x in rows_1 if x.startswith('new round')]
    if not a or not b:
        return None
    diffs = []
    for t in a:
        j = min(b, key=lambda u: abs(u - t - (b[0] - a[0])))
        diffs.append(j - t)
    return statistics.median(diffs)


def main(pairs):
    R = collections.defaultdict(lambda: collections.Counter())   # who -> band -> rounds
    H = collections.defaultdict(lambda: collections.Counter())   # who -> band -> hits
    on_h = collections.Counter()      # bots' Hits on the human by his stance
    on_h_band = collections.defaultdict(collections.Counter)
    rounds_at_h = collections.defaultdict(collections.Counter)   # bots' rounds while the human is their nearest enemy, by his stance, band
    hits_at_h = collections.defaultdict(collections.Counter)
    by_h = collections.Counter()      # the human's Hits by his own stance
    h_time = collections.Counter()
    kills_st, deaths_st = collections.Counter(), collections.Counter()
    alive_min = collections.Counter()
    for notes_run, raw_run in pairs:
        streams, _ = S.load(raw_run, NET)
        tracks = {own: Track(seq) for w, (own, seq) in streams.items()}
        st = json.load(open(os.path.join(notes_run, 'status.json')))
        num_obj = {b['number']: b['obj_base'] + 2 for b in st['bots'] if b.get('obj_base') is not None}
        tier = {b['obj_base'] + 2: ('great' if b['skill'] >= 0.7 else 'bad' if b['skill'] < 0.25 else 'mid')
                for b in st['bots'] if b.get('obj_base') is not None and b.get('skill') is not None}
        notes = notes_of(notes_run)
        human = tracks.get(4)
        if human is None:
            human = Track([])                    # a rig card: bots only
        # time share by stance while alive
        for i in range(1, len(human.t)):
            if human.alive[i - 1] and human.t[i] - human.t[i - 1] < 2.0:
                h_time[human.stance(human.t[i - 1])] += human.t[i] - human.t[i - 1]
        alive_min['human'] += sum(h_time.values()) / 60.0 - alive_min['human']

        def nearest(obj, t):
            me = tracks[obj].at(t)
            if me is None:
                return None, None
            best = (None, None)
            for o, tr in tracks.items():
                if o == obj or tr.team is None or tr.team == tracks[obj].team:
                    continue
                q = tr.at(t)
                if q is None:
                    continue
                d = math.hypot(q[0] - me[0], q[1] - me[1])
                if best[1] is None or d < best[1]:
                    best = (o, d)
            return best
        for obj, tr in tracks.items():
            who = 'human' if obj == 4 else 'bots'
            for t, n in tr.shots:
                o, d = nearest(obj, t)
                if d is None:
                    continue
                R[who][band(d)] += n
                if who == 'bots' and obj in tier:
                    R['bots-' + tier[obj]][band(d)] += n
                if who == 'bots' and o == 4:
                    rounds_at_h[human.stance(t)][band(d)] += n
        off = {n: offset(rows, notes.get(1, [])) for n, rows in notes.items()}
        off[1] = 0.0
        for n, rows in notes.items():
            obj = num_obj.get(n)
            if obj is None or off.get(n) is None:
                continue
            for t, x in rows:
                tt = t + off[n]
                m = re.match(r'hit (\d+) at ([\d.]+) m', x)
                if m:
                    d = float(m.group(2))
                    H['bots'][band(d)] += 1
                    if obj in tier:
                        H['bots-' + tier[obj]][band(d)] += 1
                    if int(m.group(1)) == 4:
                        s = human.stance(tt)
                        on_h[s] += 1
                        on_h_band[s][band(d)] += 1
                        hits_at_h[s][band(d)] += 1
                    continue
                if x.startswith('hit by 4 '):
                    a, b = human.at(tt, 5.0), tracks[obj].at(tt, 5.0) if obj in tracks else None
                    if a and b:
                        H['human'][band(math.hypot(a[0] - b[0], a[1] - b[1]))] += 1
                    else:
                        H['human']['?'] += 1
                    by_h[human.stance(tt)] += 1
                    continue
                if x.startswith('killed by 4'):
                    kills_st[human.stance(tt)] += 1
                elif x.startswith('kill credited: soldier 4,'):
                    deaths_st[human.stance(tt - 0.3)] += 1
    print('## hit rate by band (Hits / rounds), the human v the bots')
    for who in ('human', 'bots', 'bots-great', 'bots-mid', 'bots-bad'):
        tot_r, tot_h = sum(R[who].values()), sum(v for k, v in H[who].items() if k != '?')
        print('%s: rounds %d, Hits %d (+%d unplaced), overall %.3f' % (who, tot_r, tot_h, H[who]['?'], tot_h / max(1, tot_r)))
        for lo, hi in BANDS:
            b = band(lo)
            print('   %-8s rounds %5d  Hits %4d  rate %.3f' % (b, R[who][b], H[who][b], H[who][b] / max(1, R[who][b])))
    tot = sum(h_time.values())
    print('## the human: time by stance', {k: '%.0f %%' % (100 * v / tot) for k, v in h_time.items()}, 'alive %.1f min' % (tot / 60))
    print('   his Hits by his stance', dict(by_h), '; per alive min:', {k: round(by_h[k] / max(1e-9, h_time[k] / 60), 1) for k in h_time})
    print('   bots Hits on him by his stance', dict(on_h), '; per his alive min:', {k: round(on_h[k] / max(1e-9, h_time[k] / 60), 1) for k in h_time})
    print('   his kills by stance', dict(kills_st), ' deaths by stance', dict(deaths_st))
    print('## bots shooting at him (he was the nearest enemy): rate by his stance and band')
    for s in ('stand', 'crouch', 'prone'):
        r, h = rounds_at_h[s], hits_at_h[s]
        print('   %-6s ' % s + '  '.join('%s %d/%d=%.2f' % (band(lo), h[band(lo)], r[band(lo)], h[band(lo)] / max(1, r[band(lo)])) for lo, hi in BANDS))


if __name__ == '__main__':
    args = ARGS
    main([(args[i], args[i + 1]) for i in range(0, len(args), 2)])
