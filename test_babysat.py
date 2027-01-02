import datetime as dt
import io
import itertools
import json
import os
import random
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import babysat

CLOCK = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def user(text, minute, **more):
    return {"type": "user", "timestamp": (CLOCK + dt.timedelta(minutes=minute)).isoformat().replace("+00:00", "Z"), "message": {"content": text}, **more}


def reply(text="Done.", stop="end_turn", **more):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}], "stop_reason": stop, "model": "m"}, **more}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        clean = mock.patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        os.environ.pop("CODEX_HOME", None)

    def write(self, lines, name="a.jsonl", root=".claude/projects/p"):
        path = self.home / root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x, separators=(",", ":")) for x in lines), encoding="utf-8")

    def rows(self, *lines, **more):
        self.write(lines, **more)
        return babysat.collect(self.home)[0]

    def cause(self, *before):
        return self.rows(user("start the work", 0), *before, user("continue", 5))[-1]["cause"]


class Words(unittest.TestCase):
    def test_nudges(self):
        for text in ("continue", "Continue :", "contineu", "conitnue", "cntinue", "tiếp tục đi", "继续", "please continue", "continue đi nè", "ok continue please", "continue làm tiếp đi nè", "oke làm đi nè", "yes, continue", "continue continue"):
            self.assertTrue(babysat.nudge(text), text)

    def test_real_requests_are_not_nudges(self):
        for text in ("continue with the tests in part two", "container", "continuous", "no", "", "???", "fix it", "confine", "context", "please", "làm slide đi", "yes delete them", "continue x20", "go to the next one"):
            self.assertIsNone(babysat.nudge(text), text)


class Causes(Base):
    def test_each_cause(self):
        self.assertEqual(self.cause(reply()), "ended")
        self.assertEqual(self.cause(reply("Shall I push it?")), "asked")
        self.assertEqual(self.cause(reply("You've hit your 5-hour limit", isApiErrorMessage=True, error="rate_limit")), "limit")
        self.assertEqual(self.cause(reply("API Error", isApiErrorMessage=True, error="server_error")), "error")
        self.assertEqual(self.cause(reply("Sign in", isApiErrorMessage=True, error="authentication_failed")), "login")
        self.assertEqual(self.cause(reply(), user("[Request interrupted by user]", 2)), "stopped")
        self.assertEqual(self.cause(reply("x", "tool_use")), "cut")
        self.assertEqual(self.cause(reply(), user("output", 2, toolUseResult={})), "cut")
        self.assertEqual(self.cause(), "cut")

    def test_filler_line_after_a_restart_is_a_cut(self):
        filler = reply("No response requested.", "stop_sequence")
        filler["message"]["model"] = "<synthetic>"
        self.assertEqual(self.cause(filler), "cut")

    def test_yes_to_a_question_is_an_answer_not_a_nudge(self):
        self.assertIsNone(self.rows(user("a", 0), reply("Shall I push it?"), user("yes", 5))[-1]["nudge"])
        self.assertEqual(self.rows(user("a", 0), reply("Pushed."), user("yes", 5))[-1]["nudge"], "yes / ok")

    def test_waiting_for_a_job(self):
        start = user("x", 1, toolUseResult={"backgroundTaskId": "b1"})
        end = user("<task-notification><task-id>b1</task-id><status>completed</status>", 2)
        wake = {"type": "assistant", "timestamp": user("", 1)["timestamp"], "message": {"content": [{"type": "tool_use", "name": "ScheduleWakeup", "input": {"delaySeconds": 600}}], "stop_reason": "tool_use"}}
        self.assertEqual(self.cause(start, reply()), "waiting")
        self.assertEqual(self.cause(start, end, reply()), "ended")
        self.assertEqual(self.cause(wake, reply()), "waiting")
        self.assertEqual(self.rows(user("a", 0), wake, reply(), user("continue", 30))[-1]["cause"], "ended")
        watch = user("x", 1, toolUseResult={"taskId": "b1", "timeoutMs": 9})
        event = user("<task-notification><task-id>b1</task-id><event>50%</event>", 2)
        self.assertEqual(self.cause(watch, event, reply()), "waiting")
        self.assertEqual(self.cause(watch, event, end, reply()), "ended")
        self.assertEqual(self.cause(start, reply(), user("new request", 3), reply()), "ended")

    def test_first_message(self):
        self.assertEqual(self.rows(user("continue", 0))[0]["cause"], "start")


