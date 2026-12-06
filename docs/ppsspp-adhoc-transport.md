# PPSSPP ad hoc transport

How PPSSPP carries PSP ad hoc networking over ordinary sockets, written down
so a program can pose as extra PSPs in a local match.

Everything here was read from the PPSSPP source at tag **v1.20.4**
(commit `fa50bb1976065c4f8b1b47af227d367fe9771555`). File and line
references are to that tag. Nothing in this document has been checked
against a running emulator yet; section 9 lists what to confirm first.

Source files:

| File | Holds |
| --- | --- |
| `Core/HLE/proAdhoc.h` | opcodes, packet structs, constants |
| `Core/HLE/proAdhoc.cpp` | server client thread (`friendFinder`), login (`initNetwork`), MAC/IP resolution |
| `Core/HLE/proAdhocServer.cpp` | the built-in ad hoc server |
| `Core/HLE/sceNetAdhoc.cpp` | adhocctl calls, PDP and PTP sockets |
| `Core/HLE/sceNetAdhocMatching.cpp` | matching packets and state machine |
| `Core/HLE/sceNet.cpp` | per-instance address (`InitLocalhostIP`), port offset |
| `Core/Instance.cpp` | instance counter (`PPSSPP_ID`) |
| `Core/Config.cpp` | `[Network]` settings and defaults |

## 1. The picture

There are three layers, and a fake PSP has to take part in all of them:

1. **Ad hoc control server** (TCP 27312). A lobby. Each PSP logs in with a
   MAC, a nickname and a product code, then joins a named group. The server
   tells each member the nickname, MAC and IPv4 address of every other
   member. No game data passes through it.
2. **PDP and PTP sockets.** Game data goes directly between members: PDP is
   plain UDP, PTP is plain TCP. A PSP port number P becomes host port
   P + port offset. Peers are recognised by source IP address alone.
3. **Matching** (optional per game). A small protocol inside PDP datagrams
   for finding a host and joining its room.

For SOCOM FTB2 the game joins group `SOCOMPSP` with product code
`UCUS98645` and then speaks its own protocol over PDP. It never starts
matching and does not use PTP for play. Sections 6 and 7 are kept for
completeness and because the library implements them.

Seen on a live host (PPSSPP instance 1, 2026-11-16): the game opens a single
PDP socket on port **3658** (UDP `127.0.0.1:13658`) at the Ad Hoc login
screen and polls it every frame. A host alone in its lobby, and a client
alone on the join list, send nothing for 30 seconds or more, so there is no
periodic announcement while the group has one member.

## 2. Settings the emulator must have

`[Network]` section of `ppsspp.ini` (`Config.cpp:1051`). These are the
values a fake PSP depends on.

| Key | Needed | Default | Why |
| --- | --- | --- | --- |
| `EnableWlan` | `True` | `False` | every ad hoc call fails without it |
| `EnableAdhocServer` | `True` on one instance | `False` | starts the built-in server when a game boots (`sceNetAdhoc.cpp:1934`) |
| `proAdhocServer` | `127.0.0.1` or `localhost` | **`socom.cc`** | see warning below |
| `PortOffset` | `10000` | `10000` | must be the same in every instance and in the bots |
| `AdhocServerRelayMode` | `2` (always off) | `0` (auto) | keeps data on direct UDP/TCP; see 2.2 |
| `EnableUPnP` | `False` | `False` | with UPnP "use original port" the offset changes for public IPs |

### 2.1 Warning: the default server is public

`DefaultProAdhocServer()` returns `socom.cc` (`Config.cpp:824`). A fresh
`ppsspp.ini` with WLAN turned on will log in to that public server. The
test copy must have `proAdhocServer = 127.0.0.1` written before the first
ad hoc session.

Two more things hang off this value (`sceNet.cpp:516`):

- `isLocalServer` is true only when the setting is `localhost`
  (case-insensitive) or starts with `127.`. Only then does PPSSPP bind its
  data sockets to its per-instance loopback address (section 4.2). A LAN
  address of the same PC does not count.
- The built-in server thread first probes `proAdhocServer:27312` for 200 ms
  and does not start if something already answers there
  (`proAdhocServer.cpp:1668`). So a second PPSSPP instance, or a stand-in
  server already listening on 27312, is used instead.

