from __future__ import annotations

import ctypes
import sys


WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_window_from_capture(window_handle: int, enabled: bool = True) -> bool:
    """Best-effort Windows capture exclusion for the James window."""
    if sys.platform != "win32":
        return False
    affinity = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(window_handle, affinity))
    except (AttributeError, OSError):
        return False
