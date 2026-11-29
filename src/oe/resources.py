"""Keep the machine usable while heavy jobs run: size worker pools so at least RESERVE_GB of RAM
stays free for other work (macOS `vm_stat`; elsewhere the configured default is used)."""

import os
import re
import subprocess

RESERVE_GB = 6.0
PER_WORKER_GB = 5.0  # one busy day after the streaming loader (4.4 GB peak, BTC 2023-12-14)


def available_gb(text: str | None = None) -> float | None:
    """Free + inactive + speculative + purgeable pages from `vm_stat`, in GB (None if unknown)."""
    try:
        text = text if text is not None else subprocess.run(
            ["vm_stat"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    m = re.search(r"page size of (\d+) bytes", text)
    if not m:
        return None
    page = int(m.group(1))

    def pages(name):
        k = re.search(rf"Pages {name}:\s+(\d+)\.", text)
        return int(k.group(1)) if k else 0

    free = sum(pages(n) for n in ("free", "inactive", "speculative", "purgeable"))
    return free * page / 1e9


def workers(default: int | None = None, avail: float | None = None) -> int:
    """As many workers as fit while RESERVE_GB of RAM stays free (memory is the limit: each needs
    PER_WORKER_GB), at most OE_WORKERS or the core count; always at least 1. Workers run at low
    priority, so they use idle cores without slowing the user's apps."""
    cap = default or int(os.environ.get("OE_WORKERS", os.cpu_count() or 2))
    avail = available_gb() if avail is None else avail
    if avail is None:
        return cap
    return max(1, min(cap, int((avail - RESERVE_GB) // PER_WORKER_GB)))
