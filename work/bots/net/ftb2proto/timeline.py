"""Readable timeline of a pdp_capture JSON lines file.

python -m ftb2proto.timeline <capture.jsonl> [--inputs inputs.jsonl]
    [--all] [--class N] [--skip-keepalive]

Times are seconds since the capture start. With --inputs, the labelled input
steps of the rig's input routine are merged in at their epoch times.
"""

import argparse
import json
import sys

from .capture import read_capture

QUIET = {'Keepalive', 'Clock'}


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m ftb2proto.timeline')
    ap.add_argument('capture')
    ap.add_argument('--inputs')
    ap.add_argument('--all', action='store_true', help='also show keepalives, clocks and acks')
    ap.add_argument('--class', dest='cls', type=int, help='only FieldUpdate/ObjectUpdate of this class')
    a = ap.parse_args(argv)

    rows = []
    start = None
    for st, dg in read_capture(a.capture):
        start = st if start is None else start
        f = dg.frame
        tag = '%s %s' % ('->' if dg.direction == 'send' else '<-', dg.peer[-4:] or '????')
        if dg.error:
            rows.append((dg.t, tag, 'ERROR %s: %s' % (dg.error, dg.data.hex())))
        if f is not None and f.channel == 'reliable' and a.all:
            if f.acks:
                rows.append((dg.t, tag, 'ack ' + ' '.join('%04x' % s for s in f.acks)))
            if f.is_keepalive:
                rows.append((dg.t, tag, 'reliable keepalive'))
        for m in dg.messages:
            if not a.all and m.name in QUIET:
                continue
            if a.cls is not None and getattr(m.decoded, 'cls', None) != a.cls:
                continue
            chan = 'R' if f.channel == 'reliable' else 'U'
            rows.append((dg.t, tag, '%s %s' % (chan, m.describe())))
    if a.inputs and start is not None:
        with open(a.inputs, encoding='utf-8') as fh:
            for line in fh:
                e = json.loads(line)
                rows.append((e['epoch'] - start, '##', 'INPUT %s %s' % (e['label'], e.get('inputs', ''))))
    rows.sort(key=lambda r: r[0])
    out = sys.stdout
    for t, tag, text in rows:
        out.write('%8.2f %s %s\n' % (t, tag, text))
    return 0


if __name__ == '__main__':
    sys.exit(main())