The built-in server exists only while a game is running in the instance
that has `EnableAdhocServer` on. It listens on all interfaces
(`INADDR_ANY`, `proAdhocServer.cpp:1827`).

### 2.2 Relay mode

v1.20.4 has a second data path, "aemu postoffice", that tunnels PDP and PTP
through a relay on TCP 27313 instead of using direct sockets
(`sceNetAdhoc.cpp:1950`). In auto mode it is used only when the server host
is in the downloaded or custom relay list; `127.0.0.1` is not, so auto
resolves to direct mode. Setting `AdhocServerRelayMode = 2` removes the
dependency on that list. Everything below describes direct mode. If the
on-screen message at ad hoc start says "Relay server mode", the bots cannot
talk to that instance.

## 3. Ad hoc control server protocol (TCP 27312)

### 3.1 Framing

A raw TCP byte stream with no length prefix. Byte 0 of each packet is the
opcode; each opcode has one fixed size per direction. Structs are packed.
There are no multi-byte integers except the IPv4 address, which is the four
raw bytes of an `in_addr` (127.0.1.5 is `7f 00 01 05`).

| Opcode | Name | Client to server | Server to client |
| --- | --- | --- | --- |
| 0 | PING | 1 byte | not sent |
| 1 | LOGIN | 144 bytes | not sent |
| 2 | CONNECT | 9 bytes | 139 bytes (a peer) |
| 3 | DISCONNECT | 1 byte | 5 bytes (a peer left) |
| 4 | SCAN | 1 byte | 15 bytes (one group) |
| 5 | SCAN_COMPLETE | not sent | 1 byte |
| 6 | CONNECT_BSSID | not sent | 7 bytes |
| 7 | CHAT | 65 bytes | 193 bytes |

Field sizes: MAC 6, nickname 128, group name 8, product code 9, chat
message 64.

### 3.2 Client to server

```
LOGIN (144)        01 | mac[6] | nickname[128] | product[9]
CONNECT (9)        02 | group[8]
DISCONNECT (1)     03
SCAN (1)           04
CHAT (65)          07 | message[64]
PING (1)           00
```

- `nickname`: NUL padded; PPSSPP forces byte 127 to 0.
- `product`: 9 characters, each `A-Z` or `0-9`, no terminator
  (`UCUS98645`).
- `group`: up to 8 characters `A-Z a-z 0-9`, NUL padded, not terminated
  when 8 long (`SOCOMPSP` fills it).
- `message`: NUL terminated; PPSSPP sends at most 60 characters.

### 3.3 Server to client

```
CONNECT (139)        02 | nickname[128] | mac[6] | ip[4]
DISCONNECT (5)       03 | ip[4]
SCAN (15)            04 | group[8] | founder_mac[6]
SCAN_COMPLETE (1)    05
CONNECT_BSSID (7)    06 | mac[6]
CHAT (193)           07 | message[64] | nickname[128]
```

Note the field order differs between LOGIN (MAC then nickname) and the
server's CONNECT (nickname then MAC).

### 3.4 Server behaviour (`proAdhocServer.cpp`)

**Accept** (`login_user_stream`, line 495). The server records the TCP
source IP of the connection. If any existing user has the same IP, the new
socket is closed at once. One IP is one PSP. This is the rule that forces
every fake PSP onto its own loopback address.

**Login** (`login_user_data`, line 558). There is no reply. The login is
accepted when the product code is 9 valid characters, the MAC is neither
`ff:ff:ff:ff:ff:ff` nor all zero, and the nickname is not empty. Otherwise
the connection is closed. A duplicate MAC only logs a warning. The product
code is passed through a region table first; the one entry that points at
FTB2 maps `UCES00543` onto `UCUS98645` (line 130). Users whose product
codes differ after that mapping never see each other's groups.

**CONNECT** (`connect_user`, line 749). Create and join are the same
request; the group is created when the name is new. The server:

1. sends the newcomer's CONNECT packet to each existing member, and each
   existing member's CONNECT packet to the newcomer (newest member first);
2. sends the newcomer one CONNECT_BSSID carrying the MAC of the oldest
   member, or the newcomer's own MAC when the group was empty.

PPSSPP treats CONNECT_BSSID as "you are now connected" and raises the
connect event to the game (`proAdhoc.cpp:1490`).

