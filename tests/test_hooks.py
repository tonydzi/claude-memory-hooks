"""End-to-end tests: every hook runs as Claude Code runs it, as a process with JSON on stdin.

All data is invented and lives in a temporary folder. HOME is moved there too, so a test can
neither read nor change your real settings and notes. Run: python3 -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
OLD = time.time() - 5000


def note(name, desc, body="", kind="project", extra=""):
    """Text of a memory note in the format Claude Code writes."""
    return "---\nname: %s\ndescription: %s\nmetadata:\n  type: %s\n%s---\n\n%s\n" % (name, desc, kind, extra, body)


class Base(unittest.TestCase):
    """A temporary home with one project and its memory folder."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = os.path.realpath(t.name)
        self.project = os.path.join(self.home, ".claude", "projects", "-demo")
        self.mem = os.path.join(self.project, "memory")
        os.makedirs(self.mem)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("MEMORY_", "VAULT_", "BRIEF_", "SESSION_RESUME"))}
        self.env.update(HOME=self.home, USERPROFILE=self.home, MEMORY_HOOKS_STATE=os.path.join(self.home, "state"))

    def write(self, name, text, folder=None, mtime=None):
        """Create a file and return its path. newline="" keeps CRLF tests honest."""
        path = os.path.join(folder or self.mem, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def read(self, path):
        """File text with its original line endings."""
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()

    def hook(self, name, event, *args, **env):
        """Run one hook. -> (exit code, parsed stdout or raw text, stderr)."""
        raw = event if isinstance(event, bytes) else json.dumps(event).encode()
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks", name + ".py")] + list(args), input=raw,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.home, env=dict(self.env, **env))
        out = p.stdout.decode("utf-8")
        try:
            out = json.loads(out)
        except ValueError:
            pass
        return p.returncode, out, p.stderr.decode("utf-8")

    def context(self, name, event, **env):
        """additionalContext of a hook, or an empty string when it stayed silent."""
        code, out, err = self.hook(name, event, **env)
        self.assertEqual((code, err), (0, ""))
        return out["hookSpecificOutput"]["additionalContext"] if out else ""


class EveryHook(Base):
    """The promise shared by all hooks: garbage on stdin never stops the agent."""

    def test_garbage_is_harmless(self):
        for fn in sorted(os.listdir(os.path.join(ROOT, "hooks"))):
            if fn.endswith(".py"):
                for junk in (b"", b"{broken", b"[1,2]", b"null", b'{"tool_name":"Write","tool_input":"x"}'):
                    with self.subTest(hook=fn, junk=junk):
                        code, out, err = self.hook(fn[:-3], junk)
                        self.assertEqual((code, out, err), (0, "", ""))


class MemoryRecall(Base):
    """Right note found, everything else silent."""

    def setUp(self):
        super().setUp()
        self.write("backup-rotation.md", note("backup-rotation", "nightly backup keeps seven copies"))
        self.write("printer.md", note("printer", "office printer needs a restart after sleep", "toner is in the closet"))
        self.write("MEMORY.md", "- [Backup](backup-rotation.md) - backup backup")

    def test_finds_by_name(self):
        c = self.context("memory_recall", {"prompt": "change how the backup rotation works"})
        self.assertIn("backup-rotation.md", c)
        self.assertNotIn("printer", c)
        self.assertNotIn("MEMORY.md", c)

    def test_common_text_does_not_hide_a_note_named_after_the_topic(self):
        for i in range(300):
            self.write("entry-%d.md" % i, "The router is online.")
        event = {"prompt": "restart the router tonight"}
        self.assertEqual(self.context("memory_recall", event), "")
        self.write("router.md", "Power cycle instructions.")
        c = self.context("memory_recall", event)
        self.assertIn("router.md", c)
        self.assertNotIn("entry-", c)
        self.assertEqual(self.context("memory_recall", {"prompt": "check the entry tonight"}), "")

    def test_silent_when_unrelated_or_short(self):
        for p in ("what is the capital of Peru?", "ok", "backup"):
            self.assertEqual(self.context("memory_recall", {"prompt": p}), "", p)

    def test_one_stray_body_word_is_not_a_topic(self):
        self.write("garage.md", note("garage", "bikes", "z " * 400 + "ladder"))   # past the summary zone
        self.assertEqual(self.context("memory_recall", {"prompt": "paint the ladder blue"}), "")

    def test_word_start_not_substring(self):
        self.write("report.md", note("report", "x"))
        self.assertEqual(self.context("memory_recall", {"prompt": "open that port tonight"}), "")

    def test_technical_yaml_is_not_evidence(self):
        self.write("zeta.md", "---\nname: zeta\nmetadata:\n  type: feedback\n  node: harbour\n---\n\nx\n")
        self.assertEqual(self.context("memory_recall", {"prompt": "feedback about the harbour"}), "")

    def test_pasted_text_is_not_the_topic(self):
        p = "<pasted_content id=\"1\">backup rotation</pasted_content> translate it to French"
        self.assertEqual(self.context("memory_recall", {"prompt": p}), "")

    def test_long_prompt_is_fast_and_needs_more_than_two_words(self):
        for i in range(1500):
            self.write("n%d.md" % i, note("n%d" % i, "x", "lorem ipsum %d " % i * 400))
        filler = " ".join("filler%dword" % i for i in range(300))
        start = time.time()
        c = self.context("memory_recall", {"prompt": filler + " extraordinarily printer"})
        self.assertLess(time.time() - start, 8)   # the installer gives the hook 10 seconds
        self.assertEqual(c, "")

    def test_two_chance_words_count_in_a_short_prompt_only(self):
        self.write("shelf.md", note("shelf", "x", "extraordinarily heavyweight"))
        pair = "extraordinarily heavyweight"
        self.assertIn("shelf.md", self.context("memory_recall", {"prompt": pair}))
        filler = " ".join("filler%dword" % i for i in range(38))
        self.assertEqual(self.context("memory_recall", {"prompt": filler + " " + pair}), "")

    def test_synonyms_cross_languages(self):
        syn = self.write("syn.json", json.dumps({"резерв": ["backup"]}), folder=self.home)
        e = {"prompt": "проверь резервную копию"}
        self.assertEqual(self.context("memory_recall", e), "")
        self.assertIn("backup-rotation.md", self.context("memory_recall", e, MEMORY_RECALL_SYNONYMS=syn))


class VaultRecall(Base):
    """Uses the demo server from tools/, so the documented contract is what is tested."""

    def setUp(self):
        super().setUp()
        import demo_search_server
        vault = os.path.join(self.home, "vault")
        self.write("router-setup.md", "Guest network is on channel eleven.", folder=vault)
        s = demo_search_server.serve(vault, 0)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url = "http://127.0.0.1:%d/api" % s.server_port

    def ask(self, prompt, sid="s", **env):
        return self.context("vault_recall", {"prompt": prompt, "session_id": sid}, **dict({"VAULT_RECALL_URL": self.url}, **env))

    def test_first_prompt_then_only_tasks(self):
        self.assertIn("router-setup", self.ask("the guest network is slow today"))
        self.assertEqual(self.ask("the guest network is slow again today"), "")
        self.assertIn("router-setup", self.ask("how do we set up the guest network again"))

    def test_chinese_task_after_first_prompt(self):
        self.assertIn("router-setup", self.ask("the guest network is slow today"))
        # The demo server counts shared words, so use its familiar English topic
        # inside a Chinese prompt; this checks the trigger, not Chinese search.
        chat = "今天我只是随便聊聊，觉得之前的 guest network 好像还是那个样子。"
        task = "请帮我查找一下 guest network 的旧配置，看看之前保存的设置是什么。"
        self.assertGreaterEqual(len(chat), 30)
        self.assertGreaterEqual(len(task), 30)
        self.assertEqual(self.ask(chat), "")
        self.assertIn("router-setup", self.ask(task))

    def test_server_down_is_said_to_the_person_only(self):
        code, out, _ = self.hook("vault_recall", {"prompt": "how do we set up the guest network"},
                                 VAULT_RECALL_URL="http://127.0.0.1:9/api")
        self.assertEqual((code, list(out)), (0, ["systemMessage"]))
        self.assertIn("no search was made", out["systemMessage"])

    def test_proxy_never_sees_a_local_search(self):
        self.assertIn("router-setup", self.ask("the guest network is slow today", http_proxy="http://127.0.0.1:9",
                                               no_proxy=""))

    def test_redirect_is_not_followed(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        target = self.url

        class Redirect(BaseHTTPRequestHandler):
            """Sends every request on to the working demo server."""

            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", target + "?q=guest+network")
                self.end_headers()

            def log_message(self, *args):
                pass

        s = HTTPServer(("127.0.0.1", 0), Redirect)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        _, out, _ = self.hook("vault_recall", {"prompt": "how do we set up the guest network"},
                              VAULT_RECALL_URL="http://127.0.0.1:%d/api" % s.server_port)
        self.assertNotIn("hookSpecificOutput", out)
        self.assertIn("302", out["systemMessage"])

    def test_remote_host_needs_consent(self):
        sys.path.insert(0, os.path.join(ROOT, "hooks"))
        import vault_recall
        for url, allow, ok in (("http://example.com/api", "", False), ("https://notes.example/api?k=1", "", False), ("http://example.com/api", "1", True),
                               ("http://127.0.0.1.example.com/api", "", False), ("file:///etc/hosts", "1", False)):
            os.environ.update(VAULT_RECALL_URL=url, VAULT_RECALL_ALLOW_REMOTE=allow)
            try:
                self.assertEqual(vault_recall.endpoint(), url if ok else None, url)
            finally:
                del os.environ["VAULT_RECALL_URL"], os.environ["VAULT_RECALL_ALLOW_REMOTE"]


class SpawnedBrief(Base):
    """A brief is searched once; a failed search is said aloud."""

    BRIEF = ("Background (from the session that started this one):\nThe owner wants fewer alerts.\n\n"
             "Task:\nBuild a thermostat scheduler with quiet hours.")

    def test_finds_prior_work_once(self):
        self.write("thermostat-scheduler.md", note("thermostat-scheduler", "already built, see heat.py"))
        e = {"prompt": self.BRIEF, "session_id": "a"}
        self.assertIn("thermostat-scheduler.md", self.context("spawned_brief_recall", e))
        self.assertEqual(self.context("spawned_brief_recall", e), "")

    def test_human_prompt_is_ignored(self):
        self.write("thermostat-scheduler.md", "thermostat scheduler")
        self.assertEqual(self.context("spawned_brief_recall", {"prompt": "Build a thermostat scheduler"}), "")

    def test_empty_result_is_not_called_proof(self):
        self.assertIn("does NOT prove", self.context("spawned_brief_recall", {"prompt": self.BRIEF}))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs POSIX rights")
    def test_locked_subfolder_is_reported(self):
        self.write("x.md", "thermostat scheduler", folder=os.path.join(self.mem, "locked"))
        os.chmod(os.path.join(self.mem, "locked"), 0)
        self.addCleanup(os.chmod, os.path.join(self.mem, "locked"), 0o700)
        self.assertIn("not readable", self.context("spawned_brief_recall", {"prompt": self.BRIEF}))

    def test_missing_folder_is_reported(self):
        c = self.context("spawned_brief_recall", {"prompt": self.BRIEF}, BRIEF_RECALL_DIRS=os.path.join(self.home, "gone"))
        self.assertIn("incomplete: folder not found", c)


class SessionResume(Base):
    """Shows the latest human sessions of the project."""

    def session(self, sid, turns, age):
        lines = [json.dumps({"type": who, "message": {"content": [{"type": "text", "text": t}]}}) for who, t in turns]
        path = self.write(sid + ".jsonl", "\n".join(lines + ["{half a li"]), folder=self.project, mtime=time.time() - age)
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))

    def start(self, source="startup"):
        return self.context("session_resume", {"source": source, "session_id": "now",
                                               "transcript_path": os.path.join(self.project, "now.jsonl")})

    def test_single_session_keeps_the_same_tail(self):
        when = self.session("prev", [("user", "Fix the invoice totals"), ("assistant", "Rounding fixed"),
                                     ("user", "<system-reminder>x</system-reminder>"), ("user", "Now add a test")], 4000)
        self.assertEqual(self.start(), "\n".join([
            "[session-resume] There is an earlier session in this project (%s)." % when,
            "  It started with: Fix the invoice totals",
            "  Last request: Now add a test",
            "  Last answer: Rounding fixed",
            "  To continue that one: claude --resume prev"]))

    def test_older_sessions_get_one_line_each(self):
        self.session("prev", [("user", "Fix totals"), ("assistant", "Fixed")], 4000)
        newest = self.start().splitlines()
        self.session("job", [("user", "Nightly cleanup")], 5000)
        second = self.session("notes", [("user", "Edit\nthe notes"), ("assistant", "Done"), ("user", "More")], 6000)
        third = self.session("chart", [("user", "x" * 100)], 7000)
        self.session("extra", [("user", "Fourth topic")], 8000)
        self.assertEqual(self.start().splitlines(), newest + [
            "  Earlier (%s): Edit the notes (claude --resume notes)" % second,
            "  Earlier (%s): %s... (claude --resume chart)" % (third, "x" * 70)])

    def test_skips_jobs_and_live_sessions(self):
        self.session("job", [("user", "Nightly cleanup"), ("assistant", "done")], 4000)
        self.session("live", [("user", "hello"), ("assistant", "x"), ("user", "y")], 5)
        self.assertEqual(self.start(), "")

    def test_silent_on_resume(self):
        self.session("prev", [("user", "one"), ("user", "two")], 4000)
        self.assertEqual(self.start("resume"), "")


