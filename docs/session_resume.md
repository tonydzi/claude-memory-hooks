# session_resume: where the last session stopped

Code: [`hooks/session_resume.py`](../hooks/session_resume.py). Event: `SessionStart` (startup and clear).

## The problem

A session crashed or was closed by accident. Its transcript is on disk, but the new session starts as if nothing had happened.

## What it looks like

```text
Previous session (2026-05-03 18:40): Fix the invoice totals
[session-resume] There is an earlier session in this project (2026-05-03 18:40).
  It started with: Fix the invoice totals
  Last request: Now add a test for refunds
  Last answer: Rounding fixed in totals.py.
  To continue that one: claude --resume 1f0c
  Earlier (2026-05-03 14:10): Edit the notes (claude --resume 2bda)
  Earlier (2026-05-02 09:15): Plot sales (claude --resume 3cfa)
```

The first line is shown to you, the rest goes to the agent.

The data is invented, the output is real.

## How it works

It shows the latest finished session in the same project, followed by up to two older sessions in reverse chronological order. Each older session gets one line with the date, the first 70 characters of the initial request and a resume command.

It skips the current session, a file changed in the last two minutes (another session is running there) and a session with a single prompt that looks like a scheduled job. Reminders and command wrappers are not counted as your words.

## Install and undo

```sh
python3 install.py add session_resume             # shows the change, writes nothing
python3 install.py add session_resume --apply     # writes it, keeps a backup of settings.json
python3 install.py remove session_resume --apply  # takes out this hook only
```

## Limits

- It looks at the 60 most recently changed transcripts and shows up to three sessions.
- Job detection is a word list (`scheduled`, `cron`, `nightly`, `watchdog`, `health check`). Set your own with `SESSION_RESUME_IGNORE`.
- Up to 220 characters of each quoted line enter the new context, so a secret typed in the last request would be repeated there.
- It reads the transcript format of Claude Code, which is not a public contract and can change.

[Back to the list](../README.md)