class Reading(Base):
    def test_only_typed_messages_count(self):
        rows = self.rows(user("hello", 0), user("continue", 1, isSidechain=True), user("continue", 2, isMeta=True),
                         user("continue", 3, entrypoint="sdk-cli"), user("continue", 4, origin={"kind": "task"}),
                         user("<system-reminder>continue</system-reminder>", 5), user("<task-notification>x", 6), "{broken")
        self.assertEqual([r["text"] for r in rows], ["hello"])

    def test_machine_tags_and_editor_context(self):
        rows = self.rows(user("<subagent_notification>\ncontinue", 0), user("# Context from my IDE setup:\nx", 1),
                         user("# Context from my IDE setup:\nx\n## My request for Codex:\ncontinue", 2), user("<3 thanks", 3))
        self.assertEqual([r["text"] for r in rows], ["continue", "3 thanks"])

    def test_subagent_files_are_skipped(self):
        self.assertEqual(self.rows(user("continue", 0), root=".claude/projects/p/s/subagents"), [])

    def test_resumed_chat_copies_count_once(self):
        self.write([user("continue", 0)], "a.jsonl")
        self.assertEqual(len(self.rows(user("continue", 0), user("more", 1), name="b.jsonl")), 2)

    def test_same_nudge_within_ten_seconds_counts_once(self):
        self.assertEqual(len(self.rows(user("continue", 0), user("continue", 0.1), user("continue", 1))), 2)

    def test_odd_lines_do_not_stop_the_count(self):
        naive = user("continue", 3)
        naive["timestamp"] = "2026-12-01T00:03:00"
        rows = self.rows(user("a", 0), {"type": "assistant", "message": {"content": None}}, user("continue", 1), user("b", 2), naive,
                         {**user("x", 4), "timestamp": None}, '["\\"type\\":\\"user\\""]', user("c", 5))
        self.assertEqual([r["text"] for r in rows], ["a", "continue", "b", "continue", "c"])

    def test_compressed_codex_chats(self):
        line = json.dumps({"type": "response_item", "timestamp": user("", 0)["timestamp"],
                           "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "continue"}]}})
        folder = self.home / ".codex/sessions"
        folder.mkdir(parents=True)
        (folder / "a.jsonl").write_text(line, encoding="utf-8")
        try:
            from compression import zstd
        except ImportError:
            if not shutil.which("zstd"):
                (folder / "a.jsonl").rename(folder / "a.jsonl.zst")
                self.assertEqual(babysat.collect(self.home), ([], 0, 1))
                return
            subprocess.run(["zstd", "-q", "--rm", str(folder / "a.jsonl")], check=True)
        else:
            (folder / "a.jsonl.zst").write_bytes(zstd.compress(line.encode()))
            (folder / "a.jsonl").unlink()
        self.assertEqual([r["nudge"] for r in babysat.collect(self.home)[0]], ["continue"])

    @unittest.skipUnless(shutil.which("zstd"), "needs zstd")
    def test_large_compressed_subagent_chat_is_left_early(self):
        folder = self.home / ".codex/sessions"
        folder.mkdir(parents=True)
        head = json.dumps({"type": "session_meta", "payload": {"thread_source": "subagent"}})
        (folder / "a.jsonl").write_text(head + "\n" + "\n".join(str(i) * 9 for i in range(200000)), encoding="utf-8")
        subprocess.run(["zstd", "-q", "--rm", str(folder / "a.jsonl")], check=True)
        self.assertEqual(babysat.collect(self.home), ([], 0, 0))

    def test_codex(self):
        def item(role, text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"],
                    "payload": {"type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}
        rows = self.rows({"type": "session_meta", "payload": {}}, item("user", "start", 0), item("assistant", "Go on?", 1), item("user", "yes", 2),
                         {"type": "event_msg", "payload": {"type": "turn_aborted"}}, item("user", "continue", 3), root=".codex/sessions/2026")
        self.assertEqual([r["cause"] for r in rows], [None, None, "stopped"])
        self.assertEqual(self.rows({"type": "session_meta", "payload": {"source": "exec"}}, item("user", "x", 9), name="b.jsonl", root=".codex/sessions/2025"), rows)


class Review(Base):
    def codex_error(self, message):
        def item(text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"],
                    "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}
        return self.rows(item("start", 0), {"type": "event_msg", "payload": {"type": "error", "message": message}}, item("continue", 5),
                         root=".codex/sessions")[-1]["cause"]

    def test_polite_answer(self):
        self.assertIsNone(self.rows(user("a", 0), reply("Shall I push it?"), user("go ahead please", 5))[-1]["nudge"])

    def test_question_followed_by_more_words(self):
        self.assertIsNone(self.rows(user("a", 0), reply("Shall I push it? I can also open a pull request."), user("yes", 5))[-1]["nudge"])

    def test_link_is_not_a_question(self):
        self.assertEqual(self.cause(reply("See https://x.org/a?b=1 for more.")), "ended")

    def test_torn_tool_line(self):
        rows = self.rows(user("a", 0), '{"type":"user","toolUseResult":{"stdout":"abc', user("continue", 5), user("b", 6))
        self.assertEqual([r["cause"] for r in rows], [None, "cut", None])

    def test_two_windows_at_once(self):
        self.write([user("continue", 0)], "a.jsonl")
        self.assertEqual(len(self.rows(user("continue", 0.1), name="b.jsonl")), 2)
        self.assertEqual(len(self.rows(user("continue", 0.02), name="b.jsonl")), 1)

    def test_broken_archive(self):
        self.write([user("a", 0)])
        self.write(["not zstd"], "a.jsonl.zst", ".codex/sessions")
        rows, unread, packed = babysat.collect(self.home)
        self.assertEqual((len(rows), unread + packed), (1, 1))

    def test_every_sdk_run_is_left_out(self):
        self.assertEqual(self.rows(user("continue", 0, entrypoint="sdk-py")), [])

    def test_codex_errors(self):
        self.assertEqual(self.codex_error("exceeded retry limit, last status: 500 Internal Server Error"), "error")
        self.assertEqual(self.codex_error("You've hit your usage limit. Try again at 1:55 PM."), "limit")
        self.assertEqual(self.codex_error("unexpected status 401 Unauthorized"), "login")

    def test_typed_html_counts(self):
        self.assertEqual(len(self.rows(user("<div> is not centred", 0))), 1)


class SecondReview(Base):
    def codex(self, *middle, meta=None):
        def item(role, text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"],
                    "payload": {"type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}
        return self.rows({"type": "session_meta", "payload": meta or {}}, item("user", "start", 0), item("assistant", "I will look.", 1), *middle,
                         item("user", "continue", 5), root=".codex/sessions")

    def test_server_throttle_is_not_your_limit(self):
        self.assertEqual(self.cause(reply("API Error: Server is temporarily limiting requests (not your usage limit)", isApiErrorMessage=True, error="rate_limit")), "error")

    def test_truncated_replies(self):
        self.assertEqual(self.cause(reply("half a sen", "max_tokens")), "cut")
        self.assertEqual(self.cause({"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "x"}], "stop_reason": None}}), "cut")

    def test_codex_cut_during_web_search(self):
        self.assertEqual(self.codex({"type": "response_item", "payload": {"type": "web_search_call"}})[-1]["cause"], "cut")
        self.assertEqual(self.codex()[-1]["cause"], "ended")

    def test_old_codex_subagents(self):
        self.assertEqual(self.codex(meta={"source": {"subagent": "review"}}), [])

    def test_combining_accents(self):
        self.assertTrue(babysat.nudge("ti\u00ea\u0301p"))

    def test_more_misspellings(self):
        for word in ("contine", "continu", "contiune"):
            self.assertEqual(babysat.nudge(word), "continue", word)
        for word in ("continent", "contains", "continual", "combine"):
            self.assertIsNone(babysat.nudge(word), word)

    def test_typed_custom_element(self):
        self.assertEqual(len(self.rows(user("<my-button> does not render", 0), user("<new_machine_tag>\nx\n</new_machine_tag>", 1),
                                       user("<external_page_1_of_1>\nx", 2), user("<pasted_content id=\"1\">\nx\n</pasted_content>", 3))), 2)

    def test_question_with_options(self):
        self.assertEqual(self.cause(reply("Which one?\n\n1. Red\n2. Blue\n- Green\n- None")), "asked")

    def test_quoted_job_text(self):
        self.assertEqual(self.cause(user("x", 1, toolUseResult={"stdout": 'running in background with ID: abc "backgroundTaskId":"b2"'}), reply()), "ended")

    def test_new_time_format_is_reported(self):
        for i in range(2):
            self.write([{**user("a", 0), "timestamp": 1796083200}], "%d.jsonl" % i)
        err = io.StringIO()
        with redirect_stderr(err):
            babysat.collect(self.home)
        self.assertIn("format may have changed", err.getvalue())


class SaysItIsWaiting(Base):
    def test_waiting_words(self):
        for text in ("The Kaggle kernel is still running.", "I'll report back when the job finishes.", "Once the build is done, I'll run the tests.",
                     "Waiting for the Slurm job to finish.", "Kernel vẫn đang chạy, xong thì hệ thống tự gọi tôi lại.", "Training is in progress on Modal."):
            self.assertEqual(self.cause(reply(text)), "waiting", text)

    def test_finished_words(self):
        for text in ("All tests pass and the fix is pushed.", "The server is running fine now.", "I'm waiting for your decision.", "I will add tests next.",
                     "When you are ready, I'll push it.", "Không còn kernel nào đang chạy.", "Nothing is still running.", "Reload it when no agent is running.", "The job isn't still running.", "Mình đang chờ bạn quyết.", "| job | still running |",
                     "The loop stops when the queue is empty."):
            self.assertEqual(self.cause(reply(text)), "ended", text)

    def test_codex_says_it_too(self):
        def item(role, text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"],
                    "payload": {"type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}
        rows = self.rows(item("user", "a", 0), item("assistant", "The job is still running.", 1), item("user", "continue", 5), root=".codex/sessions")
        self.assertEqual(rows[-1]["cause"], "waiting")


class Hook(Base):
    def ask(self, *lines, last="The Kaggle kernel is still running.", **more):
        self.write(lines or [user("a", 0)])
        event = {"transcript_path": str(self.home / ".claude/projects/p/a.jsonl"), "last_assistant_message": last, **more}
        return babysat.hook(io.StringIO(json.dumps(event)))

    def test_asks_once_when_nothing_will_wake_it(self):
        self.assertEqual(json.loads(self.ask())["decision"], "block")
        self.assertIsNone(self.ask(stop_hook_active=True))

    def test_stays_quiet(self):
        started = user("x", 1, toolUseResult={"backgroundTaskId": "b1"})
        end = user("<task-notification><task-id>b1</task-id><status>completed</status>", 2)
        self.assertIsNone(self.ask(last="All done."))
        self.assertIsNone(self.ask(last="The job is still running. Shall I wait?"))
        self.assertIsNone(self.ask(started))
        self.assertIsNotNone(self.ask(started, end))

    def test_uses_the_task_list_of_claude_code(self):
        self.assertIsNone(self.ask(background_tasks=[{"id": "b1", "status": "running"}], session_crons=[]))
        self.assertIsNone(self.ask(background_tasks=[], session_crons=[{"id": "c1"}]))
        self.assertIsNotNone(self.ask(user("x", 1, toolUseResult={"backgroundTaskId": "gone"}), background_tasks=[], session_crons=[]))

    def test_live_crons_do_not_require_background_task_field(self):
        self.assertIsNone(self.ask(session_crons=[{"id": "c1"}]))
        self.assertIsNotNone(self.ask(session_crons=[]))
        self.assertIsNone(self.ask(user("x", 1, toolUseResult={"backgroundTaskId": "b1"}), session_crons=[]))
        self.assertIsNone(self.ask(background_tasks=[{"id": "b1", "status": "running"}]))
        self.assertIsNotNone(self.ask(background_tasks=[]))

    def test_hook_matches_finite_decision_model(self):
        # Background has three states; cron is absent, empty, or live.
        # Each of the 72 well-formed state combinations is checked against an
        # independent priority table, including whether legacy lookup occurs.
        for reentry, waiting, bg, cron, legacy in itertools.product(
                (False, True), (False, True), ("absent", "empty", "live"),
                ("absent", "empty", "live"), (False, True)):
            with self.subTest(reentry=reentry, waiting=waiting, bg=bg, cron=cron, legacy=legacy):
                event = {
                    "transcript_path": "synthetic-unused",
                    "last_assistant_message": "The job is still running." if waiting else "Done.",
                    "stop_hook_active": reentry,
                }
                if bg != "absent":
                    event["background_tasks"] = [{"id": "b1"}] if bg == "live" else []
                if cron != "absent":
                    event["session_crons"] = [{"id": "c1"}] if cron == "live" else []
                # Model: the explicit event controls take priority, then
                # a legacy transcript check is used only when necessary.
                fallback = False
                if reentry or not waiting or cron == "live" or bg == "live":
                    block = False
                elif bg == "empty":
                    block = True
                else:
                    fallback = True
                    block = not legacy
                with mock.patch.object(babysat, "will_wake", return_value=legacy) as read:
                    actual = babysat.hook(io.StringIO(json.dumps(event)))
                self.assertEqual(actual is not None, block)
                self.assertEqual(read.call_count, int(fallback))
                if block:
                    self.assertEqual(json.loads(actual)["decision"], "block")

    def test_broken_input_never_blocks(self):
        for text in ("", "[]", "{}", '{"last_assistant_message": "The job is still running."}',
                     '{"last_assistant_message": "The job is still running.", "transcript_path": "/none"}'):
            self.assertIsNone(babysat.hook(io.StringIO(text)), text)


class SameAsTheProofs(unittest.TestCase):
    def test_words(self):
        def built(words):
            return not words or words[0] in babysat.FILLER and built(words[1:]) \
                or any(" ".join(words[:n]) in babysat.NUDGES and built(words[n:]) for n in range(1, min(3, len(words)) + 1))
        for size in range(6):
            for words in itertools.product(("go", "on", "try", "again", "please", "tests"), repeat=size):
                self.assertEqual(babysat.phrases(list(words)) is not None, bool(built(words)), words)

    def test_copies(self):
        def copy_of(k, r):
            gap = (r["at"] - k["at"]).total_seconds()
            return k["text"] == r["text"] and (k["session"] == r["session"] and gap < 10 or gap < 2)
        dice = random.Random(1)
        for _ in range(500):
            times = sorted(dice.randrange(60) for _ in range(12))
            rows = [{"at": CLOCK + dt.timedelta(seconds=t), "session": dice.choice("abc"), "text": text, "nudge": text != "real"}
                    for t, text in zip(times, dice.choices(["continue", "go on", "real"], k=12))]
            kept = []
            for r in rows:
                if not (r["nudge"] and any(copy_of(k, r) for k in kept)):
                    kept.append(r)
            self.assertEqual(babysat.drop_copies(rows), kept)

    def test_a_long_burst_is_not_one_message(self):
        rows = [{"at": CLOCK + dt.timedelta(seconds=9 * i), "session": "a", "text": "continue", "nudge": "continue"} for i in range(10)]
        self.assertEqual(len(babysat.drop_copies(rows)), 5)


class ThirdReview(Base):
    run_main = lambda self, *args: Report.run_main(self, *args)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "needs file permissions")
    def test_locked_folder_does_not_show_its_path(self):
        self.write([user("a", 0)])
        self.write([user("b", 1)], root=".claude/projects/SECRET")
        locked = self.home / ".claude/projects/SECRET"
        for folder, code in ((locked, 0), (self.home / ".claude", 1)):
            folder.chmod(0)
            try:
                got = self.run_main()
            finally:
                folder.chmod(0o700)
            self.assertEqual(got[0], code)
            self.assertIn("could not be read", got[2])
            self.assertNotIn(str(self.home), got[2])
            self.assertNotIn("SECRET", got[2])

    def test_only_a_live_schedule_keeps_the_hook_quiet(self):
        def call(name, **given):
            return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": given}], "stop_reason": "tool_use"}}

        def made(**more):
            return user("x", 1, toolUseResult={"id": "c1", "humanSchedule": "x", "recurring": False, "nextFireAt": 0, **more})
        create = call("CronCreate", cron="7 * * * *", prompt="look")
        later = dt.datetime.now(dt.timezone.utc).timestamp() * 1000 + 60000
        ask = lambda *lines: Hook.ask(self, user("a", 0), *lines)
        self.assertIsNotNone(ask(create, user("x", 1, toolUseResult="Error: bad cron")))
        self.assertIsNone(ask(create, made(nextFireAt=later)))
        self.assertIsNone(ask(create, made(recurring=True)))
        self.assertIsNotNone(ask(create, made()))
        self.assertIsNotNone(ask(create, made(recurring=True), call("CronDelete", id="c1")))

    def test_two_agents_do_not_share_a_chat(self):
        def codex(text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"], "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}
        self.write([user("build it", 0), user("continue", 1)])
        self.write([codex("build it", 0), codex("continue", 1.1)], root=".codex/sessions")
        s = json.loads(self.run_main("--json")[1])
        self.assertEqual((s["messages"], s["sessions"], s["nudges"]), (4, 2, 2))

    def test_spaces_in_the_json(self):
        lines = [user("a", 0), user("b", 1, isSidechain=True), user("x", 1, toolUseResult={"backgroundTaskId": "b1"}), reply(), user("continue", 5)]
        self.write([json.dumps(x) for x in lines])
        rows = babysat.collect(self.home)[0]
        self.assertEqual([(r["text"], r["cause"]) for r in rows], [("a", None), ("continue", "waiting")])

    def test_time_since_a_codex_error(self):
        def item(text, minute):
            return {"type": "response_item", "timestamp": user("", minute)["timestamp"], "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}
        for payload in ({"type": "error", "message": "stream failed"}, {"type": "turn_aborted"}):
            event = {"type": "event_msg", "timestamp": user("", 59)["timestamp"], "payload": payload}
            self.assertEqual(self.rows(item("a", 0), event, item("continue", 60), root=".codex/sessions")[-1]["still"], 1)

    def test_demo_refuses_days(self):
        with self.assertRaises(SystemExit):
            self.run_main("--demo", "--days", "7")


class OtherComputer(Base):
    codex = SecondReview.codex

    def imported(self, at, *minutes):
        self.write([user("start the work", 0), reply(), user("continue", 5)])
        chat = "00000000-1111-2222-3333-444444444444"
        lines = [{"type": "response_item", "timestamp": user("", m)["timestamp"], "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": w}]}} for m, w in minutes]
        self.write(lines, name="rollout-2026-12-01T00-00-00-%s.jsonl" % chat, root=".codex/sessions/2026")
        self.write([json.dumps({"records": [{"imported_thread_id": chat, "imported_at": at}]})], name="external_agent_session_imports.json", root=".codex")
        return babysat.collect(self.home)[0]

    def test_chats_copied_into_codex_count_once(self):
        at = int((CLOCK + dt.timedelta(minutes=90)).timestamp())
        rows = self.imported(at, (90, "start the work"), (90, "continue"), (95, "go on"))
        self.assertEqual([(r["agent"], r["text"]) for r in rows], [("Claude Code", "start the work"), ("Claude Code", "continue"), ("Codex", "go on")])

    def test_a_strange_import_list_is_ignored(self):
        for bad in ("[]", "{", '{"records": [1, {"imported_thread_id": 3}]}', '{"records": null}'):
            self.write([bad], name="external_agent_session_imports.json", root=".codex")
            self.assertEqual(len(self.codex()), 2, bad)

    def test_setup_messages_do_not_hide_the_wait(self):
        def setup(role, text):
            return {"type": "response_item", "timestamp": user("", 5)["timestamp"], "payload": {"type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}
        for note in (setup("developer", "rules"), setup("user", "<environment_context>x</environment_context>")):
            self.assertEqual(self.codex(note)[-1]["still"], 4)


class Report(Base):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("pathlib.Path.home", return_value=self.home), redirect_stdout(out), redirect_stderr(err):
            code = babysat.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_no_chat_text_and_no_paths_in_the_report(self):
        self.write([user("SECRET plan", 0), reply("SECRET answer"), user("continue", 5)], "SECRET.jsonl", ".claude/projects/SECRET")
        for args in ((), ("--json",)):
            code, out, _ = self.run_main(*args)
            self.assertEqual(code, 0)
            self.assertNotIn("SECRET", out)
            self.assertNotIn(str(self.home), out)

    def test_counts_add_up(self):
        self.write([user("a", 0), reply(), user("continue", 5), reply("ok?"), user("yes", 9), reply(), user("yes", 12)])
        s = json.loads(self.run_main("--json")[1])
        self.assertEqual((s["messages"], s["nudges"], s["longest_chain"]), (4, 2, 1))
        self.assertEqual(sum(s["words"].values()), sum(s["causes"].values()))

    def test_split(self):
        self.write([user("a", 0), reply(), user("continue", 5), reply(), user("b", 3000), reply(), user("c", 3001)])
        out = self.run_main("--split", "2026-12-02")[1]
        self.assertRegex(out, r"all nudges +50.0% +0.0%")
        self.assertEqual(json.loads(self.run_main("--split", "2026-12-02", "--json")[1])["from"]["nudges"], 0)

    def test_unknown_format_is_reported(self):
        for i in range(2):
            self.write(['{"kind":"new"}'], "%d.jsonl" % i)
        self.assertIn("format may have changed", self.run_main()[2])

    def test_also(self):
        self.write([user("a", 0), reply(), user("jatka", 5)])
        self.assertEqual(json.loads(self.run_main("--json", "--also", "Jatka")[1])["words"], {"jatka": 1})
        self.assertEqual(json.loads(self.run_main("--json")[1])["nudges"], 0)

    def test_time_standing_still(self):
        self.write([user("a", 0), {**reply(), "timestamp": user("", 10)["timestamp"]}, user("continue", 40)])
        self.assertEqual(json.loads(self.run_main("--json")[1])["median_minutes_still"], 30)
        self.assertIn("30 minutes or more", self.run_main()[1])
        line = {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "continue"}]}}
        rows = self.rows({**line, "timestamp": user("", 0)["timestamp"]}, {**line, "timestamp": user("", 7)["timestamp"]}, root=".codex/sessions")
        self.assertEqual([r["still"] for r in rows if r["agent"] == "Codex"], [None, 7])

    def test_share_text(self):
        self.write([user("SECRET", 0), reply(), user("continue", 5)], "SECRET.jsonl")
        out = self.run_main("--share")[1]
        self.assertIn("1 in 2 of my messages", out)
        self.assertNotIn("SECRET", out)

    def test_extreme_days(self):
        self.write([user("a", 0)])
        self.assertEqual(self.run_main("--days", "1000000")[0], 0)
        with self.assertRaises(SystemExit):
            self.run_main("--days", "0")

    def test_split_warns_about_small_numbers(self):
        self.write([user("a", 0), reply(), user("continue", 5), user("b", 3000)])
        self.assertIn("may be chance", self.run_main("--split", "2026-12-02")[1])

    def test_empty_computer(self):
        code, out, err = self.run_main()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("--demo", err)

    def test_no_nudges(self):
        self.write([user("build it", 0)])
        self.assertIn("never had to", self.run_main()[1])

    def test_demo_is_labelled(self):
        self.write([user("SECRET", 0)])
        out = self.run_main("--demo")[1]
        self.assertIn("example data", out)
        self.assertIn("192 messages", out)
        self.assertIn("example data", self.run_main("--demo", "--split", "2026-12-05")[1])
        self.assertTrue(json.loads(self.run_main("--demo", "--json")[1])["example"])

    def test_files_are_not_changed(self):
        self.write([user("continue", 0)])
        path = self.home / ".claude/projects/p/a.jsonl"
        before = path.read_bytes(), path.stat().st_mtime_ns
        self.run_main()
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)


if __name__ == "__main__":
    unittest.main()