class WriteGate(Base):
    """Blocks what the edit adds, not what was there."""

    LONG = "- [Plan](plan.md) - " + "x" * 200

    def gate_result(self, tool, **args):
        args["file_path"] = args.get("file_path") or os.path.join(self.mem, "MEMORY.md")
        return self.hook("memory_write_gate", {"tool_name": tool, "tool_input": args})

    def run_gate(self, tool, **args):
        code, _, err = self.gate_result(tool, **args)
        return code, err

    def test_long_line_blocked_short_allowed(self):
        code, err = self.run_gate("Write", content=self.LONG)
        self.assertEqual(code, 2)
        self.assertIn("over 150", err)
        self.assertEqual(self.run_gate("Write", content="- [Plan](plan.md) - when planning")[0], 0)

    def test_old_long_line_does_not_block(self):
        self.write("MEMORY.md", self.LONG + "\n- [A](a.md) - a\n")
        self.assertEqual(self.run_gate("Edit", old_string="- a", new_string="- b")[0], 0)

    def test_growing_a_line_by_a_fragment_is_seen(self):
        self.write("MEMORY.md", "- [A](a.md) - TAIL\n")
        self.assertEqual(self.run_gate("Edit", old_string="TAIL", new_string="y" * 200)[0], 2)
        self.assertEqual(self.run_gate("MultiEdit", edits=[{"old_string": "TAIL", "new_string": "y" * 200}])[0], 2)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs POSIX rights")
    def test_unreadable_index_is_not_an_empty_one(self):
        p = self.write("MEMORY.md", self.LONG + "\n")
        os.chmod(p, 0)
        self.assertEqual(self.run_gate("Write", content=self.LONG)[0], 0)

    def test_other_files_are_free(self):
        self.assertEqual(self.run_gate("Write", content=self.LONG, file_path=os.path.join(self.home, "MEMORY.md"))[0], 0)

    def test_edit_crossing_line_limit_warns_but_does_not_write(self):
        at_limit = "- [Note](note.md) - short\n" * 200
        self.write("MEMORY.md", "- [Note](note.md) - short\n" * 199)
        self.assertEqual(self.gate_result("Write", content=at_limit), (0, "", ""))
        path = self.write("MEMORY.md", at_limit)
        code, out, err = self.gate_result("Edit", old_string="short", new_string="short\nextra")
        self.assertEqual((code, err), (0, ""))
        self.assertIsInstance(out, dict)
        self.assertEqual(list(out), ["systemMessage"])
        self.assertIn("201 lines (limit: 200)", out["systemMessage"])
        self.assertEqual(self.read(path), at_limit)

    def test_multiedit_crossing_utf8_size_limit_warns(self):
        at_limit = ("字" * 100 + "\n") * 83 + "x" * 17  # 24,983 + 17 bytes
        self.write("MEMORY.md", at_limit[:-1])
        self.assertEqual(self.gate_result("Write", content=at_limit), (0, "", ""))
        self.write("MEMORY.md", at_limit)
        code, out, err = self.gate_result(
            "MultiEdit", edits=[{"old_string": "x", "new_string": "字"}])
        self.assertEqual((code, err), (0, ""))
        self.assertIsInstance(out, dict)
        self.assertEqual(list(out), ["systemMessage"])
        self.assertIn("25002 UTF-8 bytes (limit: 25000)", out["systemMessage"])

    def test_shortening_an_over_limit_index_is_silent(self):
        too_large = ("- [Note](note.md) - short\n" * 203) + "字" * 8500
        self.write("MEMORY.md", too_large)
        self.assertEqual(self.gate_result("Write", content=too_large[:-1]), (0, "", ""))
        self.assertEqual(self.gate_result("Write", content=too_large), (0, "", ""))

    def test_long_line_still_blocks_even_when_index_also_overflows(self):
        code, out, err = self.gate_result("Write", content="short\n" * 201 + self.LONG)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("over 150", err)


