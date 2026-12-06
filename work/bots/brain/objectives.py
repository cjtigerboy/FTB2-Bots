"""Turning the match's objectives into "what should I do right now".

The planner only knows the generic objective kinds in interface.py; the net
side maps each game mode onto them:

  Demolition      bomb = PICKUP, enemy base = DELIVER (for the attackers),
                  a planted bomb = DISARM (for the defenders), own base = DEFEND
  Extraction      hostages = HOSTAGE (for SEALs) / DEFEND (for Mercs), exit = EXTRACT
  Intel grab      enemy intel = PICKUP, own base = DELIVER
  Control         each point = CONTROL_POINT
  Target          the target = PICKUP, drop zone = DELIVER
  Freeze tag      frozen teammates = REVIVE
  Suppression and free for all have none.
"""
from dataclasses import dataclass
from typing import Optional

from .interface import ObjectiveKind, Team, Vec3


DEFENDERS = 2      # teammates at most holding their own base at a time

# single_grabber (FTB131; run 1: five or six MERC bots stood around the lying bomb for 90 s):
# per team one bot goes for a lying bomb (the nearest, kept unless another is GRAB_SWAP_M
# closer), the next nearest covers it within COVER_M, the rest play on. A grabber that has been
# inside GRAB_NEAR_M for GRAB_GIVE_UP_S without the pickup stands down for GRAB_BAN_S and the
# grab passes on. A carried bomb gets one escort, the carrier's nearest teammate.
GRAB_NEAR_M = 10.0
GRAB_GIVE_UP_S = 8.0
GRAB_BAN_S = 20.0
GRAB_SWAP_M = 5.0
COVER_M = 10.0
# grabber_goes (FTB210; cloud run 022503, Getaway: no bomb carried in 8 minutes): the grab went to
# the nearest teammate whatever it was doing this life. A hunter or a guard never took the job, the
# keen one beside it could not, and a keen grabber that did get it sat on his own base because the
# guard job there scored higher than a bomb 70 m away. Now the grab goes to the nearest teammate
# that plays the objective this life, or to anyone already within GRAB_PASS_M of the bomb (who
# walks past it picks it up); with nobody keen alive the nearest takes it. And whoever has the job
# goes: it is urgent for him and wins over every other job.
GRAB_PASS_M = 12.0
GRAB_LEVEL_M = 2.5   # grab_keeps (FTB214): "at the bomb" is within GRAB_PASS_M of it and this near its height (its floor)
GRAB_HOLD_S = 60.0   # ... and a grabber that has not picked it up after this long stands down for GRAB_BAN_S
GRAB_DASH_M = 12.0   # the grabber this near the bomb takes it before he turns to an enemy farther than GRAB_DASH_ENEMY_M
GRAB_DASH_ENEMY_M = 14.0
_grab = {}         # team value -> {'id': grabber, 'banned': {id: ban start (that bot's clock)}, 'near': (id, t),
                   #                'keen': {id: plays the objective this life}}


@dataclass
class Task:
    action: str            # goto | interact | hold | follow
    pos: Vec3
    obj_id: str
    radius: float
    urgent: bool = False
    note: str = ''


def _mine(obj, team):
    """Is this objective something my team is meant to act on?"""
    return obj.for_team in (team, Team.NONE)


_grab_log = []     # (bot that changed it, line) while switch grab_notes is on; the runner writes them (FTB222)


def _grab_note(me_id, old, new, why, now):
    from . import switches
    if switches.on("grab_notes") and len(_grab_log) < 400:
        _grab_log.append((me_id, "grab job %s -> %s: %s (t %.1f)" % (
            "nobody" if old is None else old, "nobody" if new is None else new, why, now)))


def grab_lines(me_id):
    """The lines for the changes of the grab job this bot's own pass made (FTB222), taken out."""
    if not _grab_log:
        return []
    mine = [line for who, line in _grab_log if who == me_id]
    if mine:
        _grab_log[:] = [e for e in _grab_log if e[0] != me_id]
    return mine


def _table(team):
    return _grab.setdefault(getattr(team, 'value', team), {'id': None, 'banned': {}, 'near': None})


def set_keen(team, player_id, keen):
    """grabber_goes: each brain says whether it plays the objective this life."""
    _table(team).setdefault('keen', {})[player_id] = bool(keen)


def appointed(task, team):
    """grabber_goes: this task is the team's one grab job."""
    from . import switches
    return task is not None and task.note == 'grab' and team != Team.NONE \
        and switches.on("single_grabber") and switches.on("grabber_goes")


def grab_dash(task, me, enemy_dist):
    """grabber_goes: the team's grabber, a few steps from the bomb, with the enemy not on top of
    him: he takes the bomb first."""
    return appointed(task, me.team) and me.pos.dist2d(task.pos) <= GRAB_DASH_M and enemy_dist > GRAB_DASH_ENEMY_M


def grab_reset(team):
    """The bomb was picked up (or is gone): the next drop starts with a clean table."""
    t = _table(team)
    t['id'] = t['near'] = None
    t['banned'].clear()


