"""One role table per team: who plays which role, with caps that shrink with the team.

The bots of one team in this process share it, like the grab table in objectives.py. Nothing in
it crosses teams. Human teammates and bots of another process hold no entry: they count as
teammates alive, never as holders of a role.

    t = role_table.table(team)
    if t.room(pid, 'camper', role_table.caps(alive, bomb)):
        t.take(pid, 'camper')

Times are never compared between bots (each brain runs on its own clock); whatever is timed is
kept per bot.
"""

ROLES = ('rusher', 'flanker', 'carrier', 'planter', 'defuser', 'escort', 'defender', 'support',
         'sniper', 'camper')

# the bomb as one team sees it
BOMB_NONE = 'none'                  # the mode has no bomb, or the round's bomb is done
BOMB_FREE = 'free'                  # lying on the ground
BOMB_OURS = 'ours'                  # a teammate carries it (this bot included)
BOMB_THEIRS = 'theirs'              # an enemy carries it
BOMB_PLANTED_OURS = 'planted_ours'      # we planted it at their base: guard it
BOMB_PLANTED_THEIRS = 'planted_theirs'  # they planted it at our base: defuse it

DEFUSE_SWAP_M = 5.0     # the defuser stays the defuser unless a teammate is this much nearer
NO_CARRIER_S = 1.5      # a lying bomb without a bot on it this long: the nearest bot takes it
CARRIER_KEEP_S = 60.0   # carrier_keeps: the bot that took it so keeps it this long, then rests
CARRIER_REST_S = 20.0   # and is not the one to take it again for this long

_tables = {}            # team value -> RoleTable


