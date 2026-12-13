# Git safety

These apply to every git command Claude runs or writes into a script.

- Never run `git pull`. Use `git fetch` and show the user what changed; merge or rebase only when they ask.
- Never force push: no `git push --force`, `--force-with-lease`, `-f`, or `+refspec`.
- Never rewrite published history (`git rebase` of pushed commits, `git commit --amend` on pushed commits, `git filter-branch`, `git filter-repo`).
- Never run `git reset --hard`, `git clean -fd`, `git checkout -- .` or `git restore .` without first showing the user exactly what would be lost and getting their approval.
- Never skip hooks (`--no-verify`) or signing.
- Commit or push only when the user asks. If on the default branch, create a branch first.
- Never commit secrets (`.env`, credentials, keys, `settings.local.json`).