class WriteGuard(Base):
    """One editor at a time."""

    def edit(self, sid, path=None, **env):
        code, _, err = self.hook("memory_write_guard", {"tool_name": "Edit", "session_id": sid, "tool_input": {
            "file_path": path or os.path.join(self.mem, "MEMORY.md")}}, **env)
        return code, err

    def test_second_session_waits_first_renews(self):
        self.assertEqual(self.edit("one")[0], 0)
        code, err = self.edit("two")
        self.assertEqual(code, 2)
        self.assertIn("READ THE FILE AGAIN", err)
        self.assertEqual(self.edit("one")[0], 0)

    def test_lease_expires(self):
        self.edit("one", MEMORY_LEASE_SEC="0.01")
        time.sleep(0.05)
        self.assertEqual(self.edit("two")[0], 0)

    def test_other_file_and_switch(self):
        self.edit("one")
        self.assertEqual(self.edit("two", os.path.join(self.mem, "plan.md"))[0], 0)
        self.assertEqual(self.edit("two", MEMORY_GUARD_OFF="1")[0], 0)

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_symlink_is_the_same_file(self):
        self.write("MEMORY.md", "x")
        os.symlink(self.mem, os.path.join(self.home, "link"))
        self.edit("one")
        self.assertEqual(self.edit("two", os.path.join(self.home, "link", "MEMORY.md"))[0], 2)

    def test_busy_mutex_fails_open_without_taking_the_lease(self):
        self.edit("one", MEMORY_LEASE_SEC="0.01")
        leases = os.path.join(self.home, ".claude", "state", "memory-leases")
        lease = self.read(os.path.join(leases, os.listdir(leases)[0]))
        self.write(os.listdir(leases)[0] + ".lock", "", folder=leases)
        self.assertEqual(self.edit("two")[0], 0)
        self.assertEqual(self.read(os.path.join(leases, [f for f in os.listdir(leases) if f.endswith(".json")][0])), lease)

    def test_simultaneous_start_has_one_winner(self):
        codes = []
        ts = [threading.Thread(target=lambda i=i: codes.append(self.edit("s%d" % i)[0])) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(codes), [0] + [2] * 7)


