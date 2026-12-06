"""Bot library API: one FTB2 bot as an object another program can run.

    import threading
    from botlib import BotClient
    stop = threading.Event()
    bot = BotClient(index=3, name="xXSniperXx", team="terr")   # 127.0.1.3, random MAC
    t = threading.Thread(target=bot.run, args=(stop,)); t.start()
    ...
    stop.set(); t.join()

No globals, no fixed address (index 1..254 -> 127.0.1.index), no fixed paths
(logs go under log_dir, default work/re/capture/hunt-<time>-<index>). See
docs/net-interface.md, section "bot library API".
"""

import random
import threading
import time
from pathlib import Path

from runner import bot_runner as R


class BotClient:
    def __init__(self, index, name=None, team="terr", look=None, loadout=None, brain=None,
                 identity=None, map_id="poppy-field", difficulty=0.45, seed=None, log_dir=None,
                 server=("127.0.0.1", 27312), on_event=None, team_mask=None):
        """identity: a brain BotIdentity (name/team/persona/skill/appearance/loadout); built
        from the other arguments when omitted. brain: an object with tick(Snapshot) -> Intent;
        default identity.make_brain(map). look / loadout override the identity's
        (look: 18 bytes of SealState field 35, the character type and options; loadout: a
        brain Loadout, sent as field 34)."""
        self.index = index
        self.rng = random.Random(seed)
        self.catalog = R.Catalog.load()
        team_enum = R.Team(getattr(team, "value", team))
        if identity is None:
            if name is None:
                from brain.names import NameGenerator
                name = NameGenerator(self.rng).name()
            identity = R.make_bot(self.rng, team_enum, name, difficulty, None, self.catalog, None, "DEMOLITION")
        if loadout is not None:
            identity.loadout = loadout
        self.identity = identity
        self.look = look
        self.team_mask = team_mask
        self.brain = brain
        self.map_id = map_id
        self.server = server
        self.on_event = on_event or (lambda kind, info: None)
        self.log_dir = Path(log_dir) if log_dir else (
            R.BOTS.parent / "re" / "capture" / ("hunt-%s-%02d" % (time.strftime("%Y%m%d-%H%M%S"), index)))
        self.state = "new"
        self.bot = None

    def run(self, stop_event=None, timeout=20.0):
        """Blocking. Logs in, joins the first host in SOCOMPSP, plays until stop_event is set
        (or the host disappears), then logs out. Returns 0 on a clean stop, 2 if no host."""
        stop_event = stop_event or threading.Event()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        world = R.load_map(self.map_id, "SUPPRESSION")
        import sys
        nav_dir = str(R.BOTS.parent / "nav")
        if nav_dir not in sys.path:
            sys.path.insert(0, nav_dir)
        from navmap import NavMap
        nav = NavMap.load(self.map_id)
        psp = R.FakePsp(index=self.index, nickname=self.identity.name, rng=self.rng, server=self.server)
        try:
            psp.login()
            psp.join_group()
            psp.pdp = psp.pdp_open(R.GAME_PORT)
            end = time.time() + timeout
            host = None
            while host is None and time.time() < end and not stop_event.is_set():
                peers = psp.peers()
                host = peers[0] if peers else None
                time.sleep(0.2)
            if host is None:
                self.state = "no host"
                self.on_event("error", "no host in the group")
                return 2
            bot = R.HuntBot(psp, host.mac, self.identity, world, nav, self.log_dir / "bot.jsonl",
                            self.rng, self.catalog)
            if self.brain is not None:
                bot.brain = self.brain
            if self.team_mask is not None:
                bot.team_mask = self.team_mask
            if self.look is not None:
                bot.look_bytes = bytes(self.look)
            if hasattr(bot, "type_loadout"):
                bot.type_loadout()               # FTB256: field 34 follows the look
            bot.say = self._wrap_say(bot.say)
            self.bot = bot
            bot.link._send_raw(b"\xff" * 6, R.bot_join.build_unreliable(
                R.bot_join.DISCOVERY_CONN,
                R.bot_join.DISCOVERY.replace(R.bot_join.CAPTURED_MAC, bytes(psp.mac))))
            while not stop_event.is_set() and psp.ctl.online:
                for chan, m in bot.link.poll():
                    bot.on_message(chan, m)
                bot.tick()
                self.state = bot.state
                if bot.state == "refused":
                    self.on_event("error", "room full: not joining")
                    return 5
                if bot.host_gone():
                    self.on_event("error", "host silent for %.0f s: leaving" % R.bot_join.HOST_SILENT)
                    return 4
                time.sleep(0.01)
            if not stop_event.is_set():
                # the ad hoc server dropped us (host or server gone): leave and exit, no retry
                self.on_event("error", "ad hoc server dropped us")
                return 3
            return 0
        finally:
            if self.bot is not None:
                try:
                    self.bot.leave()
                finally:
                    self.bot.link.close()
            psp.close()
            self.state = "stopped"
            self.on_event("stopped", "")

    def _wrap_say(self, say):
        def inner(text):
            say(text)
            self.on_event("log", text)
        return inner
