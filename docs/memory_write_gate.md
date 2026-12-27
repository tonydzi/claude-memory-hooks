# memory_write_gate: no essays in the index

Code: [`hooks/memory_write_gate.py`](../hooks/memory_write_gate.py). Event: `PreToolUse` for `Write`, `Edit`, `MultiEdit`.

## The problem

The index is loaded into every session and is cut off when it grows too big. One long line does no harm. In our setup about six arrived each day.

## What it looks like

```text
memory-write-gate: blocked, 1 new index line(s) over 150 characters.
  188 characters: - [Backup](backup-rotation.md) - we discussed the rotation at length and agreed on seven c...
Move the detail into the note itself. Keep the line as: - [Title](file.md) - when to open it.
Then repeat the edit with the same tool. Do not append through the shell: that skips this check.
```

Claude reads this text, shortens the line and tries again.

The data is invented, the output is real.

A permitted edit can also show a warning, for example:

```text
memory-write-gate: edit allowed, but MEMORY.md would grow to 201 lines (limit: 200). The index may be truncated at session start. Move details into topic notes or remove stale entries.
```

Unlike the per-line block above, this warning has exit code 0.

## How it works

The hook works out how the file would look after the edit and compares it with the file on disk. Only lines that this edit makes too long are blocked, so an index that already has long lines can still be edited.

[Claude Code's memory documentation](https://code.claude.com/docs/en/memory#how-it-works)
describes the startup limit as 200 lines or 25 KB, whichever comes first.
For an edit that would grow the index past a limit (or make that overflow
worse), the hook estimates its line count and UTF-8 size, using 25,000 bytes
as the advisory threshold. An edit that reduces the overflowing measure or
keeps it unchanged does not warn for that measure.

## Install and undo

```sh
python3 install.py add memory_write_gate             # shows the change, writes nothing
python3 install.py add memory_write_gate --apply     # writes it, keeps a backup of settings.json
python3 install.py remove memory_write_gate --apply  # takes out this hook only
```

## Limits

- A shell command (`echo >> MEMORY.md`) does not pass through `Write` or `Edit` and is not seen.
- Only lines that start with `- [` are subject to the per-line block. Change that limit with
  `MEMORY_LINE_MAX`; the whole-index warning counts all lines and is separate.
- If the hook itself fails, the edit is allowed.

[Back to the list](../README.md)
