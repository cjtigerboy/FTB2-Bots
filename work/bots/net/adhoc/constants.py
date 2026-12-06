"""Constants for PPSSPP's ad hoc networking, pinned to PPSSPP v1.20.4.

Source files: Core/HLE/proAdhoc.h, Core/HLE/proAdhocServer.h,
Core/HLE/NetAdhocCommon.h, Core/Config.cpp.
"""

# --- ad hoc control server (adhocctl) -------------------------------------

SERVER_PORT = 27312             # TCP, proAdhoc.h SERVER_PORT
SERVER_USER_TIMEOUT = 15.0      # seconds without any byte before the server drops a user
PING_INTERVAL = 2.0             # PSP_ADHOCCTL_PING_TIMEOUT, client sends OPCODE_PING this often
DEFAULT_PORT_OFFSET = 10000     # Config.cpp "PortOffset" default

OPCODE_PING = 0
OPCODE_LOGIN = 1
OPCODE_CONNECT = 2
OPCODE_DISCONNECT = 3
OPCODE_SCAN = 4
OPCODE_SCAN_COMPLETE = 5
OPCODE_CONNECT_BSSID = 6
OPCODE_CHAT = 7

ETHER_ADDR_LEN = 6
GROUPNAME_LEN = 8
NICKNAME_LEN = 128
PRODUCT_CODE_LEN = 9
CHAT_MESSAGE_LEN = 64

BROADCAST_MAC = b"\xff" * 6
ZERO_MAC = b"\x00" * 6

# SOCOM: Fireteam Bravo 2 (US). The game logs in with this product code and
# joins this group name (from static analysis of SOCOMPSP.PRX).
FTB2_PRODUCT_CODE = "UCUS98645"
FTB2_GROUP_NAME = "SOCOMPSP"
# The game's one PDP socket, seen on a live host: opened at the Ad Hoc login
# screen and polled every frame (UDP 13658 with the default port offset).
FTB2_PDP_PORT = 3658

# --- PDP / PTP ------------------------------------------------------------

PDP_MAX_DATAGRAM = 65523        # PSP_ADHOC_PDP_MTU
PDP_MFS = 1444                  # PSP_ADHOC_PDP_MFS
PTP_MSS = 1444                  # PSP_ADHOC_PTP_MSS

# --- sceNetAdhocMatching --------------------------------------------------

MATCHING_MODE_PARENT = 1
MATCHING_MODE_CHILD = 2
MATCHING_MODE_P2P = 3

MATCHING_PACKET_PING = 0
MATCHING_PACKET_HELLO = 1
MATCHING_PACKET_JOIN = 2
MATCHING_PACKET_ACCEPT = 3
MATCHING_PACKET_CANCEL = 4
MATCHING_PACKET_BULK = 5
MATCHING_PACKET_BULK_ABORT = 6
MATCHING_PACKET_BIRTH = 7
MATCHING_PACKET_DEATH = 8
MATCHING_PACKET_BYE = 9

MATCHING_EVENT_HELLO = 1
MATCHING_EVENT_REQUEST = 2
MATCHING_EVENT_LEAVE = 3
MATCHING_EVENT_DENY = 4
MATCHING_EVENT_CANCEL = 5
MATCHING_EVENT_ACCEPT = 6
MATCHING_EVENT_ESTABLISHED = 7
MATCHING_EVENT_TIMEOUT = 8
MATCHING_EVENT_ERROR = 9
MATCHING_EVENT_BYE = 10
MATCHING_EVENT_DATA = 11
MATCHING_EVENT_DATA_ACK = 12
MATCHING_EVENT_DATA_TIMEOUT = 13

MATCHING_PEER_OFFER = 1
MATCHING_PEER_PARENT = 2
MATCHING_PEER_CHILD = 3
MATCHING_PEER_P2P = 4
MATCHING_PEER_INCOMING_REQUEST = 5
MATCHING_PEER_OUTGOING_REQUEST = 6
MATCHING_PEER_CANCEL_IN_PROGRESS = 7
