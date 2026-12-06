"""Text chat the way a 2013 PSP lobby typed it.

What the game has (from its own text and code strings): typed text chat in the
briefing room and lobby (R1, with /w whisper), headset voice chat (L1), and an
in-game taunt action. This module covers the typed chat and decides when to
press taunt. Whether typed chat reaches other players in an ad hoc game is for
the net side to confirm; if it does not, the lines are simply never sent.

Typing on a PSP means the on-screen keyboard, so nobody types mid-firefight.
A bot only "types" while dead, before a round or after one, lines are short,
they take a few seconds to appear, and most players hardly type at all.
"""
from typing import List, Optional, Tuple

MAX_CHARS = 48

LINES = {
    'hello': ['hey', 'sup', 'yo', 'hi', 'whats up', 'sup guys', 'hey all', 'yo yo', 'wassup', 'hola',
              'anyone got a mic', 'who has mic', 'mic?', 'good room', 'this map again lol', 'lets go',
              'i call sniper', 'no tubes plz', 'no noob tubes', 'host dont lag', 'who is host'],
    'start': ['gl', 'gl hf', 'glhf', 'lets go', 'rush', 'rush left', 'rush right', 'go go go', 'stay together',
              'dont camp', 'cover me', 'watch the sides', 'im sniping', 'follow me', 'push mid', 'lets get it'],
    'got_kill': ['lol', 'owned', 'pwned', 'rekt', 'sit down', 'too ez', 'ez', 'get on my level', 'u mad',
                 'u mad bro', 'boom', 'headshot', 'cya', 'later', 'thx for the kill', 'nice try', 'lmao',
                 'haha', 'stay down', 'outplayed', 'gotcha', 'easy'],
    'died': ['wtf', 'lol wut', 'lag', 'laggg', 'so much lag', 'bs', 'how', 'really', 'omg', 'ugh', 'nice shot',
             'ns', 'lucky', 'i shot u first', 'i had him', 'he was 1 shot', 'my bad', 'lol ok', 'come on',
             'smh', 'this lag tho', 'reloading..', 'psp froze lol'],
    'died_tube': ['noob tube', 'nice tube noob', 'tuber', 'lol tube', 'no skill', 'use a real gun',
                  'tubes are for noobs', 'wow tube'],
    'died_sniper': ['camper', 'stop camping', 'nice camp', 'sniper noob', 'come out and fight', 'hardscoper',
                    'lol camper', 'where is he'],
    'died_close': ['shotty noob', 'spray and pray', 'lucky spray', 'lol he rushed me', 'where did he come from'],
    'streak': ['im on fire', 'cant stop me', 'too good', 'who next', 'anyone else', 'lol this is easy',
               'swag', '1v1 me', 'yall are free'],
    'feeding': ['im so bad lol', 'cant hit anything', 'my aim is trash today', 'i need a new team',
                'help', 'they are everywhere', 'this team smh', 'warming up'],
    'team': ['bomb is mid', 'they are rushing', 'sniper on the roof', 'watch left', 'watch right', 'behind us',
             'need backup', 'cover the bomb', 'defend base', 'get the bomb', 'plant it', 'defuse', 'on me',
             'nice', 'nice shot', 'ty', 'thx', 'my bad', 'sry'],
    'over': ['gg', 'gg', 'ggs', 'gg wp', 'good game', 'rematch', 'again?', 'one more', 'gg all'],
    'won': ['gg', 'gg', 'gg ez', 'ggs', 'good game', 'too ez', 'get rekt', 'we own', 'lol gg', 'gg wp',
            'again?', 'rematch', 'same teams'],
    'lost': ['gg', 'gg', 'ggs', 'gg wp', 'good game', 'rematch', 'again', 'teams', 'fix teams', 'unfair teams',
             'lag', 'host advantage', 'one more', 'we had that', 'nt'],
}

# How much each persona talks (multiplies the bot's own roll) and which jabs it favours.
TALK = {'rusher': 1.2, 'sniper': 0.6, 'sneaker': 0.4, 'noobtuber': 1.3, 'camper': 0.6, 'objective': 0.9,
        'support': 0.8, 'flanker': 0.8, 'newbie': 1.1, 'tryhard': 1.5}


