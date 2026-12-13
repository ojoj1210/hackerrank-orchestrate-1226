---
description: Interview the user with a series of questions to confirm details before acting
argument-hint: <task to clarify>
---

Before doing the task below, interview me to confirm the details. Do not write code, edit files, or run state-changing commands until the interview is finished.

Task: $ARGUMENTS

(If the task above is empty, the task is the text of my prompt that came before `/interview-me`, or my previous message.)

How to interview:
1. First, gather what you can on your own: read the relevant files, code and docs so you don't ask questions the repo already answers.
2. Use the AskUserQuestion tool in rounds of 1–4 questions. Each question must stand on its own, offer 2–4 concrete options, and put your recommended option first, marked "(Recommended)".
3. Cover what actually changes the outcome: goal and success criteria, scope (in/out), constraints (stack, budget, deadlines, style), edge cases, and how the result will be verified.
4. Let each round's answers shape the next round. Stop when the remaining ambiguity no longer changes what you would do. Usually this takes 2–4 rounds.
5. Then summarise the confirmed requirements in a short list and carry out the task.
