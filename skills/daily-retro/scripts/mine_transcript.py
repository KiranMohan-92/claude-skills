"""Mine Claude Code, Antigravity, and Codex session transcripts (jsonl) into a friction digest.

usage:
  python -I mine_transcript.py [--runtime claude|codex|antigravity|all] [--format auto|claude|codex|antigravity]
                               [--project-dir DIR] [--since HOURS] [--out OUT.md] [FILE.jsonl ...]
With no files: discovers *.jsonl under the selected runtime root(s) modified in the last --since hours (default 24):
  - claude:      ~/.claude/projects (*.jsonl, */*.jsonl)
  - codex:       ~/.codex/sessions (**/rollout-*.jsonl)
  - antigravity: ~/.gemini/antigravity/brain (*/.system_generated/logs/transcript.jsonl)
Writes a markdown digest (default: stdout):
  - stats: user messages, tool calls, tool errors, nudges, interrupts
  - nudges: the user chasing status ("and?", "ok im waiting", "any update", "show me progress")
  - interrupts / rejections: where the user stopped a tool call
  - corrections: messages that reject or redo work ("doesn't look", "wrong", "fix", "not what")
  - error signatures: tool errors clustered by tool + normalised first line
  - all user messages (trimmed) with timestamps, for the narrative
Automated prompts (SDK runs, agent-to-agent messages, task notifications, subagent sidechains) are skipped.
Pass --include-automated to keep them.
"""
import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path

NUDGE = re.compile(r"^\s*(and\??|ok,? ?i'?m waiting|any update\??|status\??|show me (some )?progress|"
                   r"ok can you show me some progress|still (running|waiting)\??|\?+)\s*[.!?]*\s*($|can you try again)",
                   re.I)
CORRECTION = re.compile(r"doesn'?t look|does not look|wrong|not what|weird|fix (it|this|that)|please fix|"
                        r"rectify|puppet|don'?t like|not like|instead|remove", re.I)
SKIP_PREFIX = ("<task-notification>", "<command-", "<local-command", "This session is being continued")
CODEX_SKIP_PREFIX = ("<environment_context>", "<permissions", "<app-context>", "<collaboration_mode>", "<turn_aborted>")
USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
EXIT_NZ_RE = re.compile(r"(?:Command exited with code|Exit code|Process exited with code)\s+([1-9]\d*)")


def text_of(content):
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        if isinstance(c, dict) and c.get("type") in ("text", "input_text", "output_text"):
            parts.append(c.get("text", ""))
    return "\n".join(parts)


def automated(e):
    """True when a Claude Code user-type event wasn't typed by a person."""
    if e.get("isSidechain"):
        return True
    origin = e.get("turnOrigin")
    if origin is not None:
        return origin != "human"
    return str(e.get("entrypoint") or "").startswith("sdk")


def detect_format(f):
    with open(f, encoding="utf-8", errors="replace") as fh:
        for _, line in zip(range(25), fh):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = e.get("type")
            if t in ("session_meta", "response_item", "event_msg", "turn_context"):
                return "codex"
            if "step_index" in e or t in ("USER_INPUT", "PLANNER_RESPONSE", "GENERIC"):
                return "antigravity"
            if t in ("user", "assistant"):
                return "claude"
    return "claude"


def mine(files, include_automated=False, stats=None, fmt="auto"):
    users, errors, interrupts = [], [], []
    tools = collections.Counter()
    stats = {} if stats is None else stats
    stats.setdefault("automated_prompts", 0)
    stats.setdefault("automated_sessions", 0)
    for f in files:
        f_users, f_errors, f_interrupts, f_tools, f_auto = mine_file(f, include_automated, fmt=fmt)
        if f_auto and not f_users and not include_automated:
            stats["automated_prompts"] += f_auto
            stats["automated_sessions"] += 1
            continue
        stats["automated_prompts"] += f_auto
        users += f_users
        errors += f_errors
        interrupts += f_interrupts
        tools.update(f_tools)
    return users, errors, interrupts, tools


