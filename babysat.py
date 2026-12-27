import argparse
import contextlib
import datetime as dt
import difflib
import json
import statistics
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

VERSION = "0.6.2"
NUDGES = {
    "continue", "go on", "go ahead", "keep going", "carry on", "proceed", "resume",
    "next", "try again", "retry", "again", "do it", "go", "yes", "y", "ok", "oke", "okay", "sure", "yep",
    "tiếp", "tiếp đi", "tiếp tục", "tiếp tục đi", "làm tiếp", "làm tiếp đi", "làm", "làm hết", "làm đi",
    "continua", "continúa", "sigue", "continuar", "continuer", "weiter", "mach weiter", "продолжай", "дальше",
    "继续", "繼續", "続けて", "계속", "lanjut", "lanjutkan", "devam", "devam et",
}
ANSWERS = {"yes / ok", "go ahead", "do it", "go", "làm", "làm hết", "làm đi"}
GROUPS = {"yes": "yes / ok", "y": "yes / ok", "ok": "yes / ok", "okay": "yes / ok", "oke": "yes / ok",
          "sure": "yes / ok", "yep": "yes / ok", "try again": "try again", "retry": "try again", "again": "try again"}
INJECTED = re.compile(r"<(?:system|task|command|local-command|environment|user|turn|cross-session|bash|subagent|browser|ide|codex|external|send)[_-][a-z0-9_-]*[ >]"
                      r"|<(?!pasted_content)([a-z]+[_-][a-z0-9_-]*)[ >].*</\1>\s*\Z|# AGENTS.md|# Context from my IDE|# Files |Caveat: the messages below|Base directory for this skill"
                      r"|This session is being continued|\[SYSTEM NOTIFICATION|\[Request interrupted", re.S)
REQUEST = re.compile(r"^## My request[^\n]*\n", re.M)
BLOCK = re.compile(r"<(system-reminder|ide_opened_file|ide_selection|browser_instruction)\b.*?</\1>", re.S)
WAKE_UP = ("You said a job is still running, but nothing in this chat will wake you when it ends. If you can check that job with a command, "
           "start one background command that checks it at a sensible interval and exits when the job ends or fails, with a time limit. "
           "If you cannot, or no job is running, say so in one line and stop.")
INSTALL = "uvx --from git+https://github.com/technoob05/babysat babysat"
NOISE = re.compile(r'"type":"(item_completed|token_count|token_usage_record|world_state|reasoning|turn_context)"')
CAUSES = {
    "limit": ("you hit a usage limit", "a tool that resumes after the reset, such as unsnooze or claude-auto-retry"),
    "login": ("login or payment problem", "sign in again before a long run"),
    "error": ("network or server error", "keep the laptop awake; retry tools also cover this"),
    "stopped": ("you had stopped it yourself", "nothing to fix, this one was you"),
    "asked": ("it asked you a question", 'CLAUDE.md: "Pick a sensible default and go on. Ask only before something you cannot undo."'),
    "cut": ("it was cut off in the middle of work", "look for editor crashes, reloads and closed windows"),
    "waiting": ("it was waiting for a job that was still running", 'babysat --hook makes Claude start a check that wakes it (see the README)'),
    "ended": ("it ended its turn, and you wanted more", 'CLAUDE.md: "List every item first. Do not stop until each one is done or blocked."'),
    "start": ("first message we can see in that chat", ""),
}


