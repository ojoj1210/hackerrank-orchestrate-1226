"""Claude Code status line: shows model, context and plan usage, and saves usage for the usage-alert hook."""
import json
import os
import sys
import tempfile
import time
from datetime import datetime

THRESHOLD = 90
STATE_FILE = os.path.join(os.path.expanduser("~"), ".claude", "state", "usage.json")
WINDOW_LABELS = {"five_hour": "5h", "seven_day": "7d", "spend_limit": "spend"}


def save_state(rate_limits):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(STATE_FILE), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"updated_at": time.time(), "rate_limits": rate_limits}, f)
    os.replace(tmp, STATE_FILE)


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        data = {}

    parts = []
    model = (data.get("model") or {}).get("display_name")
    if model:
        parts.append(model)
    ctx = (data.get("context_window") or {}).get("used_percentage")
    if ctx is not None:
        parts.append(f"ctx {ctx:.0f}%")

    rate_limits = data.get("rate_limits") or {}
    warnings = []
    for key, label in WINDOW_LABELS.items():
        window = rate_limits.get(key)
        if not window or window.get("used_percentage") is None:
            continue
        pct = window["used_percentage"]
        parts.append(f"{label} {pct:.0f}%")
        if pct >= THRESHOLD:
            resets = window.get("resets_at")
            when = f" resets {datetime.fromtimestamp(resets):%a %H:%M}" if resets else ""
            warnings.append(f"!! {label} usage {pct:.0f}%{when}")

    if rate_limits:
        save_state(rate_limits)

    line = " | ".join(parts + warnings)
    sys.stdout.reconfigure(encoding="utf-8")
    print(line)


if __name__ == "__main__":
    main()
