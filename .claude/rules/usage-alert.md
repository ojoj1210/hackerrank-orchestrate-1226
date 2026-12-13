# Usage alert

- When plan usage reaches 90% in any window (5-hour, 7-day, or spend limit), remind the user.
- The data comes from the global status line (`~/.claude/scripts/usage_statusline.py`), which saves `rate_limits` to `~/.claude/state/usage.json`, and the UserPromptSubmit hook (`~/.claude/scripts/usage_alert_hook.py`), which adds a "Claude plan usage: ... window at N%" note once per window.
- When that note appears in context, start the reply with a one-line reminder: the window, the percentage and the reset time. Then suggest ways to save usage: finish or checkpoint the current task, commit work in progress, prefer Sonnet subagents, and avoid starting large new tasks until the window resets.
- Never invent a usage figure. Claude cannot see usage directly; report only what the hook or status line provides.