class Provenance(Base):
    """Asks once, about new notes only."""

    def ask(self, path, sid="s"):
        return self.context("memory_provenance_hint", {"session_id": sid, "tool_name": "Write", "tool_input": {"file_path": path}})

    def test_rewritten_note_is_not_new(self):
        p = self.write("fact.md", note("fact", "d"))
        for kind, asked in (("update", False), ("create", True)):
            c = self.context("memory_provenance_hint", {"session_id": kind, "tool_name": "Write", "tool_input": {
                "file_path": p}, "tool_response": {"type": kind}})
            self.assertEqual(bool(c), asked, kind)

    def test_asks_once(self):
        p = self.write("fact.md", note("fact", "d"))
        self.assertIn("source and confirmation", self.ask(p))
        self.assertEqual(self.ask(p), "")

    def test_filled_note_is_silent(self):
        p = self.write("fact.md", note("fact", "d", extra="  source: \"Dana, 3 May\"\n  confirmation: user\n"))
        self.assertEqual(self.ask(p), "")

    def test_empty_field_does_not_swallow_the_next(self):
        p = self.write("fact.md", note("fact", "d", extra="  source:\n  confirmation: maybe\n"))
        self.assertIn("source and confirmation", self.ask(p))

    def test_indexes_are_left_alone(self):
        for n in ("MEMORY.md", "hub-x.md", "_draft.md"):
            self.assertEqual(self.ask(self.write(n, "x")), "", n)


