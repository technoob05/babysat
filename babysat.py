import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

VERSION = "0.1.0"
NUDGES = {
    "continue", "please continue", "continue please", "go on", "go ahead", "keep going", "carry on", "proceed", "resume",
    "next", "try again", "retry", "again", "do it", "go", "yes", "y", "yes please", "ok", "okay", "sure", "yep",
    "tiếp", "tiếp đi", "tiếp tục", "tiếp tục đi", "làm tiếp", "làm tiếp đi", "ok làm đi",
    "continua", "continúa", "sigue", "continuar", "continuer", "weiter", "mach weiter", "продолжай", "дальше",
    "继续", "繼續", "続けて", "계속", "lanjut", "lanjutkan", "devam", "devam et",
}
ANSWERS = {"yes", "y", "yes please", "ok", "okay", "sure", "yep", "go ahead", "do it", "go", "ok làm đi"}
GROUPS = {"yes": "yes / ok", "y": "yes / ok", "yes please": "yes / ok", "ok": "yes / ok", "okay": "yes / ok",
          "sure": "yes / ok", "yep": "yes / ok", "try again": "try again", "retry": "try again", "again": "try again"}
INJECTED = ("<system-reminder", "<task-notification", "<command-", "<local-command", "<environment_context", "<user_instructions",
            "<turn_aborted", "<cross-session-message", "<bash-", "<user-prompt-submit-hook", "# AGENTS.md", "Caveat: the messages below",
            "Base directory for this skill", "This session is being continued", "[SYSTEM NOTIFICATION")
BLOCK = re.compile(r"<(system-reminder|ide_opened_file|ide_selection|browser_instruction)\b.*?</\1>", re.S)
CAUSES = {
    "limit": ("you hit a usage limit", "a tool that resumes after the reset, such as unsnooze or claude-auto-retry"),
    "login": ("login or payment problem", "sign in again before a long run"),
    "error": ("network or server error", "keep the laptop awake; retry tools also cover this"),
    "stopped": ("you had stopped it yourself", "nothing to fix, this one was you"),
    "asked": ("it asked you a question", 'CLAUDE.md: "Pick a sensible default and go on. Ask only before something you cannot undo."'),
    "cut": ("it was cut off in the middle of work", "look for editor crashes, reloads and closed windows"),
    "ended": ("it ended its turn, and you wanted more", 'CLAUDE.md: "List every item first. Do not stop until each one is done or blocked."'),
    "start": ("first message we can see in that chat", ""),
}


def normal(text):
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def nudge(text):
    words = normal(text)
    if not words or len(words) > 24:
        return None
    if words in NUDGES:
        return GROUPS.get(words, "continue" if words in ("please continue", "continue please") else words)
    if " " not in words and 6 <= len(words) <= 11 and words[0] == "c" and "u" in words and difflib.SequenceMatcher(None, words, "continue").ratio() >= 0.8 \
            and words not in ("continued", "continues", "continuous"):
        return "continue"
    return None


def texts(content):
    if isinstance(content, str):
        return [content]
    return [c["text"] for c in content or [] if isinstance(c, dict) and c.get("type") in ("text", "input_text", "output_text") and c.get("text")]


def typed(content):
    kept = [t for t in (BLOCK.sub("", t).strip() for t in texts(content)) if t and not t.startswith(INJECTED)]
    return "\n".join(kept)


def asks(text):
    lines = [x.strip(" *_`") for x in text.strip().splitlines() if x.strip()]
    return any(x.endswith(("?", "？")) for x in lines[-3:])


def claude_cause(raw):
    if raw is None:
        return "start"
    d = json.loads(raw)
    message = d.get("message") or {}
    content = message.get("content")
    if d.get("type") == "user":
        return "stopped" if any(t.startswith("[Request interrupted") for t in texts(content)) else "cut"
    if d.get("isApiErrorMessage"):
        kind, words = str(d.get("error")), " ".join(texts(content))
        if kind == "rate_limit" or re.search(r"hit your .*limit|usage limit", words):
            return "limit"
        return "login" if kind in ("authentication_failed", "oauth_org_not_allowed", "billing_error") else "error"
    if message.get("model") == "<synthetic>" or message.get("stop_reason") == "tool_use" or any(isinstance(c, dict) and c.get("type") == "tool_use" for c in content if not isinstance(content, str)):
        return "cut"
    return "asked" if asks("\n".join(texts(content))) else "ended"


