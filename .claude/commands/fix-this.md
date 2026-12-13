---
description: Find the root cause of a specific issue or bug, fix it, and verify the fix
argument-hint: <issue, error message, or failing behaviour>
---

Fix this issue: $ARGUMENTS

(If the issue above is empty, the issue is the text of my prompt that came before `/fix-this`, or my previous message.)

Work through it in this order:
1. **Reproduce.** Run the failing command, test or flow and capture the exact error. If you can't reproduce it, say so and ask for the missing detail with AskUserQuestion.
2. **Root cause.** Trace the failure to its source. Don't patch symptoms, add blanket try/excepts, or special-case the failing input.
3. **Fix.** Make the smallest change that fixes the root cause. Stay within scope and follow every rule in `.claude/rules/`.
4. **Verify.** Re-run the reproduction and the related tests. Add a regression test when the project has a test suite.
5. **Report.** Tell me the cause, the change (as `file:line`), and the verification output. If anything is still failing, say so plainly.
