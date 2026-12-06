"""Room names like the ones FTB2 hosts typed around 2013, in glyphs the game's font has.

The font was checked live (FTB242, Join list and game lobby): printable ASCII except $ { }, and
these others, sent as UTF-8: ¡ © « ® ° » ¿ À-Ï (not Ð) Ñ-Ö Ø-Ü ß à-ï ñ-ö ø-ü ÿ ™ €. Anything
else (★ ♥ ± ¥ ×, Greek, Cyrillic ...) is skipped or ends the name. Colour codes do not work in
names. A name starting with "_" would be looked up as a string id, and "#" starts the game's
text codes, so neither is used.

    gen = RoomNameGenerator(rng)
    gen.name(mission)        # str; encode with encode(name)
"""
import random
from typing import Optional

MAX_LEN = 22                     # characters
MAX_BYTES = 30                   # UTF-8 bytes

_ASCII = set(chr(c) for c in range(0x20, 0x7F)) - set('${}#%')
_LATIN = set('¡©«®°»¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÑÒÓÔÕÖØÙÚÛÜßàáâãäåæçèéêëìíîïñòóôõöøùúûüÿ™€')
DRAWABLE = frozenset(_ASCII | _LATIN)

# letters swapped for an accented look-alike (the "ÞëÅtH" era, with the glyphs that exist)
ACCENT = {'a': 'åäâà', 'A': 'ÅÄÂ', 'e': 'ëéê', 'E': 'ËÉ', 'i': 'ïí', 'I': 'ÏÍ', 'o': 'øöô', 'O': 'ØÖ',
          'u': 'üú', 'U': 'Ü', 'n': 'ñ', 'N': 'Ñ', 'c': 'ç', 'C': 'Ç', 'y': 'ÿ', 'B': 'ß'}

TAG_WRAPS = ['[{t}]', '[{t}]', '={t}=', '-={t}=-', '|{t}|', '{{t}}', '<{t}>', '~{t}~', '({t})', '.:{t}:.',
             'x{t}x', '«{t}»', '»{t}«', '*{t}*', '^{t}^', '{t}™', '{t}®', '©{t}', '[{t}]™', '~*{t}*~']
# what the room is, with a word or two about it
PHRASES = ['Pubs', 'pubs', 'Pub Room', 'scrims', 'Scrims', 'clan match', 'Clan War', 'Recruiting',
           'recruiting', 'Tryouts', 'tryouts', 'chill', 'chill room', 'Chill Room', 'no noobs', 'No Noobs',
           'Pros Only', 'pros only', 'no tk', 'no tk plz', 'NO TKers', 'no launchers', 'NO LAUNCHERS',
           'no nades', 'snipers only', 'Snipers Only', 'pistols only', 'shotguns only', 'knife fight',
           'old school', 'Old School', 'real socom', 'REAL SOCOM', 'come get some', 'join up', 'all welcome',
           'anyone', 'for fun', 'fun games', 'no rules', 'quick games', 'rush', 'RUSH', 'no camping',
           'no spawn killing', 'GG only', 'friends', 'family room', 'late night', 'after school',
           '1v1 me', '4v4', '6v6', '8v8', '2v2', 'need 2 more', 'need 4', 'skill room', 'try hards',
           'socom 4 life', 'SOCOM 4 LIFE', 'Zipper ftw', 'best of 3', 'ranked', 'practice', 'training']
LOOSE = ['come play', 'lets go', 'u scared?', 'think u good', 'hide n seek', 'just vibin', 'no hackers',
         'no glitchers', 'no lag', 'good conn only', 'mic required', 'headsets on', 'talk trash',
         'win or go home', 'dont be mad', 'cant touch this', 'pwnage', 'owned', 'pain', 'Welcome!',
         '¡¡Join!!', '¿1v1?', 'come on in', 'all maps', 'rotation', 'any mode', 'fast rounds']
SHORT_MAP = {'Market Day': ['MD', 'Market Day', 'market'], 'Thin Ice': ['Thin Ice', 'TI', 'thin ice'],
             'Silent Canyon': ['Silent Canyon', 'SC', 'canyon'], 'Rockslide': ['Rockslide', 'rock'],
             'Bad Habit': ['Bad Habit', 'BH'], 'Getaway': ['Getaway'], "Frosty's Revenge": ['Frosty', 'frosty'],
             'Cutoff': ['Cutoff'], 'Rift': ['Rift'], 'Surge': ['Surge'], 'Tripwire': ['Tripwire'], 'Siege': ['Siege']}
MAP_PHRASES = ['{m} 24/7', '{m} only', '{m} ONLY', 'all {m}', '{m} all day', '{m} rotation', '{m} pubs',
               '{m} scrims', '{m} 4 life', 'only {m}', '{m} no noobs', '{m}!!!']
MODE_PHRASES = {'SUPPRESSION': ['supp', 'Suppression', 'TDM'], 'DEMOLITION': ['demo', 'Demo', 'DEMO'],
                'TARGET': ['target'], 'EXTRACTION': ['extraction', 'hostage'], 'CAPTURETHEFLAG': ['intel grab'],
                'CONTROL': ['tug of war'], 'FREEFORALL': ['FFA', 'free for all']}
