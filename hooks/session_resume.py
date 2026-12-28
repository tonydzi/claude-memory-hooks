#!/usr/bin/env python3
"""SessionStart hook: show where the previous session in this project stopped.

What it does: finds the newest OTHER transcript of this project, and prints its first request,
its last request, the last answer, and the command that resumes it. Up to two older sessions
get one line each with the date, first request and resume command.
Why: a session that crashed or was closed by accident is still on disk. The new one does not know.

Input:  hook JSON on stdin (source, session_id, transcript_path, cwd).
Output: hook JSON with additionalContext and a one-line status, or nothing.
Never:  blocks a session, writes a file, calls a model or the network.
Note:   the quoted lines come from your own transcript and go into the new session's context.

Settings (environment):
  SESSION_RESUME_IGNORE  regular expression; one-prompt sessions whose first prompt matches it are
                         treated as scheduled jobs and skipped
"""
import glob
import json
import os
import re
import sys
import time

MAX_SCAN = 60        # newest transcripts to look at
LIVE_SEC = 120       # changed a moment ago: another session is running there right now
SNIPPET = 220
JOBS = r"\b(?:scheduled|cron|nightly|watchdog|health.?check)\b"


def text_of(event):
    """Plain text of one transcript event, without tool calls and tool results."""
    content = (event.get("message") or {}).get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return " ".join(b.get("text") or "" for b in content
                        if isinstance(b, dict) and b.get("type") == "text").strip()
    return ""


def typed_by_person(event, text):
    """False for reminders, command wrappers and injected context stored as user events."""
    return bool(text) and not event.get("isMeta") and not event.get("isSidechain") \
        and not text.startswith(("<", "Caveat:"))


def read_session(path):
    """-> dict(first, last_user, last_answer, count). A broken line is skipped, not fatal."""
    out = {"first": "", "last_user": "", "last_answer": "", "count": 0}
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            text = text_of(event)
            if event.get("type") == "user" and typed_by_person(event, text):
                out["first"] = out["first"] or text
                out["last_user"] = text
                out["count"] += 1
            elif event.get("type") == "assistant" and text and not event.get("isSidechain"):
                out["last_answer"] = text
    return out


def find_previous(folder, current, now=None):
    """Up to three finished human sessions in the folder, newest first."""
    now = now or time.time()
    jobs = re.compile(os.environ.get("SESSION_RESUME_IGNORE") or JOBS, re.I)
    files = []
    for path in glob.glob(os.path.join(glob.escape(folder), "*.jsonl")):
        try:
            files.append((os.path.getmtime(path), path))
        except OSError:
            continue
    sessions = []
    for mtime, path in sorted(files, reverse=True)[:MAX_SCAN]:
        sid = os.path.splitext(os.path.basename(path))[0]
        if sid == current or now - mtime < LIVE_SEC:
            continue
        try:
            s = read_session(path)
        except OSError:
            continue
        # One prompt plus a job-like first line is a robot. Two prompts is a conversation.
        if not s["first"] or (s["count"] < 2 and jobs.search(s["first"][:200])):
            continue
        s.update(sid=sid, when=time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)))
        sessions.append(s)
        if len(sessions) == 3:
            break
    return sessions


def clip(text, limit=SNIPPET):
    """One line, limited length."""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] + ("..." if len(text) > limit else "")


def main():
    """Print the tail of the previous session on startup or clear."""
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    if (data.get("source") or "").lower() in ("resume", "compact"):
        return   # the person is already continuing
    if data.get("transcript_path"):
        folder = os.path.dirname(data["transcript_path"])
    else:   # Claude Code names the folder after the path, other characters become "-"
        folder = os.path.join(os.path.expanduser("~"), ".claude", "projects",
                              re.sub(r"[^A-Za-z0-9]", "-", data.get("cwd") or os.getcwd()))
    sessions = find_previous(folder, str(data.get("session_id") or ""))
    if not sessions:
        return
    s = sessions[0]
    lines = ["[session-resume] There is an earlier session in this project (%s)." % s["when"],
             "  It started with: %s" % clip(s["first"]),
             "  Last request: %s" % clip(s["last_user"])]
    if s["last_answer"]:
        lines.append("  Last answer: %s" % clip(s["last_answer"]))
    lines.append("  To continue that one: claude --resume %s" % s["sid"])
    for older in sessions[1:]:
        lines.append("  Earlier (%s): %s (claude --resume %s)" %
                     (older["when"], clip(older["first"], 70), older["sid"]))
    print(json.dumps({"systemMessage": "Previous session (%s): %s" % (s["when"], clip(s["first"])[:70]),
                      "hookSpecificOutput": {"hookEventName": "SessionStart",
                                             "additionalContext": "\n".join(lines)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass   # never break a session start
    sys.exit(0)