**DISCONNECT** (`disconnect_user`, line 940). The server sends
`DISCONNECT | ip` of the leaver to every remaining member and nothing to the
leaver. The peer is named by IP, not MAC. An empty group is deleted.

**SCAN** (`send_scan_results`, line 1039). One SCAN packet per group of the
user's product (group name plus the oldest member's MAC), then
SCAN_COMPLETE.

**CHAT** (`spread_message`, line 1114). Relayed to the other members of the
sender's group with the sender's nickname attached. On shutdown the server
sends `ADHOC SERVER HUB IS SHUTTING DOWN!` with an empty nickname.

**Things that get a user logged out** (connection closed, group left):

- any opcode other than LOGIN before login;
- an unknown opcode;
- CONNECT while already in a group, or with an invalid group name;
- DISCONNECT while not in a group;
- SCAN while in a group;
- CHAT while not in a group;
- no bytes received for 15 seconds (`SERVER_USER_TIMEOUT`).

The server polls every 10 ms and handles one packet per user per pass.

### 3.5 Client behaviour (`proAdhoc.cpp`)

- Login is sent right after the TCP connect (`initNetwork`, line 2183).
  When the server address is loopback the client first binds the socket to
  its own instance address (section 4.2) so the server sees distinct IPs.
- PING every 2 seconds (`PSP_ADHOCCTL_PING_TIMEOUT`, line 1432).
- `sceNetAdhocctlCreate`, `Connect` and `Join` all send the same CONNECT
  packet (`sceNetAdhoc.cpp:3606`).
- Each CONNECT from the server adds or updates a "friend": nickname, MAC,
  IP (`addFriend`, line 220). A DISCONNECT marks the friend with that IP as
  gone. The friend list is the only source of MAC to IP mapping.
- The client parser has no branch for unknown opcodes: an unexpected first
  byte stalls its receive buffer for good (line 1488). A stand-in server
  must never send anything outside the table in 3.1.
- The receive loop handles one packet every 10 ms, so a newcomer needs
  about 10 ms per existing member before its friend list is complete.

## 4. Addresses and ports

### 4.1 MAC addresses

- Instance 1 uses the `MacAddress` setting; an empty or malformed value is
  replaced by a random MAC with the two low bits of byte 0 cleared
  (`Config.cpp:152`, `1585`).
- Instance N (N of 2 or more) ignores the setting and uses N repeated six
  times, with the two low bits of byte 0 cleared (`proAdhoc.cpp:1938`).
  Instance 2 is `00:02:02:02:02:02`.
- **MAC comparison ignores byte 0** (`isMacMatch`, line 127). Two MACs that
  differ only in the first byte are the same peer to PPSSPP. Fake PSPs must
  be unique on bytes 1 to 5, and must avoid the all-same-byte pattern of
  instances 2 and up.

### 4.2 IP addresses

`PPSSPP_ID` is a counter in shared memory that every running instance
increments at start (`Instance.cpp:160`); the first instance is 1. It only
resets when all instances have exited.

When the server setting is local (2.1), instance N uses
`127.0.0.1 + (N - 1)`, that is `127.0.0.N` (`sceNet.cpp:518`):

- the control connection is bound to that address before connecting
  (`proAdhoc.cpp:2202`), so that is the IP the server records and hands to
  other members;
- every PDP and PTP socket is bound to that address
  (`sceNetAdhoc.cpp:2161`, `4296`, `4986`).

The ID is a `uint8`, so emulator instances can only ever use `127.0.0.1`
to `127.0.0.255`. The library gives fake PSPs `127.0.1.1` to `127.0.1.254`,
which cannot collide. Windows and Linux accept any `127.x.x.x` address for
bind without configuration.

### 4.3 Port offset

`portOffset` is the `PortOffset` setting (`sceNet.cpp:608`), default 10000.

- A socket for PSP port P is bound to host port `P + portOffset`.
- A packet for a peer on PSP port P is sent to `peer_ip : P + portOffset`.
  The offset applied is the sender's own setting, so all instances and bots
  must agree. (With UPnP "use original port" and a non-private peer IP the
  offset is 0; not relevant on loopback.)
- A received packet's PSP source port is `host source port - portOffset`.
- PSP port 0 means "any": PPSSPP binds host port 0 and reports the port it
  got minus the offset (`sceNetAdhoc.cpp:2124`, `2188`).
