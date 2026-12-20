"""Display and IPC UI adapters for Spotify Car Thing."""

from .base import HeadlessUI, UIAdapter
from .ipc_bridge import IPCBridge
from .wayland import WaylandUI

__all__ = ["HeadlessUI", "IPCBridge", "UIAdapter", "WaylandUI"]
