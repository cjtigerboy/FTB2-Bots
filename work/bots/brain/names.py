"""Player names that look like a real FTB2 lobby around 2013.

House style is the xXxGAMERxXx era: wrapped names, clan tags, leetspeak, lazy
caps, birth years and SOCOM references, mixed so no two lobbies look alike.
Every name is built from word lists in this file, so nothing off-colour comes
out, and no name ever reads as "bot".

    gen = NameGenerator(rng)
    gen.lobby(16)        # 16 unique names, a few sharing clan tags
"""
import random
import re
from typing import List, Optional

MAX_LEN = 16
# Characters the generator will use. Letters, digits and a few separators every
# PSP nickname field accepts. `plain=True` drops the brackets and equals signs.
ALLOWED = re.compile(r'^[A-Za-z0-9_\-.\[\]= ]+$')
PLAIN = re.compile(r'^[A-Za-z0-9_\-]+$')

TOUGH = ['Sniper', 'Killer', 'Reaper', 'Ghost', 'Shadow', 'Viper', 'Venom', 'Phantom', 'Hunter', 'Savage',
         'Assassin', 'Ninja', 'Demon', 'Beast', 'Havoc', 'Chaos', 'Rogue', 'Outlaw', 'Bandit', 'Raptor',
         'Cobra', 'Wolf', 'Hawk', 'Falcon', 'Dragon', 'Tiger', 'Panther', 'Scorpion', 'Spartan', 'Titan',
         'Legend', 'Hitman', 'Slayer', 'Striker', 'Soldier', 'Warrior', 'Rebel', 'Maverick', 'Psycho',
         'Joker', 'Menace', 'Mayhem', 'Fury', 'Blaze', 'Storm', 'Thunder', 'Frost', 'Toxic', 'Nitro',
         'Bullet', 'Trigger', 'Deadeye', 'Stalker', 'Wraith', 'Specter', 'Vandal', 'Nomad', 'Zero', 'Ace']
SOCOM = ['SEAL', 'Seal', 'Recon', 'Bravo', 'Delta', 'Alpha', 'Tango', 'Frogman', 'Trident', 'Navy', 'Merc',
         'SpecOps', 'Socom', 'Fireteam', 'Sandman', 'Lonestar', 'Jester', 'Bronco', 'Killjoy', 'Wraith',
         'Specter', 'Claymore', 'Frag', 'M4A1', 'AK47', 'M16', 'Ghillie', 'Sentry', 'Medic', 'Pointman',
         'Operator', 'Commando', 'Ranger', 'Marine', 'Gunner', 'Breacher', 'Overwatch', 'Blackout', 'NVG']
SLANG = ['Killa', 'Killah', 'Snipa', 'Snipez', 'Soulja', 'Gangsta', 'Playa', 'Assasin', 'Ninjah', 'Beazt',
         'Skillz', 'Killz', 'Pwnz', 'Ownage', 'Haxor', 'Swag', 'Swagg', 'YOLO', 'MLG', 'NoScope',
         'QuickScope', 'Headshot', 'HeadShotz', 'Trickshot', 'Clutch', 'Tryhard', 'Sweaty', 'Camper',
         'Rusher', 'Noobtuber', 'Pro', 'Leet', 'Epic', 'Legit', 'Boss', 'King', 'Kid', 'Kidd', 'Boi',
         'Dawg', 'Homie', 'Thug', 'Hustla', 'Baller', 'Champ', 'Goon', 'Monsta', 'Wreckage', 'Carnage']
ADJ = ['Silent', 'Dark', 'Deadly', 'Lethal', 'Crazy', 'Mad', 'Evil', 'Sick', 'Ill', 'Dirty', 'Lucky',
       'Angry', 'Lazy', 'Sneaky', 'Fatal', 'Rapid', 'Frozen', 'Burnt', 'Lone', 'Swift', 'Twisted', 'Iron',
       'Black', 'Red', 'Blue', 'Golden', 'Stealth', 'Hyper', 'Ultra', 'Mega', 'Super', 'Uber', 'Dank',
       'True', 'Real', 'Pure', 'Raw', 'Wild', 'Savage', 'Royal', 'Elite', 'Prime', 'Toxic', 'Cold']