class AuthorStamp(Base):
    """Adds the stamp and nothing else."""

    def stamp(self, text, tool="Write", name="n.md", **env):
        p = self.write(name, text)
        self.assertEqual(self.hook("memory_author_stamp", {
            "tool_name": tool, "session_id": "sid-1", "tool_input": {"file_path": p}}, **env)[0], 0)
        return self.read(p)

    def test_stamps_once_and_keeps_the_rest(self):
        src = note("n", "d", "body")
        out = self.stamp(src)
        self.assertEqual(out, src.replace("metadata:\n", 'metadata:\n  authored_by: "claude-code"\n  originSessionId: "sid-1"\n'))
        self.assertEqual(self.stamp(out), out)

    def test_edit_or_rewrite_does_not_make_an_author(self):
        src = note("n", "d")
        self.assertEqual(self.stamp(src, tool="Edit"), src)
        p = self.write("n.md", src)
        self.hook("memory_author_stamp", {"tool_name": "Write", "session_id": "x", "tool_input": {"file_path": p},
                                          "tool_response": {"type": "update"}})
        self.assertEqual(self.read(p), src)

    def test_crlf_and_missing_block(self):
        out = self.stamp("---\r\nname: n\r\n---\r\nbody\r\n")
        self.assertIn('name: n\r\nmetadata:\r\n  authored_by: "claude-code"\r\n', out)
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_left_alone(self):
        for src in ("no header\n", "---\nname: n\nauthor: Dana\n---\n", "---\nmetadata: {type: user}\n---\n"):
            self.assertEqual(self.stamp(src), src)
        self.assertEqual(self.stamp(note("n", "d"), name="MEMORY.md"), note("n", "d"))

    def test_host_only_when_asked(self):
        self.assertNotIn("machine:", self.stamp(note("n", "d")))
        self.assertIn("machine:", self.stamp(note("n", "d"), MEMORY_STAMP_HOST="1"))