DECOR = [('', ''), ('', ''), ('', ''), ('', ''), ('«', '»'), ('»', '«'), ('*', '*'), ('**', '**'), ('~', '~'),
         ('~*', '*~'), ('-', '-'), ('-=', '=-'), ('.:', ':.'), ('^^', '^^'), ('|', '|'), ('°', '°'),
         ('°°', '°°'), ('¡', '!'), ('xXx ', ' xXx'), ('', ' ™'), ('', '!!'), ('', '!!!'), ('', ' :)'), ('', ' :D'),
         ('', ' ;)'), ('', ' XD'), ('', ' >:)'), ('', ' <3'), ('', ' ^_^'), ('', ' -_-')]


def drawable(text: str) -> bool:
    return bool(text) and all(ch in DRAWABLE for ch in text) and not text.startswith('_')


def encode(text: str) -> bytes:
    return text.encode('utf-8')


class RoomNameGenerator:
    def __init__(self, rng: Optional[random.Random] = None, names=None):
        self.rng = rng or random.Random()
        if names is None:
            try:
                from brain.names import NameGenerator, CLAN
                names = NameGenerator(self.rng, max_len=14)
                self.clans = list(CLAN)
            except Exception:                   # noqa: BLE001  (lobbies run without the brain too)
                names = None
                self.clans = ['KoS', 'SOG', 'RiP', 'TKO', 'DoA', 'FTB', 'MiA', 'LoD']
        else:
            from brain.names import CLAN
            self.clans = list(CLAN)
        self.names = names
        self.taken = set()

    # -- pieces ------------------------------------------------------------------------------
    def _player(self):
        if self.names is not None:
            return self.names.name()
        r = self.rng
        return r.choice(['Tango', 'Viper', 'Ghost', 'Reaper', 'Jake', 'Mike']) + r.choice(['21', '07', '99', ''])

    def _tag(self):
        from .crowd_rooms import kept_tag             # FTB311: mostly the kept clans' tags (a styled one as it is)
        kept = kept_tag(self.rng)
        if kept and not kept.isalnum():
            return kept
        return self.rng.choice(TAG_WRAPS).format(t=kept or self.rng.choice(self.clans))

    def _accent(self, text, share=0.35):
        r = self.rng
        return ''.join(r.choice(ACCENT[ch]) if ch in ACCENT and r.random() < share else ch for ch in text)

    def _case(self, text):
        r = self.rng.random()
        if r < 0.12:
            return text.upper()
        if r < 0.22:
            return text.lower()
        return text

    # -- names -------------------------------------------------------------------------------
    def raw(self, map_name='', mode=''):
        r = self.rng
        kind = r.choices(['default', 'tag_phrase', 'map', 'mode', 'loose', 'player_phrase', 'styled'],
                         weights=[30, 22, 14, 6, 10, 8, 10])[0]
        if kind == 'default':                   # what the game fills in: "<profile>'s Game"
            return self._player() + "'s Game"
        if kind == 'tag_phrase':
            return self._tag() + ' ' + r.choice(PHRASES)
        if kind == 'map' and map_name in SHORT_MAP:
            text = r.choice(MAP_PHRASES).format(m=r.choice(SHORT_MAP[map_name]))
            return (self._tag() + ' ' + text) if r.random() < 0.3 else self._case(text)
        if kind == 'mode' and mode in MODE_PHRASES:
            return self._case(r.choice(MODE_PHRASES[mode]) + ' ' + r.choice(['only', 'room', 'pubs', '24/7', 'all day']))
        if kind == 'player_phrase':
            return self._player() + ' ' + r.choice(['room', 'pubs', 'n friends', 'vs all', 'house', 'world'])
        if kind == 'styled':
            word = r.choice(['Shadow', 'Ninja', 'Elite', 'Ghost', 'Reaper', 'Venom', 'Chaos', 'Legend', 'Savage',
                             'Deadly', 'Silent', 'Phantom', 'Assassin', 'Sniper', 'Clan', 'Seal', 'Mercs'])
            word = self._accent(word, 0.6)
            pre, post = r.choice(DECOR[4:])
            return pre + word + ' ' + r.choice(['pubs', 'room', 'only', 'clan', 'squad', 'crew', 'zone']) + post
        pre, post = r.choice(DECOR)
        return pre + self._case(r.choice(LOOSE)) + post

    def name(self, map_name='', mode=''):
        """One room name nobody else in the list has."""
        for _ in range(200):
            text = self.raw(map_name, mode).strip()
            if self.rng.random() < 0.08 and not text.endswith("'s Game"):
                text = self._accent(text, 0.25)
            if (len(text) <= MAX_LEN and len(encode(text)) <= MAX_BYTES and drawable(text)
                    and text.lower() not in self.taken):
                self.taken.add(text.lower())
                return text
        text = self._player() + "'s Game"
        self.taken.add(text.lower())
        return text

    def release(self, text):
        self.taken.discard(text.lower())