FILLER = {"please", "pls", "plz", "now", "then", "bro", "đi", "nè", "coi", "á", "ạ", "nha", "nhé", "luôn", "bạn", "por", "favor", "bitte"}
STARTED = re.compile(rb'"backgroundTaskId": ?"(\w+)"|"toolUseResult": ?\{"taskId": ?"(\w+)", ?"timeoutMs"|"status": ?"async_launched", ?"agentId": ?"(\w+)"')
SPOKEN = re.compile(rb'"type": ?"(?:user|assistant)"')
SIDE = re.compile(rb'"isSidechain": ?true')
RUNNING = re.compile(r"""
 \b(?:still|currently|now)\s+(?:running|training|queued|building|uploading|downloading|in\s+progress|in\s+the\s+queue)\b
|\b(?:is|are)\s+(?:running|training|queued|building|in\s+progress)\b(?!\s+(?:fine|well|smoothly))
|\bwaiting\s+(?:for|on)\s+(?!you\b|your\b)(?:[\w`'./-]+\s+){0,6}?(?:to\s+(?:finish|complete|end|start)|jobs?|runs?|kernels?|build|ci|results?|agents?|queue)\b
|\bi(?:'|’)?(?:ll|\s+will)\s+(?:\w+\s+){1,8}?(?:when|once|as\s+soon\s+as|after)\s+(?!you\b)(?:[\w`'./-]+\s+){1,8}?(?:finish(?:es)?|completes?|ends?|lands?|done|ready|in|back|reports?)\b
|\b(?:when|once|as\s+soon\s+as)\s+(?!you\b)(?:[\w`'./-]+\s+){1,8}?(?:finish(?:es)?|completes?|ends?|lands?|done|ready|reports?),?\s+i(?:'|’)?(?:ll|\s+will)\b
|(?<!không\s)(?<!không\scòn\s)(?:đang|vẫn)\s+(?:\w+\s+){0,2}?(?:chạy|xếp\s+hàng|train|huấn\s+luyện|theo\s+dõi)\b
|(?:đang|vẫn)\s+chờ\s+(?=\w)(?!bạn|anh|em|chị|minh|người|phép|duyệt)
|\btự\s+(?:động\s+)?(?:báo|gọi)\b
|\b(?:khi|lúc)\s+[^.\n]{1,70}?(?:xong|kết\s+quả|về)\b[^.\n]{0,25}?\b(?:mình|tôi|em|hệ\s+thống)\b
""",re.I | re.X)
NEGATED = re.compile(r"(?:\b(?:no|nothing|none|not|never|neither|không|chưa|hết)\b|n['’]t\b)[^.!?\n]*$", re.I)
FINISHED = re.compile(rb"<task-id>(\w+)</task-id>")


