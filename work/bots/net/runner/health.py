"""A soldier's health the way FTB2 multiplayer keeps it (work/sp/data/characters.json and
docs/sp-data.md, single-player data thread):

- Points per body part, the same for every multiplayer character: head 7, torso 140, each limb
  21; no armor.
- A Hit's damage byte is damage x 2 and damage 1.0 = 14 points, so a Hit takes byte x 7 points.
- Damage to the head or a limb comes off that part first; only the excess carries to the torso
  (FUN_08a6e5f0). Head or torso at 0 kills. One head hit kills.
- Wire bytes (SealState 24-29) = the part's remaining fraction x 255:
  24 head, 25 torso, 26 part 5, 27 part 4, 28 part 2, 29 part 1.
"""
HEAD, TORSO = 0, 3
LIMBS = (5, 4, 2, 1)                       # wire order of fields 26-29
MAX = {HEAD: 7.0, TORSO: 140.0, 1: 21.0, 2: 21.0, 4: 21.0, 5: 21.0}
FIELD = {HEAD: 24, TORSO: 25, 5: 26, 4: 27, 2: 28, 1: 29}
POINTS_PER_BYTE = 7.0

# hit reaction variants per part and animation index 0/1/2 (work/sp/data/anim-tables.json
# "hit_reaction" rows in index order; their row names stand/crouch/prone are index 0/1/2)
REACTION_VARIANTS = {0: (2, 1, 1), 1: (2, 1, 1), 2: (1, 1, 1), 3: (2, 2, 1), 4: (1, 1, 1), 5: (1, 1, 1)}
STANCE_INDEX = {"crouch": 0, "stand": 1, "prone": 2}    # animation index (soldier_wire.anim_index)


class Body:
    def __init__(self):
        self.reset()

    def reset(self):
        self.hp = dict(MAX)

    @property
    def alive(self):
        return self.hp[HEAD] > 0 and self.hp[TORSO] > 0

    @property
    def fraction(self):
        """Overall health for the brain: the torso's share (a head hit kills outright)."""
        return max(0.0, self.hp[TORSO] / MAX[TORSO]) if self.alive else 0.0

    def hit(self, part, damage_byte):
        """Apply one Hit; returns the points taken."""
        return self.take(part if part in MAX else TORSO, damage_byte * POINTS_PER_BYTE)

    def take(self, part, points):
        points = max(0.0, points)
        if part == TORSO:
            self.hp[TORSO] = max(0.0, self.hp[TORSO] - points)
            return points
        left = self.hp[part]
        self.hp[part] = max(0.0, left - points)
        excess = points - left
        if part != HEAD and excess > 0:
            self.hp[TORSO] = max(0.0, self.hp[TORSO] - excess)
        return points

    def blast(self, fraction):
        """Explosion damage as a fraction of a full kill, taken by every part."""
        for p in MAX:
            self.hp[p] = max(0.0, self.hp[p] - fraction * MAX[p])

    def blast_points(self, points):
        """A blast taking the same points off every part (placed explosives)."""
        for p in MAX:
            self.hp[p] = max(0.0, self.hp[p] - points)

    def zero(self):
        for p in MAX:
            self.hp[p] = 0.0

    def byte(self, part):
        return max(0, min(255, int(round(255 * self.hp[part] / MAX[part]))))

    def fields(self):
        """[(field, byte)] for SealState 24-29."""
        return [(FIELD[p], self.byte(p)) for p in (HEAD, TORSO) + LIMBS]

    def lethal_part(self):
        return HEAD if self.hp[HEAD] <= 0 else TORSO


def reaction_index(part, stance, rng):
    """Hit reaction code = part x 24 + stance x 8 + variant."""
    st = STANCE_INDEX.get(stance, 0)
    p = part if part in REACTION_VARIANTS else TORSO
    return p * 24 + st * 8 + rng.randrange(REACTION_VARIANTS[p][st])
