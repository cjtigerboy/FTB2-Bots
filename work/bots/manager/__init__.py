"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Bot manager: fills a human-hosted FTB2 ad hoc room with bots (docs/manager.md)."""

import os

# numpy's maths library starts one worker per core and reserves memory for each: 490 MB of
# commit on a 16-thread PC, measured 2026-11-16, for work the bots never give it. One worker
# costs 15 MB. Set before anything imports numpy; child processes inherit it.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")