def grab_role(snap, bomb, team):
    """'grab', 'cover' or None for this bot and a bomb lying at `bomb`."""
    me, now = snap.me, snap.time
    t = _table(team)
    ban = t['banned']
    b0 = ban.get(me.player_id)
    if b0 is not None and (now - b0 > GRAB_BAN_S or now < b0):
        ban.pop(me.player_id, None)
    pos = {p.player_id: p.pos for p in snap.players
           if p.alive and p.team == team and p.player_id != me.player_id}
    pos[me.player_id] = me.pos
    free = sorted(pid for pid in pos if pid not in ban)

    def d(pid):
        return pos[pid].dist2d(bomb)

    def level(pid):
        return abs(pos[pid].z - bomb.z) <= GRAB_LEVEL_M

    why = 'nobody had it'
    pick = free                                      # who can be given the grab
    from . import switches
    keeps = switches.on("grabber_goes") and switches.on("grab_keeps")
    if switches.on("grabber_goes"):
        keen = t.setdefault('keen', {})
        some = [pid for pid in free if keen.get(pid) or d(pid) <= GRAB_PASS_M]
        if some:
            pick = some
    if keeps:
        # FTB214: the job stays with the bot that has it. Distances here are straight lines, and
        # the way to a bomb often starts by leading away from it (out of a walled base, down to
        # another floor): the old rules then handed the job to whoever stood 5 m nearer on the
        # map, who set off, fell behind in turn and handed it back, every 3 to 10 s
        cur = t['id'] if t['id'] in free else None
        if cur is None and t['id'] is not None:
            why = 'he stood down' if t['id'] in ban else (
                'he is not alive in my view' if t['id'] not in pos else 'he is not free')
        if now < t.get('since', now):
            t['since'] = now                         # a new match clock
        if cur is not None and now - t.get('since', now) > GRAB_HOLD_S:
            ban[cur] = now                           # a minute and no pickup: the next one tries
            free = [pid for pid in free if pid != cur]
            pick = [pid for pid in pick if pid != cur] or free
            cur = None
            why = 'a minute and no pickup'
        if cur is None and pick:
            cur = min(pick, key=lambda pid: (d(pid), pid))
        elif cur is not None and cur != me.player_id and me.player_id in free \
                and d(me.player_id) <= GRAB_PASS_M and level(me.player_id) \
                and not (d(cur) <= GRAB_PASS_M and level(cur)):
            why = 'I stand at the bomb and he does not (he is %.0f m from it in my view)' % d(cur)
            cur = me.player_id                       # I stand at the bomb and he does not: mine
    else:
        cur = t['id'] if t['id'] in pick else None
        if cur is None and pick:
            cur = min(pick, key=lambda pid: (d(pid), pid))
        elif cur is not None and cur != me.player_id and me.player_id in pick \
                and d(me.player_id) + GRAB_SWAP_M < d(cur):
            cur = me.player_id
    if cur != t['id']:
        _grab_note(me.player_id, t['id'], cur, why, now)
    if cur != t['id'] or 'since' not in t:
        t['since'] = now
    t['id'] = cur
    if cur == me.player_id:
        near = t['near']
        if d(cur) <= GRAB_NEAR_M and (not keeps or level(cur)):
            if near is None or near[0] != cur or now < near[1]:
                t['near'] = near = (cur, now)
            if now - near[1] > GRAB_GIVE_UP_S:
                ban[cur] = now                       # stand down; the next nearest takes it
                _grab_note(me.player_id, cur, None, '%.0f s at the bomb and no pickup: I stand down' % GRAB_GIVE_UP_S, now)
                t['id'] = t['near'] = None
                return None
        elif near is not None and near[0] == cur:
            t['near'] = None
        return 'grab'
    rest = [pid for pid in free if pid != cur]
    if rest and min(rest, key=lambda pid: (d(pid), pid)) == me.player_id:
        return 'cover'
    return None


def escort_mine(snap, holder, team):
    """True if I am the carrier's nearest teammate (the one escort of a carried bomb)."""
    me = snap.me
    best = min(((p.pos.dist2d(holder.pos), p.player_id) for p in snap.players
                if p.alive and p.team == team and p.player_id not in (me.player_id, holder.player_id)),
               default=None)
    return best is None or (me.pos.dist2d(holder.pos), me.player_id) < best