def read_claude(path):
    before = None
    with open(path, "rb") as f:
        for raw in f:
            kind = b'"type":"user"' in raw, b'"type":"assistant"' in raw
            if not any(kind) or b'"isSidechain":true' in raw:
                continue
            if b'"toolUseResult"' in raw:
                before = raw
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if d.get("type") == "assistant":
                before = raw
            if d.get("type") != "user" or d.get("isMeta") or d.get("isCompactSummary") or d.get("entrypoint") == "sdk-cli":
                continue
            content = (d.get("message") or {}).get("content")
            if any(t.startswith("[Request interrupted") for t in texts(content)):
                before = raw
                continue
            if (d.get("origin") or {}).get("kind", "human") != "human":
                continue
            text = typed(content)
            if text:
                yield d.get("timestamp", ""), text, (lambda b=before: claude_cause(b))
                before = raw


def read_codex(path):
    state = "start"
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            p = d.get("payload") or {}
            kind = p.get("type")
            if d.get("type") == "session_meta" and (p.get("thread_source", "user") != "user" or p.get("source") == "exec"):
                return
            if kind == "turn_aborted":
                state = "stopped"
            elif kind == "error":
                state = "limit" if "limit" in str(p.get("message")) else "error"
            elif kind in ("function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"):
                state = "cut"
            elif kind == "message" and p.get("role") == "assistant":
                state = "asked" if asks("\n".join(texts(p.get("content")))) else "ended"
            elif d.get("type") == "response_item" and kind == "message" and p.get("role") == "user":
                text = typed(p.get("content"))
                if text:
                    yield d.get("timestamp", ""), text, (lambda s=state: s)
                    state = "cut"


def when(stamp):
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def collect(home, since=None):
    rows, seen = [], set()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex")
    unread = 0
    for agent, root, read in (("Claude Code", claude / "projects", read_claude), ("Codex", codex / "sessions", read_codex)):
        for path in sorted(root.rglob("*.jsonl")) if root.exists() else ():
            if "subagents" in path.parts:
                continue
            try:
                for stamp, text, cause in read(path):
                    try:
                        at = when(stamp)
                    except ValueError:
                        continue
                    if (stamp, text) in seen or since and at < since:
                        continue
                    seen.add((stamp, text))
                    label = nudge(text)
                    why = cause() if label else None
                    if why == "asked" and normal(text) in ANSWERS:
                        label = why = None
                    rows.append({"at": at, "agent": agent, "session": path.stem[-36:], "text": normal(text), "nudge": label,
                                 "cause": why})
            except (OSError, ValueError, TypeError, AttributeError):
                unread += 1
    rows.sort(key=lambda r: r["at"])
    kept, last = [], {}
    for r in rows:
        previous = last.get(r["text"])
        last[r["text"]] = r["at"]
        if r["nudge"] and previous and (r["at"] - previous).total_seconds() < 10:
            continue
        kept.append(r)
    return kept, unread


def summary(rows):
    nudges = [r for r in rows if r["nudge"]]
    streak, best = Counter(), 0
    for r in rows:
        streak[r["session"]] = streak[r["session"]] + 1 if r["nudge"] else 0
        best = max(best, streak[r["session"]])
    return {
        "messages": len(rows), "sessions": len({r["session"] for r in rows}), "nudges": len(nudges), "longest_chain": best,
        "first_day": str(rows[0]["at"].astimezone().date()) if rows else None, "last_day": str(rows[-1]["at"].astimezone().date()) if rows else None,
        "agents": dict(Counter(r["agent"] for r in rows)), "words": dict(Counter(r["nudge"] for r in nudges).most_common()),
        "causes": dict(Counter(r["cause"] for r in nudges).most_common()),
    }