def normal(text):
    return " ".join(re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFC", text.lower())).split())


def phrases(words):
    if not words:
        return []
    for n in range(min(3, len(words)), 0, -1):
        first = " ".join(words[:n])
        if n == 1 and misspelt(first):
            first = "continue"
        if first in NUDGES:
            rest = phrases(words[n:])
            if rest is not None:
                return [first] + rest
    return phrases(words[1:]) if words[0] in FILLER else None


def misspelt(word):
    return 6 <= len(word) <= 11 and ("u" in word and word[0] == "c" or word.startswith("contin")) \
        and word not in ("continued", "continues", "continuous", "continual", "continent", "continents", "contingent") \
        and difflib.SequenceMatcher(None, word, "continue").ratio() >= 0.8


def nudge(text):
    words = normal(text).split()
    if not words or len(words) > 8:
        return None
    labels = [GROUPS.get(p, p) for p in phrases(words) or ()]
    return next((x for x in labels if x not in ANSWERS), labels[0]) if labels else None


def texts(content):
    if isinstance(content, str):
        return [content]
    return [c["text"] for c in content or [] if isinstance(c, dict) and c.get("type") in ("text", "input_text", "output_text") and c.get("text")]


def typed(content):
    kept = [REQUEST.split(BLOCK.sub("", t))[-1].strip() for t in texts(content)]
    return "\n".join(t for t in kept if t and not INJECTED.match(t))


def asks(text):
    lines = [x.strip(" *_`") for x in text.strip().splitlines() if x.strip()]
    while lines and re.match(r"[-•+]\s|\(?\w[.)]\s", lines[-1]) and "?" not in lines[-1]:
        lines.pop()
    return any(re.search(r"[?？](?=[\s)*_\"”']|$)", x) for x in lines[-3:])


def ending(text):
    if asks(text):
        return "asked"
    words = "\n".join(x for x in unicodedata.normalize("NFC", text).splitlines() if not x.lstrip().startswith("|"))
    words = words[-700:]
    return "waiting" if any(not NEGATED.search(words[max(0, m.start() - 30):m.start()]) for m in RUNNING.finditer(words)) else "ended"


def stamp_of(raw):
    try:
        return str(json.loads(raw).get("timestamp"))
    except (TypeError, ValueError, AttributeError):
        return None


def claude_cause(raw):
    if raw is None:
        return "start"
    try:
        d = json.loads(raw)
    except ValueError:
        return "cut"
    message = d.get("message") or {}
    content = message.get("content") or []
    if d.get("type") == "user":
        return "stopped" if any(t.startswith("[Request interrupted") for t in texts(content)) else "cut"
    if d.get("isApiErrorMessage"):
        kind, words = str(d.get("error")), " ".join(texts(content))
        if "not your usage limit" in words:
            return "error"
        if kind == "rate_limit" or re.search(r"hit your .*limit|usage limit", words):
            return "limit"
        return "login" if kind in ("authentication_failed", "oauth_org_not_allowed", "billing_error") else "error"
    if message.get("model") == "<synthetic>" or message.get("stop_reason") in ("tool_use", "max_tokens") or content and not texts(content) or any(isinstance(c, dict) and c.get("type") == "tool_use" for c in content if not isinstance(content, str)):
        return "cut"
    return ending("\n".join(texts(content)))


def read_claude(path):
    before, jobs, wake = None, set(), None
    with open(path, "rb") as f:
        for raw in f:
            if b"<task-id>" in raw and b"<status>" in raw and b'"toolUseResult"' not in raw:
                jobs.difference_update(FINISHED.findall(raw))
            if not SPOKEN.search(raw) or SIDE.search(raw):
                continue
            if b'"toolUseResult"' in raw:
                jobs.update(next(filter(None, m)) for m in STARTED.findall(raw))
                before = raw
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if d.get("type") == "assistant":
                before = raw
                calls = (d.get("message") or {}).get("content")
                for c in calls if isinstance(calls, list) else ():
                    if isinstance(c, dict) and c.get("name") == "ScheduleWakeup":
                        wake = due(d.get("timestamp"), (c.get("input") or {}).get("delaySeconds"))
            if d.get("type") != "user" or d.get("isMeta") or d.get("isCompactSummary") or str(d.get("entrypoint")).startswith("sdk-"):
                continue
            content = (d.get("message") or {}).get("content")
            if any(t.startswith("[Request interrupted") for t in texts(content)):
                before = raw
                continue
            if (d.get("origin") or {}).get("kind", "human") != "human":
                continue
            text = typed(content)
            if text:
                yield str(d.get("timestamp")), text, (lambda b=before, w=bool(jobs) or wake is not None and when(str(d.get("timestamp"))) < wake: "waiting" if claude_cause(b) == "ended" and w else claude_cause(b)), (lambda b=before: stamp_of(b))
                wake = None
                if not nudge(text):
                    jobs.clear()
                before = raw


class Packed(Exception):
    pass


@contextlib.contextmanager
def opened(path):
    if path.suffix != ".zst":
        with open(path, encoding="utf-8", errors="replace") as f:
            yield f
        return
    try:
        try:
            from compression import zstd
        except ImportError:
            from backports import zstd
    except ImportError:
        if not shutil.which("zstd"):
            raise Packed
        job = subprocess.Popen(["zstd", "-dcq", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        try:
            yield job.stdout
            if not job.stdout.read(1) and job.wait():
                raise OSError
        finally:
            job.kill()
            job.stdout.close()
            job.wait()
    else:
        try:
            with zstd.open(path, "rt", encoding="utf-8", errors="replace") as f:
                yield f
        except zstd.ZstdError as e:
            raise OSError from e


def codex_error(words):
    if re.search(r"hit your .*limit|usage limit", words, re.I):
        return "limit"
    return "login" if re.search(r"\b401\b|unauthorized|sign in|log in", words, re.I) else "error"


def read_codex(path):
    state, moved = "start", None
    with opened(path) as f:
        for raw in f:
            if NOISE.search(raw, 0, 200):
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            p = d.get("payload") or {}
            kind = p.get("type")
            if d.get("type") == "session_meta" and (p.get("thread_source", "user") != "user" or p.get("source") == "exec" or "subagent" in str(p.get("source"))):
                return
            if kind == "turn_aborted":
                state = "stopped"
            elif kind == "error":
                state = codex_error(str(p.get("message")))
            elif str(kind).endswith(("_call", "_call_output")):
                state = "cut"
            elif kind == "message" and p.get("role") == "assistant":
                state = ending("\n".join(texts(p.get("content"))))
            elif d.get("type") == "response_item" and kind == "message" and p.get("role") == "user":
                text = typed(p.get("content"))
                if text:
                    yield str(d.get("timestamp")), text, (lambda s=state: s), (lambda t=moved: t)
                    state = "cut"
            setup = p.get("role") in ("developer", "system") or p.get("role") == "user" and not typed(p.get("content"))
            if (d.get("type") == "response_item" and not setup or kind in ("error", "turn_aborted")) and d.get("timestamp"):
                moved = str(d["timestamp"])


def will_wake(path, now):
    jobs, crons, wake = set(), {}, None
    with open(path, "rb") as f:
        for raw in f:
            if b"<task-id>" in raw and b"<status>" in raw and b'"toolUseResult"' not in raw:
                jobs.difference_update(FINISHED.findall(raw))
            if b'"toolUseResult"' in raw:
                jobs.update(next(filter(None, m)) for m in STARTED.findall(raw))
                if b'"humanSchedule"' in raw:
                    made = json.loads(raw)["toolUseResult"]
                    if isinstance(made, dict) and made.get("id"):
                        crons[made["id"]] = float("inf") if made.get("recurring") else (made.get("nextFireAt") or 0) / 1000
            elif b"ScheduleWakeup" in raw or b"CronDelete" in raw:
                d = json.loads(raw)
                for c in (d.get("message") or {}).get("content") or []:
                    if isinstance(c, dict) and c.get("name") == "ScheduleWakeup":
                        wake = due(d.get("timestamp"), (c.get("input") or {}).get("delaySeconds"))
                    elif isinstance(c, dict) and c.get("name") == "CronDelete":
                        crons.pop((c.get("input") or {}).get("id"), None)
    return bool(jobs) or any(now.timestamp() < at for at in crons.values()) or wake is not None and now < wake


def hook(stream):
    try:
        d = json.load(stream)
        if d.get("stop_hook_active") or ending(d.get("last_assistant_message") or "") != "waiting":
            return None
        # A live cron is authoritative even on events that omit background_tasks.
        if d.get("background_tasks") or d.get("session_crons"):
            return None
        if "background_tasks" not in d and will_wake(d["transcript_path"], dt.datetime.now(dt.timezone.utc)):
            return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return json.dumps({"decision": "block", "reason": WAKE_UP})


def due(stamp, seconds):
    try:
        return when(stamp) + dt.timedelta(seconds=float(seconds))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def minutes(before, at):
    try:
        gap = (at - when(before)).total_seconds() / 60
    except (AttributeError, TypeError, ValueError):
        return None
    return gap if gap >= 0 else None


def when(stamp):
    at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=dt.timezone.utc)


def drop_copies(rows):
    kept, last = [], {}
    for r in rows:
        same, anywhere = last.get((r["session"], r["text"])), last.get(r["text"])
        if r["nudge"] and (same and (r["at"] - same).total_seconds() < 10 or anywhere and (r["at"] - anywhere).total_seconds() < 2):
            continue
        last[r["session"], r["text"]] = last[r["text"]] = r["at"]
        kept.append(r)
    return kept


def chats(root, locked):
    for folder, inner, names in os.walk(root, onerror=lambda e: None if isinstance(e, FileNotFoundError) else locked.append(e)):
        inner.sort()
        yield from (Path(folder, name) for name in sorted(names) if ".jsonl" in name and name.endswith((".jsonl", ".zst")))


def imports(codex):
    try:
        records = json.loads((codex / "external_agent_session_imports.json").read_text(encoding="utf-8"))["records"]
        return {r["imported_thread_id"]: r["imported_at"] for r in records if isinstance(r, dict) and isinstance(r.get("imported_at"), (int, float))}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def collect(home, since=None):
    rows, seen, locked = [], set(), []
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex")
    unread = packed = 0
    copied = imports(codex)
    files, understood = Counter(), Counter()
    for agent, root, read in (("Claude Code", claude / "projects", read_claude), ("Codex", codex / "sessions", read_codex),
                              ("Codex", codex / "archived_sessions", read_codex)):
        for path in chats(root, locked):
            if "subagents" in path.parts:
                continue
            files[agent] += 1
            chat = path.name.split(".jsonl")[0][-36:]
            try:
                for stamp, text, cause, before in read(path):
                    try:
                        at = when(stamp)
                    except ValueError:
                        continue
                    understood[agent] += 1
                    if agent == "Codex" and at.timestamp() <= copied.get(chat, 0) + 5 or (agent, stamp, text) in seen or since and at < since:
                        continue
                    seen.add((agent, stamp, text))
                    label = nudge(text)
                    why = cause() if label else None
                    if why == "asked" and label in ANSWERS:
                        label = why = None
                    rows.append({"at": at, "agent": agent, "session": agent + chat, "text": normal(text), "nudge": label,
                                 "cause": why, "still": minutes(before(), at) if label else None})
            except Packed:
                packed += 1
            except (OSError, ValueError, TypeError, AttributeError, EOFError):
                unread += 1
    for agent in files:
        if files[agent] >= 2 and not understood[agent] and not (agent == "Codex" and packed):
            print("Found %d %s chats but no typed message in them. The chat format may have changed: please open an issue." % (files[agent], agent), file=sys.stderr)
    rows.sort(key=lambda r: r["at"])
    return drop_copies(rows), unread + len(locked), packed


def summary(rows):
    nudges = [r for r in rows if r["nudge"]]
    streak, best = Counter(), 0
    still = [r["still"] for r in nudges if r["still"] is not None]
    for r in rows:
        streak[r["session"]] = streak[r["session"]] + 1 if r["nudge"] else 0
        best = max(best, streak[r["session"]])
    return {
        "messages": len(rows), "sessions": len({r["session"] for r in rows}), "nudges": len(nudges), "longest_chain": best,
        "first_day": str(rows[0]["at"].astimezone().date()) if rows else None, "last_day": str(rows[-1]["at"].astimezone().date()) if rows else None,
        "median_minutes_still": round(statistics.median(still), 1) if still else None,
        "agents": dict(Counter(r["agent"] for r in rows)), "words": dict(Counter(r["nudge"] for r in nudges).most_common()),
        "causes": dict(Counter(r["cause"] for r in nudges).most_common()),
    }


def share(part, whole):
    return "%d%%" % round(100 * part / whole) if part * 100 >= whole or not part else "<1%"


def stood_still(m):
    if m is None or m < 1:
        return []
    length = "%d minutes" % round(m) if round(m) != 1 else "1 minute"
    return ["  Half of the time, the agent had stood still for %s or more." % (length if m < 120 else "%d hours" % round(m / 60))]


def share_text(s):
    if not s["nudges"]:
        return "I never had to tell my coding agent to continue. What is your number?\n" + INSTALL
    ratio = round(s["messages"] / s["nudges"])
    cause, n = next(iter(s["causes"].items()))
    first = "1 in %d of my messages to my coding agent" % ratio if s["messages"] / s["nudges"] >= 1.5 else "Most of my messages to my coding agent"
    return "%s only told it to keep going.\nMost common reason: %s (%s).\nWhat is your number?\n%s" % (first, CAUSES[cause][0], share(n, s["nudges"]), INSTALL)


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
            "  That is %s nudges. The longest run in one chat was %d in a row." % (format(s["nudges"], ","), s["longest_chain"]), *stood_still(s["median_minutes_still"]), "",
            "  " + paint("1", "What you typed")]
    top = max(s["words"].values())
    for word, n in list(s["words"].items())[:5]:
        out.append("  %-12s %5s  %s" % (word, format(n, ","), paint("33", "█" * max(1, round(24 * n / top)))))
    out += ["", "  " + paint("1", "What had happened just before")]
    for cause, n in s["causes"].items():
        out.append("  %4s  %s" % (share(n, s["nudges"]), CAUSES[cause][0]))
    fixes = [c for c in s["causes"] if CAUSES[c][1] and c != "stopped"][:2]
    if fixes:
        out += ["", "  " + paint("1", "Worth trying (--split DAY shows whether it helped)")]
        for c in fixes:
            out += ["  - " + CAUSES[c][0] + ":", "    " + CAUSES[c][1]]
    return "\n".join(out + ["", paint("2", "  Read on this computer only. This report shows none of your other messages."), ""])


def compare(rows, day, title=""):
    out = ["", "  Before and from %s%s" % (day, title), "", "  %-46s %10s %10s" % ("", "before", "from then")]
    halves = [summary([r for r in rows if (r["at"].astimezone().date() >= day) == late]) for late in (False, True)]
    out.append("  %-46s %10s %10s" % ("messages you typed", *(format(h["messages"], ",") for h in halves)))
    rate = [["%.1f%%" % (100 * n / h["messages"]) if h["messages"] else "none" for n in (h["nudges"], *(h["causes"].get(c, 0) for c in CAUSES))] for h in halves]
    for i, name in enumerate(["all nudges"] + ["- " + CAUSES[c][0] for c in CAUSES]):
        if {rate[0][i], rate[1][i]} - {"0.0%", "none"}:
            out.append("  %-46s %10s %10s" % (name, rate[0][i], rate[1][i]))
    if min(h["nudges"] for h in halves) < 30:
        out += ["", "  One side has fewer than 30 nudges, so a difference may be chance."]
    return "\n".join(out + ["", "  Shares of all messages you typed. Other things may have changed on that day too.", ""])


def example(home):
    folder = home / ".claude" / "projects" / "example"
    folder.mkdir(parents=True)
    start, n = dt.datetime(2026, 12, 1, 9, tzinfo=dt.timezone.utc), 0
    plan = ["work"] * 38 + ["waiting"] * 4 + ["limit"] * 3 + ["ended"] * 2 + ["cut"]
    for chat in range(4):
        lines = []
        for step in range(48):
            kind = plan[(step * 7 + chat) % 48]
            reply = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Part one is done."}], "stop_reason": "end_turn"}}
            if kind == "limit":
                reply.update(isApiErrorMessage=True, error="rate_limit")
            elif kind == "waiting":
                reply["message"]["content"][0]["text"] = "The job is still running."
            elif kind == "cut":
                reply["message"] = {"content": [{"type": "tool_use", "name": "Bash"}], "stop_reason": "tool_use"}
            n += 1
            say = "task number %d" % n if kind == "work" else "try again" if kind == "cut" else "continue"
            lines += [reply, {"type": "user", "timestamp": (start + dt.timedelta(hours=n)).isoformat(), "message": {"content": say}}]
        (folder / ("chat%d.jsonl" % chat)).write_text("\n".join(json.dumps(x, separators=(",", ":")) for x in lines), encoding="utf-8")


def days(text):
    n = float(text)
    if not n > 0:
        raise argparse.ArgumentTypeError("use a number above 0")
    return min(n, 36500)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="babysat", description="How often did you have to tell your coding agent to continue, and why?")
    ap.add_argument("--days", type=days, help="only the last N days")
    ap.add_argument("--split", metavar="YYYY-MM-DD", type=dt.date.fromisoformat, help="compare before and from this day")
    ap.add_argument("--also", metavar="WORDS", action="append", default=[], help="count this phrase as a nudge too, up to 3 words")
    ap.add_argument("--hook", action="store_true", help="for a Claude Code Stop hook: ask Claude to watch the job it is waiting for")
    ap.add_argument("--share", action="store_true", help="a short text to post, counts only")
    ap.add_argument("--json", action="store_true", help="counts as JSON")
    ap.add_argument("--demo", action="store_true", help="made-up chats instead of yours")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args(argv)
    if a.demo and a.days:
        ap.error("--days does not work with --demo, its dates are fixed")
    if a.hook:
        print(hook(sys.stdin) or "", end="")
        return 0
    for extra in a.also:
        if not 1 <= len(normal(extra).split()) <= 3:
            ap.error("--also takes 1 to 3 words")
    added = {normal(extra) for extra in a.also} - NUDGES
    NUDGES.update(added)
    try:
        return run(a)
    finally:
        NUDGES.difference_update(added)


