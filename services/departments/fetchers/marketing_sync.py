"""Marketing prefetch: fast-forward the VPS signal-engine mirror from GitHub.

GitHub is the source of truth (example-owner/signal-engine). The VPS
mirror at /opt/deploy-root/workspaces/mirrors/signal-engine is read-only
for the marketing department. On hosts without the mirror (e.g. the Mac, which
has the working clone), this is a silent no-op.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

MIRROR = Path("/opt/deploy-root/workspaces/mirrors/signal-engine")


def main() -> int:
    if not (MIRROR / ".git").is_dir():
        print(json.dumps({"mirror": "absent", "synced": False}))
        return 0
    result = subprocess.run(
        ["git", "-C", str(MIRROR), "pull", "--ff-only", "-q"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    print(json.dumps({"mirror": str(MIRROR), "synced": result.returncode == 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