class IndexCheck(Base):
    """Finds notes that no index names."""

    def test_orphan_is_named(self):
        self.write("MEMORY.md", "- [Big](big-plan.md) - x\n- [Hub](hub-home.md) - y\n")
        self.write("hub-home.md", "- [Lamp](lamp.md) - z\n")
        for n in ("big-plan.md", "lamp.md", "plan.md", "_scratch.md"):
            self.write(n, "x")
        code, out, _ = self.hook("memory_index_check", {"transcript_path": os.path.join(self.project, "a.jsonl")})
        self.assertEqual(code, 0)
        self.assertIn("1 of 3", out)
        self.assertIn("  - plan.md", out)

    def test_wiki_and_space_pointers(self):
        for pointer, target in (("[[backup-rotation]]", "backup-rotation.md"),
                                ("[Plan](<my plan.md>)", "my plan.md"),
                                ("[Plan](my%20plan.md)", "my plan.md")):
            with self.subTest(pointer=pointer):
                self.write("MEMORY.md", "- [Projects](hub-projects.md)\n")
                self.write("hub-projects.md", "- " + pointer + "\n")
                self.write(target, "x")
                code, _, _ = self.hook("memory_index_check", {}, "--dir", self.mem)
                self.assertEqual(code, 0)
                os.remove(os.path.join(self.mem, target))

    def test_space_pointer_does_not_cover_shorter_note(self):
        self.write("MEMORY.md", "[Plan](<my plan.md>)\n")
        for name in ("my plan.md", "plan.md"):
            self.write(name, "x")
        code, out, _ = self.hook("memory_index_check", {}, "--dir", self.mem)
        self.assertEqual(code, 1)
        self.assertIn("1 of 2", out)
        self.assertIn("  - plan.md", out.splitlines())

    def test_suggested_pointer_for_a_space_name_works(self):
        self.write("MEMORY.md", "")
        self.write("my plan.md", "x")
        code, out, _ = self.hook("memory_index_check", {}, "--dir", self.mem)
        self.assertEqual(code, 1)
        self.assertIn("[Title](my%20plan.md)", out)
        self.write("MEMORY.md", out.splitlines()[-1].split(":  - ", 1)[1])
        self.assertEqual(self.hook("memory_index_check", {}, "--dir", self.mem)[0], 0)

    def test_silent_when_clean_and_exit_codes(self):
        self.write("MEMORY.md", "- [A](a.md) - x\n")
        self.write("a.md", "x")
        self.assertEqual(self.hook("memory_index_check", {"transcript_path": os.path.join(self.project, "a.jsonl")})[1], "")
        self.assertEqual(self.hook("memory_index_check", {}, "--dir", self.mem)[0], 0)
        self.write("b.md", "x")
        self.assertEqual(self.hook("memory_index_check", {}, "--dir", self.mem)[0], 1)
        self.assertEqual(self.hook("memory_index_check", {}, "--dir", self.mem + "x")[0], 2)


