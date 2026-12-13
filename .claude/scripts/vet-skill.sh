#!/usr/bin/env bash
# Vet a third-party agent skill before installing it. See .claude/rules/skill-security.md.
# Usage: bash vet-skill.sh <owner/repo[@skill]> [--llm]
# Exit: 0 = passed automated gates, 1 = blocked, 2 = usage/tool error.
set -uo pipefail

src="${1:-}"
mode="${2:-}"
if [[ -z "$src" ]]; then
  echo "usage: vet-skill.sh <owner/repo[@skill]> [--llm]" >&2
  exit 2
fi
command -v skillspector >/dev/null || { echo "skillspector not installed: uv tool install --python 3.13 git+https://github.com/NVIDIA/skillspector.git" >&2; exit 2; }
command -v npx >/dev/null || { echo "npx (Node.js) not installed" >&2; exit 2; }

repo="${src%@*}"
skill=""
[[ "$src" == *@* ]] && skill="${src#*@}"

quarantine="$(mktemp -d "${TMPDIR:-/tmp}/skill-quarantine.XXXXXX")"
echo "Quarantine: $quarantine"

echo
echo "== Gate 1: skills.sh audit (Gen / Socket / Snyk) via vercel-labs/skills =="
audit_log="$quarantine/skills-audit.log"
skill_args=()
[[ -n "$skill" ]] && skill_args=(--skill "$skill")
(cd "$quarantine" && npx -y skills@latest add "$repo" "${skill_args[@]}" --agent claude-code --copy --yes) 2>&1 | tee "$audit_log"
gate1=${PIPESTATUS[0]}
if [[ $gate1 -ne 0 ]]; then
  echo "BLOCKED: skills CLI refused or failed the install (exit $gate1). Check the audit output above."
  exit 1
fi
# The CLI only warns on risky verdicts, so parse its Security Risk Assessments table.
if sed 's/\x1b\[[0-9;]*m//g' "$audit_log" | grep -qiE "malicious|critical|high risk|unsafe|[1-9][0-9]* alerts?"; then
  echo "BLOCKED: skills.sh audit (Gen / Socket / Snyk) flagged this skill. See the table above."
  exit 1
fi
if ! grep -q "Security Risk Assessments" "$audit_log"; then
  echo "WARNING: no skills.sh audit was shown (skill may be unindexed). Treat gate 1 as unverified and check skills.sh manually."
fi
[[ -n "$skill" ]] && echo "Audit pages: https://skills.sh/$repo/$skill"

target="$quarantine/.claude/skills"
[[ -d "$target" ]] || { echo "No skills were written to $target" >&2; exit 2; }

echo
echo "== Gate 2: NVIDIA SkillSpector =="
spector_args=(--recursive)
if [[ "$mode" == "--llm" ]]; then
  export SKILLSPECTOR_PROVIDER="${SKILLSPECTOR_PROVIDER:-claude_cli}"
else
  spector_args+=(--no-llm)
fi
skillspector scan "$target" "${spector_args[@]}"
gate2=$?
if [[ $gate2 -eq 1 ]]; then
  echo "BLOCKED: SkillSpector risk score > 50 (DO NOT INSTALL)."
  exit 1
elif [[ $gate2 -ne 0 ]]; then
  echo "SkillSpector error (exit $gate2): treat as unverified." >&2
  exit 2
fi

echo
echo "== Gates 3-4: manual =="
scripts=$(find "$target" -type f \( -name '*.sh' -o -name '*.py' -o -name '*.js' -o -name '*.cjs' -o -name '*.mjs' -o -name '*.ts' -o -name '*.ps1' -o -name '*.bat' \))
if [[ -n "$scripts" ]]; then
  echo "Executable scripts found; run the Cloudflare security-audit (~/.claude/tools/security-audit-skill) on:"
  echo "$scripts"
else
  echo "No executable scripts; Cloudflare audit not required."
fi
echo "Read every file under $target before installing."
echo
echo "PASSED automated gates. After manual review and user approval, install in the project with:"
echo "  npx skills add $repo ${skill:+--skill $skill} --agent claude-code"