NOUN = ['Killer', 'Sniper', 'Ninja', 'Soldier', 'Assassin', 'Hunter', 'Shooter', 'Warrior', 'Reaper',
        'Shadow', 'Ghost', 'Wolf', 'Dragon', 'Demon', 'Knight', 'Samurai', 'Pirate', 'Monkey', 'Panda',
        'Taco', 'Waffle', 'Pickle', 'Cookie', 'Muffin', 'Potato', 'Penguin', 'Llama', 'Turtle', 'Chicken',
        'Bacon', 'Nugget', 'Hobo', 'Grandpa', 'Wizard', 'Viking', 'Gamer', 'Legend', 'Machine', 'Bullet']
FIRST = ['Mike', 'Chris', 'Josh', 'Jake', 'Tyler', 'Austin', 'Brandon', 'Kyle', 'Cody', 'Zach', 'Nick',
         'Matt', 'Ryan', 'Justin', 'Kevin', 'Tony', 'Danny', 'Alex', 'Andrew', 'Jordan', 'Dylan', 'Ethan',
         'Logan', 'Hunter', 'Trevor', 'Derek', 'Marcus', 'Carlos', 'Luis', 'Jose', 'Miguel', 'Angel',
         'Diego', 'Jesse', 'Eric', 'Sean', 'Scott', 'Travis', 'Blake', 'Chase', 'Colby', 'Dustin',
         'Jared', 'Corey', 'Shane', 'Devin', 'Tristan', 'Gabe', 'Ricky', 'Bobby', 'Timmy', 'Joey',
         'Sarah', 'Ashley', 'Jess', 'Kayla', 'Megan', 'Brit', 'Sam', 'Max', 'Ben', 'Will', 'Jay', 'DJ', 'TJ', 'AJ', 'CJ', 'JR']
TITLE = ['Sgt', 'Cpl', 'Pvt', 'Lt', 'Cpt', 'Maj', 'Col', 'Gen', 'Cmdr', 'Dr', 'Mr', 'Sir', 'Lil', 'Big',
         'Da', 'El', 'The', 'iTz', 'Its', 'Im', 'oG', 'Yung', 'King', 'Lord', 'Agent', 'Chief']
PLACE = ['NYC', 'ATL', 'CALI', 'TX', 'FLA', 'CHI', 'LA', 'PHX', 'DTX', 'SoCal', 'NorCal', 'Jersey', 'Philly',
         'Bronx', 'Bama', 'Ohio', 'UK', 'USA', 'MEX', 'PR', 'CAN']
CLAN = ['SOG', 'KoS', 'uS', 'DoA', 'RiP', 'TKO', 'x7', 'FTB', 'NVY', 'MiA', 'LoD', 'KIA', 'RoK', 'DTA', 'oG',
        'zR', 'EvO', 'SoK', 'vK', 'TxS', 'HxC', 'SnD', 'ViP', 'MoB', 'AoD', 'UnR', 'iLL', 'HiT', 'WaR', 'XiL',
        'Ke', 'sS', 'TsF', 'BsK', 'GoW', 'D3', 'L7', 'S2', 'F2', 'SiK']
NUMS = ['1', '2', '3', '7', '11', '12', '13', '17', '21', '22', '23', '24', '27', '33', '42', '45', '55',
        '66', '77', '88', '99', '00', '01', '07', '101', '117', '123', '300', '360', '619', '714', '808',
        '2k13', '2k12', '2013', '4life', '4ever', 'x2', 'v2', '94', '95', '96', '97', '98', '99', '2000', '2001']
WRAPS = [('xXx', 'xXx'), ('xXx', 'xXx'), ('xXx', 'xXx'), ('xX', 'Xx'), ('xX', 'Xx'), ('Xx', 'xX'),
         ('XxX', 'XxX'), ('xX_', '_Xx'), ('xXx_', '_xXx'), ('x', 'x'), ('X', 'X'), ('oOo', 'oOo'),
         ('o0', '0o'), ('ii', 'ii'), ('II', 'II'), ('zZ', 'Zz'), ('-=', '=-'), ('=', '='), ('_', '_'),
         ('__', '__'), ('-', '-'), ('.', '.'), ('vV', 'Vv'), ('lXl', 'lXl'), ('xI', 'Ix'), ('Ix', 'xI')]
LEET = {'a': '4', 'e': '3', 'i': '1', 'o': '0', 's': '5', 't': '7'}
BLOCKED = ('bot', 'npc', 'cpu', 'ai_', '_ai')