- If `P + portOffset` wraps to exactly 0, PPSSPP uses 65535.

## 5. PDP (UDP)

`sceNetAdhocPdpCreate` (`sceNetAdhoc.cpp:2102`): one UDP socket bound to
`(instance IP, port + offset)`, with address reuse on.

**Send** (`sceNetAdhocPdpSend`, line 2304). The UDP payload is the PDP
payload, unchanged, with no header.

- Unicast: the destination MAC is looked up in the friend list; the
  datagram goes to `friend_ip : dport + offset`. An unknown MAC is dropped
  and the call still reports success.
- Broadcast (`ff:ff:ff:ff:ff:ff`): one unicast datagram to every friend not
  marked gone. There is no real UDP broadcast, and nothing is looped back
  to the sender.
- Destination port 0 and a zero MAC are errors.

**Receive** (`sceNetAdhocPdpRecv`, line 2552).

- The source IP is looked up in the friend list to get the sender MAC
  (`resolveIP`, `proAdhoc.cpp:2304`). **A datagram from an IP that is not a
  friend is discarded.** A fake PSP must be logged in and in the same group
  before the emulator will accept anything from it, and must send from the
  IP it logged in with.
- The source PSP port is the UDP source port minus the offset. Send from
  the bound PDP socket so the port is right.
- The game's buffer must hold the whole datagram; otherwise the call
  returns "not enough space" with the needed size and the datagram stays
  queued.

Limits: a datagram is at most 65523 bytes (`PSP_ADHOC_PDP_MTU`). PPSSPP
logs each `sceNetAdhocPdpCreate(mac, port, bufsize, flag)` at info level,
which is the easy way to learn which PDP ports a game opens.

## 6. PTP (TCP)

Not used by FTB2 gameplay. PTP is a plain TCP stream with no framing.

- `sceNetAdhocPtpListen` (`sceNetAdhoc.cpp:4986`): TCP socket bound to
  `(instance IP, sport + offset)` and listening.
- `sceNetAdhocPtpOpen` (line 4296): TCP socket bound to
  `(instance IP, sport + offset)`, then a non-blocking connect to
  `friend_ip : dport + offset` is started straight away, before the game
  calls `PtpConnect`. Source port 0 gives an ephemeral port.
- Accept (`AcceptPtpSocket`, line 4477): the peer MAC comes from the TCP
  source IP, the peer PSP port from the TCP source port minus the offset.
  **A connection from an unknown IP is closed.** The connecting side must
  therefore bind its source address and port before connecting.
- All PTP sockets have address reuse on, so a listener and an outgoing
  connection may share one local port.
- A refused connect makes PPSSPP recreate the socket and let the game retry
  (line 4701).
- A zero-length read means the peer closed (`ADHOC_DISCONNECTED`).

## 7. Matching (`sceNetAdhocMatching`)

Not used by FTB2. Matching packets are PDP datagrams on the matching port
given to `sceNetAdhocMatchingCreate`. Integers are 32-bit little endian.

### 7.1 Packets

```
PING    00
HELLO   01 | optlen:i32 | opt[optlen]
JOIN    02 | optlen:i32 | opt[optlen]
ACCEPT  03 | optlen:i32 | siblings:i32 | opt[optlen] | mac[6] * siblings
CANCEL  04 | optlen:i32 | opt[optlen]
BULK    05 | datalen:i32 | data[datalen]
BIRTH   07 | mac[6]
DEATH   08 | mac[6]
BYE     09
```

Opcode 6 (`BULK_ABORT`) is defined but never put on the wire. Receivers
accept trailing bytes and drop packets shorter than their header says
(`actOn*Packet`, lines 583 to 1145). BULK needs `datalen > 0`.

### 7.2 Who sends what

Modes: 1 parent (host), 2 child, 3 P2P.

- **HELLO**: a parent with room left, or an unpaired P2P context, every
  `hello_int`. Sent to *every adhocctl friend*, not just matching members
  (`broadcastHelloMessage`, line 159). `opt` is the game's hello data.
- **PING**: every context, every `keepalive_int`, again to every adhocctl
  friend (line 129). A received PING refreshes that member's timer.
- **JOIN**: a child or P2P context after the game selects a peer that sent
  HELLO. Sent once; PPSSPP does not retransmit.
