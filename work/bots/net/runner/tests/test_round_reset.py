"""Guard: after a round reset nothing from the last round reaches the wire as a body record.

Live (run-20261116-073552) a use record (state 39) queued before the reset went out after it and
left a bot standing in the plant pose. The real client's first record after a reset is the spawn
record [2, 0, 0]; for the first seconds of the round ours must be that and nothing else, whatever
was pending: a use record in the Demolition outbox, a reload in progress, a crouch, a body still
settling.
"""
import os
import unittest

from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages
from runner import objectives as O
from runner.tests.test_replay import HUNT, run_replay

FIRST_SECONDS = 2.0


def records(sent, seal, after):
    """Field-36 records our soldier sent after a time, as (time, first three bytes)."""
    out = []
    for t, d in sent:
        if t < after:
            continue
        f = parse_frame(d)
        blocks = f.blocks if f.channel != 'unreliable' else []
        payloads = [b.payload for b in blocks] if blocks else [f.payload]
        for p in payloads:
            try:
                msgs = parse_messages(p)
            except Exception:
                continue
            for m in msgs:
                if m.name == 'FieldUpdate' and m.decoded.cls == 0 and getattr(m.decoded, 'obj', seal) == seal:
                    fields = dict(m.decoded.fields)
                    if 36 in fields:
                        out.append((t, tuple(bytes(fields[36])[:3])))
                elif m.name == 'ObjectUpdate':
                    pass                                   # the full soldier carries SPAWN_RECORD by construction
    return out


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class RoundResetTests(unittest.TestCase):
    def test_only_spawn_record_after_reset(self):
        bot, sent = run_replay(HUNT, until=200)
        self.assertTrue(bot.alive and bot.obj_base is not None)
        seal = bot.obj_base + 2
        now = bot.clock()
        # leftovers from the round that just ended
        bot.demo.outbox.append(O.Out("record", host_only=False, state=O.USE_STATE, arg=O.USE_ARG))
        bot.demo.outbox.append(O.Out("stance", host_only=False))
        bot.stance = "crouch"
        bot.rec.reloading = True
        bot.rec_t = -99.0
        bot.reset_t = -99.0
        bot.new_round("test")
        t_reset = bot.clock()
        clock = bot.clock
        t = now
        # step the bot's own loop for the first seconds, as run_replay does (10 ms)
        while t < t_reset + FIRST_SECONDS:
            t += 0.01
            bot.clock = (lambda v: (lambda: v))(t)
            bot.walk(t)
        bot.clock = clock
        recs = records(sent, seal, t_reset)
        bad = [(round(tt - t_reset, 2), r) for tt, r in recs if r[:2] != (2, 0)]
        self.assertEqual(bad, [], 'records other than the spawn record in the first %.0f s' % FIRST_SECONDS)

    def test_match_end_resets_scoreboard_only(self):
        """Live match end (run-20261116-075421): phase 3 -> 6 -> 7 -> 1. The bot resets its
        scoreboard and leaves its soldier to the host (no delete), which re-spawns it at START."""
        from runner import bot_runner as R
        from ftb2proto.messages import Message, FieldUpdate
        bot, sent = run_replay(HUNT, until=200)
        bot.score.add(10)
        before = len(sent)
        for ph in (6, 7, 1):
            bot.on_message('reliable', Message(0, b'', 0, 3, 'FieldUpdate', FieldUpdate(4, 0, [(6, ph)])))
        self.assertEqual(bot.score.fields(), R.SW.Score().fields())
        self.assertTrue(bot.spawned)
        self.assertFalse(R.LOBBY_DELETE_SOLDIER)
        self.assertEqual(sent[before:], [], 'nothing sent on the way back to the lobby')


if __name__ == '__main__':
    unittest.main()