def caps(alive, bomb=BOMB_NONE, base=True):
    """How many of a team with `alive` players alive may hold each role at once.
    base: the team has a base to defend in this mode."""
    n = max(0, int(alive))
    many = n > 1
    return {
        'rusher': n,
        'flanker': max(1, n // 3) if many else 0,
        'support': max(1, n // 3) if many else 0,
        'sniper': (2 if n >= 6 else 1) if many else 0,
        'camper': n // 4 if n > 3 else 0,
        # a planted bomb of ours is guarded by everyone left; otherwise two at the base at most
        'defender': n if bomb == BOMB_PLANTED_OURS else (min(2, n // 2) if base and many else 0),
        'carrier': 1 if bomb in (BOMB_FREE, BOMB_OURS) and n else 0,
        'planter': 1 if bomb == BOMB_OURS and n else 0,
        'defuser': 1 if bomb == BOMB_PLANTED_THEIRS and n else 0,
        'escort': 1 if bomb in (BOMB_FREE, BOMB_OURS, BOMB_PLANTED_THEIRS) and many else 0,
    }


class RoleTable:
    def __init__(self):
        self.members = set()   # the bots of this process alive on the team
        self.held = {}         # player id -> role
        self.order = []        # ids, oldest holder of its current role first
        self.defuser = None    # who goes to the planted bomb
        self.gap = {}          # player id -> that bot's clock when it first saw the bomb unclaimed
        self.rest = {}         # player id -> that bot's clock when it gave up a bomb it took so

    # ------------------------------------------------------------------ claims
    def join(self, pid):
        self.members.add(pid)

    def quit(self, pid):
        """The bot died or left: no role, no say in the bomb's rules."""
        self.members.discard(pid)
        if pid in self.held:
            del self.held[pid]
            self.order.remove(pid)
        if self.defuser == pid:
            self.defuser = None
        self.gap.pop(pid, None)
        self.rest.pop(pid, None)

    def take(self, pid, role):
        self.members.add(pid)
        if self.held.get(pid) == role:
            return
        if pid in self.held:
            self.order.remove(pid)
        self.held[pid] = role
        self.order.append(pid)

    def take_over(self, pid, role):
        """pid holds `role` and nobody else does (the bomb's rules name one carrier, one
        defuser, one escort): whoever held it before is left without a role and picks again."""
        for other in [p for p in self.order if self.held[p] == role and p != pid]:
            del self.held[other]
            self.order.remove(other)
        self.take(pid, role)

    def prune(self, alive_ids):
        """Drop the bots that are not among the living (dead, left, swapped out)."""
        for pid in [p for p in self.members if p not in alive_ids]:
            self.quit(pid)

    def role_of(self, pid):
        return self.held.get(pid)

    def holders(self, role):
        return [p for p in self.order if self.held[p] == role]

    def count(self, role, skip=None):
        return sum(1 for p, r in self.held.items() if r == role and p != skip)

    def room(self, pid, role, cap):
        """May pid hold `role` under these caps? (its own entry does not count against it)"""
        return self.count(role, skip=pid) < cap.get(role, 0)

    def over(self, pid, cap):
        """True when the team shrank under pid's role: the newest holders beyond the cap go."""
        role = self.held.get(pid)
        if role is None:
            return False
        return self.holders(role).index(pid) >= cap.get(role, 0)

    def counts(self):
        out = {}
        for r in self.held.values():
            out[r] = out.get(r, 0) + 1
        return out

    # --------------------------------------------------------- the bomb's rules
    def unclaimed(self, pid, now, pos, bomb, banned=()):
        """A bomb lies free and no bot of this table is its carrier. After NO_CARRIER_S on this
        bot's clock the nearest bot takes it (one that is not standing down from the grab, if
        there is one). pos: player id -> point, for the living bots of the table. True when
        pid is that bot."""
        held = self.holders('carrier')
        if held == [pid] and pid in self.gap and _keeps():
            # FTB288: this bot took the bomb because nobody of the table had it. The grab job
            # may still name a player outside the table (the human, a bot of another process):
            # without this the bot was a carrier for 1 s, an escort for 1.5 s, a carrier again,
            # every 2.7 s for as long as the bomb lay there
            t0 = self.gap[pid]
            if 0.0 <= now - t0 < CARRIER_KEEP_S:
                return True
            self.gap.pop(pid, None)
            self.rest[pid] = now                     # a minute and no pickup: another goes
            return False
        if held:
            self.gap.pop(pid, None)
            return False
        r = self.rest.get(pid)
        if r is not None and _keeps():
            if 0.0 <= now - r < CARRIER_REST_S:
                return False
            del self.rest[pid]
        t0 = self.gap.setdefault(pid, now)
        if now < t0:
            self.gap[pid] = t0 = now
        if now - t0 < NO_CARRIER_S:
            return False
        ids = [p for p in pos if p not in banned] or list(pos)
        return bool(ids) and min(ids, key=lambda p: (pos[p].dist2d(bomb), p)) == pid

    def defuse_duty(self, pid, pos, bomb):
        """'defuser', 'escort' or None for pid when the enemy's bomb sits at our base. pos:
        player id -> point for the living bots of the table. The nearest bot defuses and stays
        the defuser unless another is DEFUSE_SWAP_M nearer; the bot nearest to him escorts."""
        if pid not in pos:
            return None

        def d(p):
            return pos[p].dist2d(bomb)

        best = min(pos, key=lambda p: (d(p), p))
        cur = self.defuser if self.defuser in pos else None
        if cur is None or d(best) + DEFUSE_SWAP_M < d(cur):
            cur = best
        self.defuser = cur
        if cur == pid:
            return 'defuser'
        rest = [p for p in pos if p != cur]
        if rest and min(rest, key=lambda p: (pos[p].dist2d(pos[cur]), p)) == pid:
            return 'escort'
        return None


def _keeps():
    try:
        from . import switches
        return switches.on("carrier_keeps")
    except ImportError:
        return True


def table(team):
    return _tables.setdefault(getattr(team, 'value', team), RoleTable())


def reset(team=None):
    """Forget every entry (a new match, tests)."""
    if team is None:
        _tables.clear()
    else:
        _tables.pop(getattr(team, 'value', team), None)
