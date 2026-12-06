"""Decoder for FTB2 (UCUS-98645) ad hoc gameplay datagrams.

frames.py   datagram -> reliable / unreliable frame
messages.py frame payload -> messages (DME FieldUpdate, ObjectUpdate, app ...)
schema.py   object field tables from the game's registration code
capture.py  reader for the rig's pdp_capture JSON lines
timeline.py python -m ftb2proto.timeline <capture.jsonl> prints a timeline
"""

from .frames import parse_frame, Frame, FrameError  # noqa: F401
from .messages import parse_messages, Message, MessageError  # noqa: F401
from .capture import decode_datagram, read_capture  # noqa: F401
