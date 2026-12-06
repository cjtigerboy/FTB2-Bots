"""Object ids in use in the room, and the guard that keeps a bot from creating over them.

Allocation rule (decoded from the 2- and 4-instance captures, FTB040):
- The host owns ids below 100 (its Persona, Blather, Seal 4, Game, Bomb ...).
- AcceptClient (DME 09) gives a joining client the u32 start of its block; the client owns
  [start, start + 100) and announces that in its ClientUpdates (DME 0F):
  `<client> <sub> <u16 obj or 0x1000> <u16 start> <u16 count>`.
- The host's next AcceptClient is the highest id in use or announced + 1, so a client that
  announces somebody else's start/count makes the host hand out overlapping blocks.

The table learns from everything the link receives (AcceptClient, ClientUpdate, ObjectUpdate,
DeleteNetObject) and from our own sends. `refuse(obj, cls)` says why an ObjectUpdate we are
about to send must not go out (None when it is fine); Link drops such sends and logs them.
"""
import struct

HOST_BLOCK = (0, 100)
BLOCK_SIZE = 100


class ObjectTable:
    def __init__(self):
        self.mine = None            # (start, end) once AcceptClient arrived
        self.client = None          # our client index
        self.blocks = {}            # client index -> (start, end) announced by that client
        self.objects = {}           # obj -> (creator client, class)
        self.collisions = []        # (obj, why) seen on the wire

    # -- learning --------------------------------------------------------------
    def accept(self, start, client=None, count=BLOCK_SIZE):
        self.mine = (start, start + count)
        self.client = client

    def announce(self, client, start, count):
        if count <= 0 or count > 0x400:
            return
        span = (start, start + count)
        for other, s in self.blocks.items():
            if other != client and s[0] < span[1] and span[0] < s[1]:
                self.collisions.append((start, "client %d block %d-%d overlaps client %d block %d-%d"
                                        % (client, span[0], span[1] - 1, other, s[0], s[1] - 1)))
        self.blocks[client] = span

    def created(self, creator, obj, cls):
        old = self.objects.get(obj)
        if old is not None and old != (creator, cls):
            self.collisions.append((obj, "object %d was class %d of client %d, now class %d of client %d"
                                    % (obj, old[1], old[0], cls, creator)))
        self.objects[obj] = (creator, cls)

    def deleted(self, obj):
        self.objects.pop(obj, None)

    def learn(self, m):
        """Feed one parsed Message (incoming)."""
        if m.kind != 0:
            return
        if m.id == 0x09 and len(m.body) >= 4:
            if self.mine is None:
                self.accept(struct.unpack_from("<I", m.body)[0], self.client)
        elif m.id == 0x0F and len(m.body) >= 8:
            client, sub = m.body[0], m.body[1]
            start, count = struct.unpack_from("<HH", m.body, 4)
            self.announce(client, start, count)
        elif m.id == 0x04 and m.decoded is not None:
            d = m.decoded
            self.created(d.creator, d.obj, d.cls)
        elif m.id == 0x0A and len(m.body) >= 2:
            self.deleted(struct.unpack_from("<H", m.body)[0])

    # -- the guard -------------------------------------------------------------
    def owner_of(self, obj):
        """Client index whose block holds obj (0 = host), or None."""
        if HOST_BLOCK[0] <= obj < HOST_BLOCK[1]:
            return 0
        for client, (s, e) in self.blocks.items():
            if s <= obj < e and (self.mine is None or (s, e) != self.mine):
                return client
        if self.mine and self.mine[0] <= obj < self.mine[1]:
            return self.client
        return None

    def refuse(self, obj, cls):
        if self.mine is None:
            return "no object block yet (AcceptClient not seen)"
        if not (self.mine[0] <= obj < self.mine[1]):
            return "object %d is outside our block %d-%d" % (obj, self.mine[0], self.mine[1] - 1)
        for client, (s, e) in self.blocks.items():
            if client != self.client and s <= obj < e:
                return "object %d is inside client %d's block %d-%d" % (obj, client, s, e - 1)
        old = self.objects.get(obj)
        if old is not None and self.client is not None and old[0] != self.client:
            return "object %d is already class %d of client %d" % (obj, old[1], old[0])
        if old is not None and old[1] != cls:
            return "object %d is already class %d, refusing class %d" % (obj, old[1], cls)
        return None

    def refuse_quiet(self, payload):
        """check_send for a re-send to one peer (objects we already announced): only refuses."""
        if len(payload) >= 14 and payload[1] == 0x50 and payload[2] == 0 and payload[3] == 0x04:
            body = payload[4:]
            return self.refuse(struct.unpack_from("<H", body, 8)[0], body[1])
        return None

    def check_send(self, payload):
        """Reason to drop an outgoing block (an ObjectUpdate over someone else's id), else None.
        Also records our own creates and deletes."""
        if len(payload) < 4 or payload[1] != 0x50 or payload[2] != 0:
            return None
        body = payload[4:]
        if payload[3] == 0x04 and len(body) >= 10:
            creator, cls = body[0], body[1]
            obj = struct.unpack_from("<H", body, 8)[0]
            why = self.refuse(obj, cls)
            if why is None:
                self.objects[obj] = (self.client if self.client is not None else creator, cls)
            return why
        if payload[3] == 0x0A and len(body) >= 2:
            self.deleted(struct.unpack_from("<H", body)[0])
        return None
