# Changelog: win-wsl-shell

## 0.10.0 (2026-12-05)
- Replaced runtime-specific tool nouns with harness-agnostic phrasing and updated `waitfor.sh` references to cross-platform `waitfor.py`.

## 0.9.0 (2026-10-25)
- First packaged release (pre-1.0: no scored eval run yet), generalised from a personal skill written on 2026-10-20.
- Distro name, home paths and project examples replaced with placeholders.
- New rules from logged failures: Git Bash MSYS path conversion of `VAR=/path` arguments, `sed -i` rewriting CRLF line endings in a Windows checkout, and gating on a filtered pipeline's exit status.