- **ACCEPT**: a parent or P2P context after the game selects a peer that
  sent JOIN. A parent lists the MACs of its other children in `siblings`
  (the new child and the parent are not in the list).
- **BIRTH**: a parent, to each existing child, naming the new child.
- **CANCEL**: refusing a JOIN (room full, or the game cancelled the
  request); a child leaving its parent; a parent kicking a child; either
  P2P side leaving. `opt` is passed to the other game.
- **DEATH**: a parent, to each remaining child, naming a child that was
  kicked or timed out. The dead child itself gets BYE.
- **BULK**: `sceNetAdhocMatchingSendData` between established members. No
  acknowledgement on the wire; the sender's game gets `DATA_ACK` locally.
- **BYE**: on `sceNetAdhocMatchingStop`, to every established member.

Replies go to the PSP port the peer last sent from, not necessarily the
matching port (`peerPort`, line 1437). PPSSPP shows an on-screen warning
"AM: Data from Unknown Port" when a peer's source port differs from the
matching port, so a fake PSP should send matching packets from a PDP socket
bound to the matching port itself.

### 7.3 Handshake

```
child                         parent
  |  <------ HELLO(room) -------  |     every hello_int while room is open
  |  ------- JOIN(opt) -------->  |     game gets REQUEST
  |  <------ ACCEPT(opt, sibs) -  |     parent's game gets ESTABLISHED
  |                               |  -- BIRTH(child) --> other children
  game gets ACCEPT, then ESTABLISHED
  |  <------- PING ------------>  |     both ways, every keepalive_int
```

Events are raised to the game in last-in-first-out order, which is why a
joining child sees ACCEPT before ESTABLISHED.

### 7.4 Timeouts

A member times out after
`(keepalive_int + rexmt_int) * init_count + 500 ms` without a PING
(`sceNetAdhocMatching.cpp:1740`). A parent then sends DEATH for it to the
other children and BYE to it; a child that loses its parent sends CANCEL
and clears its list. Both raise TIMEOUT to the game.

### 7.5 Quirks worth knowing

- A parent ignores a JOIN from a peer it already knows with a live timer
  (line 670). After a parent cancels a peer, that entry is never freed, so
  a later JOIN from the same MAC may be ignored until the host restarts
  matching. Read from the source; not confirmed at runtime.
- A child that receives BYE from a sibling drops it without raising an
  event, and a parent that receives BYE from a child does not send DEATH to
  the others.
- Matching only hears PSPs that are adhocctl friends, because it sits on
  top of PDP receive.

## 8. Checklist for a fake PSP

1. Pick a loopback IP in `127.0.1.x`, unique per bot.
2. Pick a MAC unique on bytes 1 to 5 among all bots and emulator instances.
3. TCP: bind `(bot_ip, 0)`, connect to `127.0.0.1:27312`, send LOGIN with
   the game's product code.
4. Send CONNECT with the group name; wait for CONNECT_BSSID. Collect the
   CONNECT packets into a MAC to IP table; apply DISCONNECT by IP.
5. Send PING every 2 seconds. Never SCAN while in a group, never
   DISCONNECT while outside one.
6. For each PDP port the game uses: UDP bind `(bot_ip, port + 10000)`.
   Send to `peer_ip : port + 10000`. Broadcast is a loop over the table.
7. Drop datagrams whose source IP is not in the table.
8. On exit close the TCP connection; the server tells the group.

## 9. To confirm against a running emulator

None of these were testable without the game.

- That the instance in use shows "P2P mode" at ad hoc start (2.2).
- That the emulator lists a fake PSP as a peer after it joins `SOCOMPSP`
  (the PPSSPP log prints `FriendFinder: Incoming OPCODE_CONNECT` with MAC,
  IP and nickname).
- That a datagram from a fake PSP reaches the game: the log prints
  `sceNetAdhocPdpRecv[...]: Received N bytes from 127.0.1.x:port` at debug
  level.
- That binding `127.0.1.x` and sending to `127.0.0.1` works on the Windows
  PC as it does on Linux.
- What the game sends on PDP 3658 once a second member is in the group.

Also useful when capturing: PPSSPP refuses save states while ad hoc is
connected unless `AllowSavestateWhileConnected` is set before launch.