def plan(snap, persona, rng, sticky_id=None) -> Optional[Task]:
    """Pick the most sensible objective job for this bot, or None if there is nothing to do."""
    from . import switches
    me = snap.me
    objs = [o for o in snap.match.objectives if o.state != 'done']
    if not objs:
        return None
    team = me.team
    players = {p.player_id: p for p in snap.players}
    options = []   # (score, Task)

    def add(score, task):
        d = me.pos.dist2d(task.pos)
        score = score / (1.0 + d / 30.0)
        if task.obj_id == sticky_id:
            score *= 1.6
        options.append((score, task))

    carrying = me.carrying
    escorting = any(o.kind == ObjectiveKind.HOSTAGE and o.carrier == me.player_id for o in objs)

    for o in objs:
        k = o.kind
        if k == ObjectiveKind.DELIVER and _mine(o, team) and carrying:
            at = me.pos.dist2d(o.pos) <= o.radius
            add(20.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'deliver'))
        elif k == ObjectiveKind.EXTRACT and _mine(o, team) and escorting:
            add(18.0, Task('goto', o.pos, o.obj_id, o.radius, True, 'extract'))
        elif k == ObjectiveKind.PICKUP and not carrying:
            single = switches.on("single_grabber") and team != Team.NONE
            if o.carrier is None and _mine(o, team):
                role = grab_role(snap, o.pos, team) if single else 'grab'
                if role == 'grab':
                    at = me.pos.dist2d(o.pos) <= o.radius
                    add(9.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, False, 'grab'))
                elif role == 'cover':
                    add(5.0, Task('hold', o.pos, o.obj_id, COVER_M, False, 'cover the bomb'))
            elif o.carrier is not None and o.carrier != me.player_id:
                if single:
                    grab_reset(team)
                holder = players.get(o.carrier)
                if holder is not None and holder.team == team and team != Team.NONE:
                    if not single or escort_mine(snap, holder, team):
                        add(4.0, Task('follow', holder.pos, o.obj_id, 6.0, False, 'escort'))
                else:
                    add(7.0, Task('goto', o.pos, o.obj_id, 4.0, True, 'stop carrier'))
        elif k == ObjectiveKind.DISARM and _mine(o, team):
            at = me.pos.dist2d(o.pos) <= o.radius
            add(16.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'disarm'))
        elif k == ObjectiveKind.CONTROL_POINT:
            if o.owner != team:
                at = me.pos.dist2d(o.pos) <= o.radius
                add(8.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, False, 'capture'))
            else:
                add(1.5 + 2.0 * persona.patience, Task('hold', o.pos, o.obj_id, o.radius + 6.0, False, 'guard'))
        elif k == ObjectiveKind.HOSTAGE and _mine(o, team) and o.carrier is None:
            at = me.pos.dist2d(o.pos) <= o.radius
            add(8.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, False, 'hostage'))
        elif k == ObjectiveKind.REVIVE and _mine(o, team):
            at = me.pos.dist2d(o.pos) <= o.radius
            add(10.0, Task('interact' if at else 'goto', o.pos, o.obj_id, o.radius, True, 'revive'))
        elif k == ObjectiveKind.DEFEND and o.owner == team:
            # at most DEFENDERS teammates sit on their own base; the rest play forward (Clayton,
            # 2026-11-16: 72 % of bot time within 30 m of the two bases on Market Day)
            here = sum(1 for p in snap.players if p.alive and p.player_id != me.player_id and p.team == team
                       and p.pos.dist2d(o.pos) <= o.radius + 12.0)
            alone = switches.on("last_alive") and not any(
                p.alive and p.player_id != me.player_id and p.team == team for p in snap.players)
            if (here < DEFENDERS or not switches.on("base_cap")) and not alone:
                add(2.0 + 3.0 * persona.patience, Task('hold', o.pos, o.obj_id, o.radius + 8.0, False, 'defend'))

    if not options:
        return None
    options.sort(key=lambda t: -t[0])
    best_score, best = options[0]
    choice = None
    # Stick with the job already started unless something clearly better (or urgent) has come up.
    if sticky_id is not None and not best.urgent:
        for score, task in options:
            if task.obj_id == sticky_id and score >= best_score * 0.5:
                choice = task
                break
    # Fresh choice: mostly the best job, sometimes the second best, so a team does not all pile onto one thing.
    if choice is None and sticky_id is None and len(options) > 1 and not best.urgent and rng.random() < 0.25:
        choice = options[1][1]
    if choice is None:
        choice = best
    if switches.on("carrier_delivers") and (carrying or escorting):
        # FTB173: the bot holding the bomb (or walking a hostage) only delivers (or extracts):
        # scored by distance, a far site lost to defend or guard beside him (a patient sniper sat
        # on his own tent with the bomb for 45 s), and the sticky rule and the second-best draw
        # kept it there. Picked after the draws above, so every random draw stays the same.
        carried = [t for _, t in options if t.note in (('deliver',) if carrying else ('extract',))]
        if carried:
            return carried[0]
    if not carrying and not escorting:
        # FTB201: a team mate down in walking range comes first (the runner offers the job only to
        # the nearest living mate, with no enemy in sight), unless the job in hand is urgent
        revive = [t for _, t in options if t.note == 'revive']
        if revive and (choice.note == 'revive' or not choice.urgent):
            return revive[0]
        # FTB210: the team's one grabber goes for the bomb; defend or guard beside him does not
        # win on distance. After the draws above, as carrier_delivers.
        grab = [t for _, t in options if appointed(t, team)]
        if grab:
            return grab[0]
    return choice