def share(part, whole):
    return "%d%%" % round(100 * part / whole) if part * 100 >= whole or not part else "<1%"


def report(s, color=False, title=""):
    def paint(code, words):
        return "\033[%sm%s\033[0m" % (code, words) if color else words

    out = ["", "  " + paint("1", "babysat") + "  %s to %s, %s messages you typed in %s chats%s"
           % (s["first_day"], s["last_day"], format(s["messages"], ","), format(s["sessions"], ","), title), ""]
    if not s["nudges"]:
        return "\n".join(out + ["  You never had to say \"continue\". Your agent is all grown up.", ""])
    ratio = s["messages"] / s["nudges"]
    out += [paint("1;33", "  1 in %d of your messages only told the agent to keep going." % round(ratio)) if ratio >= 1.5
            else paint("1;33", "  Most of your messages only told the agent to keep going."),
            "  That is %s nudges. The longest run in one chat was %d in a row." % (format(s["nudges"], ","), s["longest_chain"]), "",
            "  " + paint("1", "What you typed")]
    top = max(s["words"].values())
    for word, n in list(s["words"].items())[:5]:
        out.append("  %-12s %5s  %s" % (word, format(n, ","), paint("33", "█" * max(1, round(24 * n / top)))))
    out += ["", "  " + paint("1", "What had happened just before")]
    for cause, n in s["causes"].items():
        out.append("  %4s  %s" % (share(n, s["nudges"]), CAUSES[cause][0]))
    fixes = [c for c in s["causes"] if CAUSES[c][1] and c != "stopped"][:2]
    if fixes:
        out += ["", "  " + paint("1", "What could cut it down")]
        for c in fixes:
            out += ["  - " + CAUSES[c][0] + ":", "    " + CAUSES[c][1]]
    return "\n".join(out + ["", paint("2", "  Read on this computer only. This report shows none of your other messages."), ""])


def example(home):
    folder = home / ".claude" / "projects" / "example"
    folder.mkdir(parents=True)
    start, n = dt.datetime(2026, 12, 1, 9, tzinfo=dt.timezone.utc), 0
    plan = ["work"] * 38 + ["ended"] * 4 + ["limit"] * 3 + ["asked"] * 2 + ["cut"]
    for chat in range(4):
        lines = []
        for step in range(48):
            kind = plan[(step * 7 + chat) % 48]
            reply = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Part one is done."}], "stop_reason": "end_turn"}}
            if kind == "limit":
                reply.update(isApiErrorMessage=True, error="rate_limit")
            elif kind == "asked":
                reply["message"]["content"][0]["text"] = "Shall I go on?"
            elif kind == "cut":
                reply["message"] = {"content": [{"type": "tool_use", "name": "Bash"}], "stop_reason": "tool_use"}
            n += 1
            say = "task number %d" % n if kind == "work" else "try again" if kind == "cut" else "continue"
            lines += [reply, {"type": "user", "timestamp": (start + dt.timedelta(hours=n)).isoformat(), "message": {"content": say}}]
        (folder / ("chat%d.jsonl" % chat)).write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in lines), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="babysat", description="How often did you have to tell your coding agent to continue, and why?")
    ap.add_argument("--days", type=float, help="only the last N days")
    ap.add_argument("--json", action="store_true", help="counts as JSON")
    ap.add_argument("--demo", action="store_true", help="made-up chats instead of yours")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days) if a.days else None
    if a.demo:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        os.environ.pop("CODEX_HOME", None)
        with tempfile.TemporaryDirectory() as folder:
            example(Path(folder))
            rows, unread = collect(Path(folder))
    else:
        rows, unread = collect(Path.home(), since)
    if unread:
        print("%d chat files could not be read to the end" % unread, file=sys.stderr)
    if not rows:
        print("No Claude Code or Codex chats found here. Try: babysat --demo", file=sys.stderr)
        return 1
    s = summary(rows)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(s, indent=2, ensure_ascii=False) if a.json else report(s, sys.stdout.isatty() and "NO_COLOR" not in os.environ, " (example data)" if a.demo else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
