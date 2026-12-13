"""UserPromptSubmit hook: alerts once per rate-limit window when plan usage reaches 90%.

Reads the usage saved by usage_statusline.py (hooks don't receive rate_limits themselves).
"""
import json
import os
import sys
import time
from datetime import datetime

THRESHOLD = 90
STALE_AFTER_S = 6 * 3600
STATE_DIR = os.path.join(os.path.expanduser("~"), ".claude", "state")
USAGE_FILE = os.path.join(STATE_DIR, "usage.json")
ALERTED_FILE = os.path.join(STATE_DIR, "usage_alerted.json")
WINDOW_LABELS = {"five_hour": "5-hour", "seven_day": "7-day", "spend_limit": "spend-limit"}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def main():
    sys.stdin.read()
    usage = load(USAGE_FILE, None)
    if not usage or time.time() - usage.get("updated_at", 0) > STALE_AFTER_S:
        return

    now = time.time()
    alerted = {k: v for k, v in load(ALERTED_FILE, {}).items() if v > now}
    messages = []
    for key, label in WINDOW_LABELS.items():
        window = (usage.get("rate_limits") or {}).get(key) or {}
        pct, resets = window.get("used_percentage"), window.get("resets_at")
        if pct is None or pct < THRESHOLD or (resets and resets <= now):
            continue
        alert_key = f"{key}:{resets}"
        if alert_key in alerted:
            continue
        alerted[alert_key] = resets or now + 3600
        when = f", resets {datetime.fromtimestamp(resets):%a %d %b %H:%M}" if resets else ""
        messages.append(f"Claude plan usage: {label} window at {pct:.0f}%{when}.")

    if not messages:
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(ALERTED_FILE, "w", encoding="utf-8") as f:
        json.dump(alerted, f)

    text = " ".join(messages)
    print(json.dumps({
        "systemMessage": f"Usage reminder: {text}",
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": f"{text} The usage-alert rule applies.",
        },
    }))


if __name__ == "__main__":
    main()