class Chatter:
    def __init__(self, persona, skill, rng):
        self.persona = persona
        self.skill = skill
        self.rng = rng
        # Most of a lobby is nearly silent; a couple of players never shut up.
        roll = rng.random()
        base = 0.03 if roll < 0.45 else (0.12 if roll < 0.85 else 0.4)
        self.chattiness = min(0.8, base * TALK.get(persona.key, 1.0))
        self.taunter = rng.random() < 0.15 + 0.4 * persona.aggression * (1.0 if persona.key != 'sneaker' else 0.2)
        self.typing_speed = rng.uniform(1.6, 3.5)        # characters a second on the on-screen keyboard
        self.style = rng.choice(['lower', 'lower', 'lower', 'caps', 'lazy', 'proper'])
        self.queue: List[Tuple[float, float, str, bool]] = []   # (ready time, expires, text, team only)
        self.next_allowed = 0.0
        self.kills_this_life = 0
        self.deaths_in_a_row = 0
        self.said = []

    # ------------------------------------------------------------- composing
    def _style(self, text):
        r = self.rng
        if self.style == 'caps' and r.random() < 0.6:
            text = text.upper()
        elif self.style == 'proper':
            text = text[0].upper() + text[1:]
        if self.style == 'lazy' or r.random() < 0.15:
            text = text.replace('you', 'u').replace('are', 'r').replace('please', 'plz').replace('to ', '2 ')
        # stretched endings and the odd fat-fingered letter
        if r.random() < 0.12 and text[-1].isalpha():
            text += text[-1] * r.randint(1, 3)
        if r.random() < 0.08 * (1.2 - self.skill.level) and len(text) > 4:
            i = r.randrange(1, len(text) - 1)
            text = text[:i] + text[i + 1] + text[i] + text[i + 2:]
        if r.random() < 0.1:
            text += r.choice(['!', '!!', '?', ' lol', ' xD', ' :)', ' -_-'])
        return text[:MAX_CHARS]

    def _say(self, now, pool, chance, team=False, urgent=False):
        r = self.rng
        if now < self.next_allowed or r.random() > chance:
            return
        options = [t for t in LINES[pool] if t not in self.said[-6:]] or LINES[pool]
        raw = r.choice(options)
        text = self._style(raw)
        delay = (0.6 if urgent else r.uniform(1.0, 2.5)) + len(text) / self.typing_speed
        self.queue.append((now + delay, now + delay + 14.0, text, team))
        self.said.append(raw)
        self.next_allowed = now + delay + r.uniform(6.0, 20.0)

    # ---------------------------------------------------------------- events
    def on_join(self, now):
        self._say(now, 'hello', self.chattiness * 1.5)

    def on_round_start(self, now):
        self._say(now, 'start', self.chattiness, team=self.rng.random() < 0.5)

    def on_round_end(self, now, won: Optional[bool]):
        pool = 'over' if won is None else ('won' if won else 'lost')
        self._say(now, pool, 0.25 + self.chattiness * 1.5, urgent=True)

    def on_kill(self, now) -> bool:
        """Returns True when the bot should hit the in-game taunt now."""
        self.kills_this_life += 1
        self.deaths_in_a_row = 0
        if self.kills_this_life == 3:
            self._say(now, 'streak', self.chattiness * 2.0)
        else:
            self._say(now, 'got_kill', self.chattiness * 0.5)
        return self.taunter and self.rng.random() < 0.3

    def on_death(self, now, killer_weapon_class: str = '', distance: float = 0.0):
        self.kills_this_life = 0
        self.deaths_in_a_row += 1
        if self.deaths_in_a_row >= 4:
            pool = 'feeding'
        elif killer_weapon_class == 'explosive':
            pool = 'died_tube'
        elif killer_weapon_class == 'sniper' or distance > 55.0:
            pool = 'died_sniper'
        elif distance and distance < 6.0 and self.rng.random() < 0.5:
            pool = 'died_close'
        else:
            pool = 'died'
        self._say(now, pool, self.chattiness * 1.6)

    def team_callout(self, now):
        self._say(now, 'team', self.chattiness * 0.6, team=True)

    # ------------------------------------------------------------------ output
    def poll(self, now, can_type: bool) -> Optional[Tuple[str, bool]]:
        """The next finished line as (text, team_only), or None. Only delivers while the bot can type."""
        self.queue = [q for q in self.queue if q[1] > now]
        if not can_type:
            return None
        for i, (ready, _expires, text, team) in enumerate(self.queue):
            if ready <= now:
                del self.queue[i]
                return text, team
        return None