class NameGenerator:
    def __init__(self, rng: Optional[random.Random] = None, max_len: int = MAX_LEN, plain: bool = False):
        self.rng = rng or random.Random()
        self.max_len = max_len
        self.plain = plain
        self.taken = set()

    # ------------------------------------------------------------ word tricks
    def _word(self):
        r = self.rng
        pool = r.choices([TOUGH, SOCOM, SLANG, NOUN, FIRST], weights=[30, 16, 22, 10, 12])[0]
        return r.choice(pool)

    def _leet(self, word, amount=0.6):
        r = self.rng
        out = []
        for ch in word:
            sub = LEET.get(ch.lower())
            out.append(sub if sub and r.random() < amount else ch)
        return ''.join(out)

    def _caps(self, word):
        """How kids actually typed them."""
        r = self.rng
        roll = r.random()
        if roll < 0.50:
            return word
        if roll < 0.68:
            return word.upper()
        if roll < 0.84:
            return word.lower()
        if roll < 0.92:
            return ''.join(c.upper() if i % 2 == 0 else c.lower() for i, c in enumerate(word))   # SnIpEr
        return ''.join(c.lower() if i % 2 == 0 else c.upper() for i, c in enumerate(word))       # sNiPeR

    def _misspell(self, word):
        r = self.rng
        roll = r.random()
        low = word.lower()
        if roll < 0.25 and low.endswith('er'):
            return word[:-2] + r.choice(['a', 'ah', 'uh', 'r', '3r'])
        if roll < 0.45 and low.endswith('s'):
            return word[:-1] + 'z'
        if roll < 0.60:
            return word + r.choice(['z', 'x', 'zz', 'y', 'ie'])
        if roll < 0.75 and 'ck' in low:
            return word.replace('ck', 'k').replace('CK', 'K')
        if roll < 0.9 and len(word) > 4:
            i = r.randrange(1, len(word) - 1)       # doubled letter: Sniiper, Kiiller
            return word[:i] + word[i] + word[i:]
        return word

    def _sep(self):
        return self.rng.choices(['', '_', '-', '.', 'x', 'X'], weights=[50, 25, 8, 5, 6, 6])[0]

    # --------------------------------------------------------------- patterns
    def _wrapped(self):
        r = self.rng
        left, right = r.choice(WRAPS)
        core = self._word()
        if r.random() < 0.3:
            core = self._leet(core)
        elif r.random() < 0.2:
            core = self._misspell(core)
        if r.random() < 0.45:
            core = core.upper()
        if r.random() < 0.15:
            core += r.choice(NUMS)
        return left + core + right

    def _two_words(self):
        r = self.rng
        a = r.choice(ADJ + TOUGH[:20])
        b = r.choice(NOUN + SLANG[:12] + SOCOM[:8])
        name = a + self._sep() + b
        return self._caps(name) if r.random() < 0.4 else name

    def _word_number(self):
        r = self.rng
        w = self._word()
        if r.random() < 0.3:
            w = self._misspell(w)
        if r.random() < 0.25:
            w = self._leet(w, 0.5)
        return self._caps(w) + r.choice(['', '', '_', '-']) + r.choice(NUMS)

    def _real_name(self):
        r = self.rng
        first = r.choice(FIRST)
        roll = r.random()
        if roll < 0.35:
            return self._caps(first) + r.choice(['', '_', '']) + r.choice(NUMS[-8:] + ['13', '12', '23', '07'])
        if roll < 0.55:
            return r.choice(TITLE) + r.choice(['', '_', '']) + first
        if roll < 0.75:
            return first + self._sep() + r.choice(NOUN + SLANG[:10])
        if roll < 0.88:
            return r.choice(PLACE) + self._sep() + first
        return first.lower() + first.lower()[-1] * r.randint(1, 3) + r.choice(['', '1', '12', '13'])

    def _titled(self):
        r = self.rng
        w = self._word()
        title = r.choice(TITLE)
        sep = r.choice(['', '_', '.', '']) if title not in ('iTz', 'Its', 'Im') else r.choice(['', '_'])
        return title + sep + w

    def _leet_word(self):
        r = self.rng
        w = r.choice(TOUGH + SLANG + NOUN)
        if r.random() < 0.4:
            w = r.choice(ADJ) + w
        out = self._leet(w, 0.85)
        return out.upper() if r.random() < 0.4 else out

    def _socom(self):
        r = self.rng
        s = r.choice(SOCOM)
        roll = r.random()
        if roll < 0.3:
            return s + self._sep() + r.choice(TOUGH + SLANG[:14])
        if roll < 0.55:
            return r.choice(ADJ + TOUGH[:12]) + self._sep() + s
        if roll < 0.75:
            return s + r.choice(['', '_']) + r.choice(NUMS)
        if roll < 0.88:
            return r.choice(['S2', 'S1', 'FTB', 'FTB2', 'Socom', 'SOCOM']) + r.choice(['vet', 'Vet', '_Vet', 'Legend', 'King', 'Pro', 'Kid', 'God'])
        return r.choice(TITLE[:10]) + r.choice(['', '.', '_']) + s

    def _silly(self):
        r = self.rng
        return r.choice([
            lambda: r.choice(ADJ) + r.choice(NOUN[17:31]),
            lambda: 'i' + r.choice(['Snipe', 'Kill', 'Camp', 'Rush', 'Own', 'Pwn', 'Shoot', 'Frag']) + r.choice(['U', 'You', 'Noobs', 'Kids', 'Campers', '4Fun']),
            lambda: r.choice(['Ur', 'Your', 'Yo']) + r.choice(['Dead', 'Mom', 'Dad', 'Next', 'Done', 'Toast']) + r.choice(['', '', 'Kid', 'Lol', 'xD']),
            lambda: r.choice(['Dont', 'Cant', 'Plz']) + r.choice(['ShootMe', 'KillMe', 'SeeMe', 'CampBro', 'NadeMe', 'TeamKill']),
            lambda: r.choice(NOUN[17:31]) + r.choice(['Man', 'Boy', 'Lord', 'King', 'Master', 'Slayer']),
            lambda: r.choice(['Get', 'U_Got', 'Just']) + r.choice(['Rekt', 'Owned', 'Pwned', 'Sniped', 'Wrecked', 'Clapped']),
        ])()

    PATTERNS = [('_wrapped', 30), ('_two_words', 13), ('_word_number', 14), ('_real_name', 11),
                ('_titled', 7), ('_leet_word', 7), ('_socom', 11), ('_silly', 7)]

    # ----------------------------------------------------------------- public
    def _tagged(self, tag, base):
        r = self.rng
        fmt = r.choice(['[{t}]{n}', '[{t}]{n}', '{t}_{n}', '{t}-{n}', '={t}={n}', '{t}.{n}', 'x{t}x{n}', '{t}{n}'])
        if self.plain:
            fmt = r.choice(['{t}_{n}', '{t}-{n}', '{t}{n}', 'x{t}x{n}'])
        return fmt.format(t=tag, n=base)

    def _ok(self, name):
        if not (3 <= len(name) <= self.max_len):
            return False
        if not (PLAIN if self.plain else ALLOWED).match(name):
            return False
        low = name.lower()
        if any(b in low for b in BLOCKED):
            return False
        return low not in self.taken

    def name(self, clan: Optional[str] = None) -> str:
        """One new unique name. `clan` puts a clan tag on it."""
        r = self.rng
        funcs = [getattr(self, f) for f, _ in self.PATTERNS]
        weights = [w for _, w in self.PATTERNS]
        for _ in range(400):
            base = r.choices(funcs, weights=weights)[0]()
            name = self._tagged(clan, base) if clan else base
            if self._ok(name):
                self.taken.add(name.lower())
                return name
        # Could not fit (very short limit): fall back to a short word and number.
        for _ in range(400):
            name = (r.choice(FIRST) + r.choice(NUMS))[:self.max_len]
            if self._ok(name):
                self.taken.add(name.lower())
                return name
        raise RuntimeError('could not make a unique name within %d characters' % self.max_len)

    def reserve(self, name: str):
        """Mark a name as taken (the human player's, for instance)."""
        self.taken.add(name.lower())

    def lobby(self, count: int) -> List[str]:
        """Names for a whole room. A few players share a clan tag, like friends who joined together."""
        r = self.rng
        clans = []
        left = count
        while left >= 4 and r.random() < 0.65 and len(clans) < 3:
            size = r.randint(2, min(4, left - 1))
            clans.append((r.choice(CLAN), size))
            left -= size
        names = []
        for tag, size in clans:
            names.extend(self.name(clan=tag) for _ in range(size))
        names.extend(self.name() for _ in range(count - len(names)))
        r.shuffle(names)
        return names
