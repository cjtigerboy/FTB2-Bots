"""Read pdp_capture.py JSON lines and decode each datagram."""

import json
from dataclasses import dataclass, field
from typing import List, Optional

from .frames import parse_frame, FrameError, Frame
from .messages import parse_messages, MessageError, Message


@dataclass
class Datagram:
    t: float
    direction: str            # "send" or "recv"
    peer: str                 # dst MAC for send, src MAC for recv
    data: bytes
    frame: Optional[Frame] = None
    messages: List[Message] = field(default_factory=list)
    error: str = ''


def decode_datagram(data: bytes):
    """Return (frame, messages, error)."""
    try:
        frame = parse_frame(data)
    except FrameError as e:
        return None, [], str(e)
    msgs = []
    try:
        if frame.channel == 'unreliable':
            if frame.payload[:1] == bytes(1):   # lobby discovery record, not messages
                msgs = [Message(0, frame.payload, name='Discovery')]
            else:
                msgs = parse_messages(frame.payload)
        elif frame.flags & 0x08:
            # join request: one block, not in message form
            msgs = [Message(0, b.payload, name='ConnectRequest') for b in frame.blocks]
        else:
            for b in frame.blocks:
                msgs.extend(parse_messages(b.payload))
    except MessageError as e:
        return frame, msgs, str(e)
    return frame, msgs, ''


def read_capture(path):
    """Yield (start_epoch, Datagram) pairs; start_epoch is from the start line."""
    start = None
    last_call = None
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            if e.get('ev') == 'start':
                start = e.get('epoch')
                continue
            if 'data' not in e:
                continue
            send = e['ev'].startswith('send')
            # the capture breaks both at the game's PdpSend call and at the import stub,
            # so one datagram can be logged twice: keep the call, drop the stub copy
            if e['ev'] == 'send.call':
                last_call = e['data']
            elif e['ev'] == 'send.stub' and e['data'] == last_call:
                last_call = None
                continue
            dg = Datagram(e['t'], 'send' if send else 'recv',
                          e.get('dmac' if send else 'smac', ''),
                          bytes.fromhex(e['data']))
            dg.frame, dg.messages, dg.error = decode_datagram(dg.data)
            yield start, dg