def _mine_claude_file(f, include_automated=False):
    users, errors, interrupts = [], [], []
    tools = collections.Counter()
    ids = {}
    auto = 0
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            msg = e.get("message") or {}
            t = (e.get("timestamp") or "")[:19].replace("T", " ")
            if e.get("type") == "assistant":
                for c in msg.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        tools[c.get("name")] += 1
                        ids[c.get("id")] = c.get("name")
                continue
            if e.get("type") != "user":
                continue
            content = msg.get("content")
            if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error"):
                        body = c.get("content")
                        body = text_of(body) if isinstance(body, list) else str(body)
                        name = ids.get(c.get("tool_use_id"), "?")
                        if "rejected" in body or "interrupted" in body.lower():
                            interrupts.append((t, name, body[:160]))
                        errors.append((t, name, body.replace("\x00", "").strip()))
                continue
            txt = re.sub(r"<system-reminder>.*?</system-reminder>", "", text_of(content), flags=re.S).strip()
            if not txt or e.get("isMeta") or txt.startswith(SKIP_PREFIX):
                continue
            if txt.startswith("[Request interrupted"):
                interrupts.append((t, "user", txt))
                continue
            if automated(e) and not include_automated:
                auto += 1
                continue
            users.append((t, txt))
    return users, errors, interrupts, tools, auto


def _mine_codex_file(f, include_automated=False):
    users, errors, interrupts = [], [], []
    tools = collections.Counter()
    ids = {}
    auto = 0
    is_subagent = False
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = (e.get("timestamp") or "")[:19].replace("T", " ")
            etype = e.get("type")
            payload = e.get("payload") if isinstance(e.get("payload"), dict) else {}
            if etype == "session_meta":
                if payload.get("parent_thread_id") or payload.get("forked_from_id"):
                    is_subagent = True
                continue
            if etype == "event_msg":
                if payload.get("type") == "turn_aborted":
                    interrupts.append((t, "user", str(payload.get("reason") or "turn_aborted")[:160]))
                continue
            if etype != "response_item":
                continue
            ptype = payload.get("type")
            if ptype in ("function_call", "custom_tool_call"):
                name = payload.get("name") or "?"
                tools[name] += 1
                if payload.get("call_id"):
                    ids[payload["call_id"]] = name
            elif ptype in ("function_call_output", "custom_tool_call_output"):
                out = str(payload.get("output") or "")
                if EXIT_NZ_RE.search(out) or "Traceback (most recent call last):" in out:
                    name = ids.get(payload.get("call_id"), "?")
                    errors.append((t, name, out.replace("\x00", "").strip()))
            elif ptype == "message" and payload.get("role") == "user":
                txt = text_of(payload.get("content")).strip()
                if not txt or txt.startswith(CODEX_SKIP_PREFIX) or txt.startswith(SKIP_PREFIX):
                    continue
                if is_subagent and not include_automated:
                    auto += 1
                    continue
                users.append((t, txt))
    return users, errors, interrupts, tools, auto


