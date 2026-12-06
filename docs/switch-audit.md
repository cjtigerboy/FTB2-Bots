# Switch Audit (FTB544)

Audit of all keys in `work\bots\brain\switches.py` (`DEFAULTS`) against non-test code under `work\bots` and `work\launcher` (excluding `__pycache__` and `tests`).

## Summary

- Total switches in `switches.DEFAULTS`: **268** (268 unique keys, 0 duplicates).
- Unknown switch names referenced under `work\bots`: **0** (verified by `work\bots\brain\tests\test_switch_audit.py`).
- Unread switches in `switches.DEFAULTS`: **0**.

## Unread switches

None. Every switch in `switches.DEFAULTS` is read by non-test code under `work\bots` or `work\launcher`.

## Read coverage breakdown

- **242 switches**: read directly under `work\bots` via `switches.on(...)`, `BSW.on(...)`, `_switch(...)`, or `_on(...)`.
- **10 switches**: declared as `SWITCH = "..."` on tactic modules (`brain\body_block.py`, `bomb_play.py`, `buddies.py`, `clutch.py`, `drop_shot.py`, `hit_react.py`, `last_seen.py`, `score_mood.py`, `sniper_move.py`, `trade_in.py`) and read via `switches.on(mod.SWITCH)` in `brain\tactics.py` (`last_seen_aim`, `trade_in`, `buddy_pairs`, `retake_stack`, `score_mood`, `sniper_relocate`, `hit_react`, `drop_shot`, `body_block`, `clutch_play`).
- **5 switches**: registered in `plugin\host.py` feature table and read via `_switch(name)` (`my_name`, `spawn_rotate`, `pos_readout`, `draw_log`, `test_tools`).
- **6 switches**: read by the launcher in `work\launcher\ftb2bots\session.py` via `package_switch(...)` or `switches.on(...)` (`plugin_host`, `psp_stick`, `full_join_list`, and `VIEW_TUNES`: `cam_pullback`, `lock_tune`, `wide_fov`).
- **5 switches**: read via local wrapper helpers under `work\bots`:
  - `over_level`, `climb_hold`: `_sw(...)` in `net\runner\climb_hold.py`
  - `sniper_pace`, `cqc_hold`: `_feel(...)` in `net\runner\firing.py`
  - `ram_pace`: `_sw.on(...)` in `manager\manager.py`
