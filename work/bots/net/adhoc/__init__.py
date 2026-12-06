"""Fake PSP ad hoc networking for PPSSPP v1.20.4 (loopback only, no dependencies)."""

from . import constants
from .addresses import (LoopbackOnlyError, bot_ip, format_mac, mac_match, parse_mac,
                        ppsspp_instance_ip, ppsspp_instance_mac, random_mac)
from .ctl_client import (AdhocctlClient, AdhocError, AdhocStateError, AdhocTimeout, CtlEvent,
                         Peer)
from .fake_psp import FakePsp
from .matching import MatchingContext, MatchingError, MatchingEvent
from .pdp import PdpSocket
from .ptp import PtpListener, PtpSocket

__all__ = [
    "constants", "LoopbackOnlyError", "bot_ip", "format_mac", "mac_match", "parse_mac",
    "ppsspp_instance_ip", "ppsspp_instance_mac", "random_mac", "AdhocctlClient", "AdhocError",
    "AdhocStateError", "AdhocTimeout", "CtlEvent", "Peer", "FakePsp", "MatchingContext",
    "MatchingError", "MatchingEvent", "PdpSocket", "PtpListener", "PtpSocket",
]