def run(a):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days) if a.days else None
    if a.demo:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        os.environ.pop("CODEX_HOME", None)
        with tempfile.TemporaryDirectory() as folder:
            example(Path(folder))
            rows, unread, packed = collect(Path(folder))
    else:
        rows, unread, packed = collect(Path.home(), since)
    if unread:
        print("%d chat files or folders could not be read to the end" % unread, file=sys.stderr)
    if packed:
        print("%d compressed Codex chats were skipped. Install zstd or use Python 3.14 to count them." % packed, file=sys.stderr)
    if not rows:
        print("No messages typed to Claude Code or Codex found here. Try: babysat --demo", file=sys.stderr)
        return 1
    s = summary(rows)
    if a.split:
        s = {"before": summary([r for r in rows if r["at"].astimezone().date() < a.split]), "from": summary([r for r in rows if r["at"].astimezone().date() >= a.split])} if a.json else s
    if os.name == "nt":
        os.system("")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    title = " (example data)" if a.demo else ""
    if a.share and not a.split:
        print(share_text(s) + title)
        return 0
    if a.demo:
        s["example"] = True
    print(json.dumps(s, indent=2, ensure_ascii=False) if a.json else compare(rows, a.split, title) if a.split else report(s, sys.stdout.isatty() and "NO_COLOR" not in os.environ, title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