def _mine_antigravity_file(f, include_automated=False):
    users, errors, interrupts = [], [], []
    tools = collections.Counter()
    auto = 0
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = (e.get("created_at") or e.get("timestamp") or "")[:19].replace("T", " ")
            etype = e.get("type")
            if etype == "PLANNER_RESPONSE":
                for tc in e.get("tool_calls") or []:
                    if isinstance(tc, dict):
                        tools[tc.get("name") or "?"] += 1
            elif etype == "USER_INPUT":
                raw = str(e.get("content") or "")
                m = USER_REQ_RE.search(raw)
                txt = (m.group(1) if m else re.sub(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", "", raw, flags=re.S)).strip()
                if not txt or txt.startswith(SKIP_PREFIX):
                    continue
                source = str(e.get("source") or "USER_EXPLICIT")
                if source != "USER_EXPLICIT" and not include_automated:
                    auto += 1
                    continue
                users.append((t, txt))
            elif etype == "GENERIC":
                body = str(e.get("content") or "")
                status = str(e.get("status") or "")
                if status in ("CANCELLED", "INTERRUPTED"):
                    interrupts.append((t, "user", body[:160]))
                elif status in ("ERROR", "FAILED") or EXIT_NZ_RE.search(body) or "Traceback (most recent call last):" in body:
                    errors.append((t, "tool", body.replace("\x00", "").strip()))
    return users, errors, interrupts, tools, auto


def mine_file(f, include_automated=False, fmt="auto"):
    kind = detect_format(f) if fmt == "auto" else fmt
    if kind == "codex":
        return _mine_codex_file(f, include_automated)
    if kind == "antigravity":
        return _mine_antigravity_file(f, include_automated)
    return _mine_claude_file(f, include_automated)


def signature(name, body):
    first = body.splitlines()[0] if body else ""
    return name, re.sub(r"0x[0-9a-f]+|[0-9a-f]{8,}|\d+(\.\d+)?", "#", first)[:100]


def digest(users, errors, interrupts, tools, stats=None):
    nudges = [(t, m) for t, m in users if NUDGE.match(m.strip().splitlines()[0] if m.strip() else "")]
    corrections = [(t, m) for t, m in users if CORRECTION.search(m) and (t, m) not in nudges]
    sig = collections.Counter(signature(n, b) for _, n, b in errors)
    stats = stats or {}
    out = ["# Session friction digest", "",
           f"- user messages: {len(users)}",
           f"- automated prompts skipped: {stats.get('automated_prompts', 0)} "
           f"(whole automated sessions skipped: {stats.get('automated_sessions', 0)})",
           f"- tool calls: {sum(tools.values())} ({', '.join(f'{k} {v}' for k, v in tools.most_common(6))})",
           f"- tool errors: {len(errors)}",
           f"- status nudges: {len(nudges)} ({(100 * len(nudges) / max(1, len(users))):.0f}% of user messages)",
           f"- interrupts/rejections: {len(interrupts)}", "", "## Nudges (user chasing status)"]
    out += [f"- [{t}] {m.splitlines()[0][:80]}" for t, m in nudges] or ["- none"]
    out += ["", "## Corrections (taste or instruction fixes)"]
    out += [f"- [{t}] {m[:220].replace(chr(10), ' ')}" for t, m in corrections] or ["- none"]
    out += ["", "## Interrupts / rejections"]
    out += [f"- [{t}] {n}: {b[:120]}" for t, n, b in interrupts] or ["- none"]
    out += ["", "## Tool error signatures (most frequent first)"]
    out += [f"- {v}x {n}: `{s}`" for (n, s), v in sig.most_common(25)] or ["- none"]
    out += ["", "## All user messages"]
    out += [f"- [{t}] {m[:400].replace(chr(10), ' / ')}" for t, m in users]
    return "\n".join(out) + "\n"


def discover_files(runtime, project_dir, since_hours):
    cutoff = time.time() - since_hours * 3600
    if project_dir:
        root = Path(project_dir)
        candidates = [*root.glob("*.jsonl"), *root.glob("*/*.jsonl")]
    else:
        candidates = []
        runtimes = ("claude", "codex", "antigravity") if runtime == "all" else (runtime,)
        home = Path.home()
        if "claude" in runtimes:
            r = home / ".claude" / "projects"
            candidates += [*r.glob("*.jsonl"), *r.glob("*/*.jsonl")]
        if "codex" in runtimes:
            r = home / ".codex" / "sessions"
            candidates += list(r.glob("**/rollout-*.jsonl"))
        if "antigravity" in runtimes:
            r = home / ".gemini" / "antigravity" / "brain"
            candidates += list(r.glob("*/.system_generated/logs/transcript.jsonl"))
    return sorted(p for p in candidates if p.is_file() and p.stat().st_mtime >= cutoff)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--runtime", choices=("claude", "codex", "antigravity", "all"), default="claude")
    ap.add_argument("--format", dest="fmt", choices=("auto", "claude", "codex", "antigravity"), default="auto")
    ap.add_argument("--project-dir", default=None)
    ap.add_argument("--since", type=float, default=24.0, help="hours")
    ap.add_argument("--out")
    ap.add_argument("--include-automated", action="store_true",
                    help="count SDK, agent-to-agent and sidechain prompts as user messages")
    a = ap.parse_args(argv)
    files = [Path(f) for f in a.files]
    if not files:
        files = discover_files(a.runtime, a.project_dir, a.since)
    if not files:
        print("no transcripts found", file=sys.stderr)
        return 1
    stats = {}
    md = digest(*mine(files, a.include_automated, stats, fmt=a.fmt), stats=stats)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8", newline="\n")
        print(f"wrote {a.out} from {len(files)} transcript(s)")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