class AskRecall(Base):
    """Objects once to a question that memory answers."""

    Q = "Do you prefer the aisle seat or not on long flights?"

    def setUp(self):
        super().setUp()
        self.write("seat-preference.md", note("seat-preference", "aisle seat on long flights, never a window", kind="user"))

    def stop(self, *texts, **more):
        t = self.write("t.jsonl", "\n".join(json.dumps(e) for e in
                       [{"type": "user", "message": {"content": "book it"}}] +
                       [{"type": "assistant", "message": {"content": [{"type": "text", "text": x}]}} for x in texts]),
                       folder=self.project)
        code, out, err = self.hook("ask_recall_gate", dict(
            {"hook_event_name": "Stop", "session_id": "s", "transcript_path": t}, **more))
        self.assertEqual((code, err), (0, ""))
        return out

    def test_blocks_once(self):
        out = self.stop("Found two fares.\n\n" + self.Q)
        self.assertEqual(out["decision"], "block")
        self.assertIn("seat-preference.md", out["reason"])
        self.assertEqual(self.stop(self.Q), "")

    def test_answer_missing_from_a_late_transcript(self):
        out = self.stop("Looking for fares.", last_assistant_message=self.Q)
        self.assertEqual(out["decision"], "block")

    def test_question_tool_is_denied(self):
        out = self.hook("ask_recall_gate", {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                                            "session_id": "s", "tool_input": {"questions": [{"question": self.Q}]}})[1]
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_lets_through(self):
        for text in ("Do you want to pay $40 for the aisle seat on long flights?",
                     "Do you want the aisle seat or the window seat on long flights?",
                     "My memory note may be old. " + self.Q,
                     "Do you have a passport?", "The aisle seat on long flights is booked.", "```\n%s\n```" % self.Q):
            self.assertEqual(self.stop(text), "", text)

    ZH_Q = "你喜欢长途飞行的靠窗座位吗？"

    def chinese_note(self):
        self.write("flight-seat.md", note("flight-seat", "长途飞行时喜欢靠窗座位", kind="user"))

    def test_chinese_question_blocks_once(self):
        self.chinese_note()
        for question in (self.ZH_Q, self.ZH_Q.replace("？", "?")):
            with self.subTest(question=question):
                out = self.stop("还有一个问题。 " + question)
                self.assertIsInstance(out, dict)
                self.assertEqual(out["decision"], "block")
                self.assertIn("flight-seat.md", out["reason"])
                self.assertEqual(self.stop(question), "")

    def test_chinese_manual_and_question_tool(self):
        self.chinese_note()
        code, out, _ = self.hook("ask_recall_gate", {}, "--check", self.ZH_Q)
        self.assertEqual(code, 3)
        self.assertIn("flight-seat.md", out)
        out = self.hook("ask_recall_gate", {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                                            "session_id": "zh", "tool_input": {"questions": [{"question": self.ZH_Q}]}})[1]
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_chinese_exemptions(self):
        self.chinese_note()
        for text in ("这涉及付款。 " + self.ZH_Q,
                     "这涉及支付。 " + self.ZH_Q,
                     "有花费。 " + self.ZH_Q,
                     "需要OTP。 " + self.ZH_Q,
                     "这涉及删除文件。 " + self.ZH_Q,
                     "需要输入密码。 " + self.ZH_Q,
                     "这个操作需要你确认。 " + self.ZH_Q,
                     "需要扫码。 " + self.ZH_Q,
                     "你喜欢长途飞行的靠窗座位，还是收费的商务舱？",
                     "你喜欢长途飞行的靠窗座位，需要OTP吗？",
                     "你喜欢长途飞行的靠窗座位还是不喜欢呢？",
                     "你喜欢长途飞行的靠窗座位，还是不喜欢？",
                     "记忆里好像有记录。 " + self.ZH_Q,
                     "你喜欢长途飞行吗？",
                     "你喜欢什么座位？",
                     "是否允许我安排长途飞行的靠窗座位？",
                     "你喜欢长途飞行的靠窗座位，我可以帮你处理吗？",
                     "代码如下：\n```\n%s\n```" % self.ZH_Q):
            # A distinct session per case: don't let an earlier objection hide a failure.
            with self.subTest(text=text):
                self.assertEqual(self.stop(text, session_id=text), "", text)

    def test_chinese_structured_choices_and_grouped_questions_pass(self):
        self.chinese_note()
        for questions in (
            [{"question": self.ZH_Q, "options": [{"label": "付款购买"}, {"label": "取消"}]}],
            [{"question": self.ZH_Q}, {"question": "允许删除文件吗？"}],
        ):
            with self.subTest(questions=questions):
                out = self.hook("ask_recall_gate", {
                    "hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                    "session_id": "zh", "tool_input": {"questions": questions}})[1]
                self.assertEqual(out, "")

    def test_no_loop(self):
        self.assertEqual(self.stop(self.Q, stop_hook_active=True), "")

    def test_only_notes_about_the_person_answer(self):
        self.write("seat-preference.md", note("seat-preference", "aisle seat on long flights", kind="reference"))
        self.assertEqual(self.stop(self.Q), "")


if __name__ == "__main__":
    unittest.main()
