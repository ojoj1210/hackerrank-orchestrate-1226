# Worktrees and subagents

## Independent tasks get their own worktree
- When a plan has two or more independent tasks (no shared files or sequential dependency), use the `superpowers:using-git-worktrees` skill to give each task its own git worktree.
- Use the `superpowers:subagent-driven-development` skill to execute those tasks with one subagent per task, each working only in its own worktree.
- Merge worktree results back only after each task's verification passes; clean up worktrees when done.
- Dependent or same-file tasks stay sequential in a single worktree.

## Model roles
- **Orchestrator: Opus.** The main session plans, splits work, dispatches subagents, reviews their output and integrates it.
- **Subagents: Sonnet by default.** Dispatch with `model: "sonnet"`.
- **Opus subagents only for exceptionally challenging tasks**, e.g. subtle concurrency or numerical bugs, cross-cutting architecture decisions, or a task a Sonnet subagent has already failed. Say why when dispatching one with `model: "opus"`.
- Give each subagent a self-contained prompt: its worktree path, the task, the files in scope, the rules in `.claude/rules/`, and how to verify. Subagents don't inherit the conversation.
- If the project logs to `log.txt`, record each subagent's work there with its worktree and parent agent (see `AGENTS.md`).
