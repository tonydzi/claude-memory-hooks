# memory_index_check: notes that nothing points to

Code: [`hooks/memory_index_check.py`](../hooks/memory_index_check.py). Event: `SessionStart` (startup and clear).

## The problem

Claude Code loads the index `MEMORY.md`, not the notes. When a session breaks off between writing a note and adding its index line, the note is on disk and no session finds it.

## What it looks like

```console
$ python3 hooks/memory_index_check.py --dir notes/memory
[memory-index] 1 of 3 memory notes have no line in MEMORY.md or a hub file, so no session will find them:
  - thermostat-scheduler.md
Fix: add one line per note to notes/memory/MEMORY.md:  - [Title](thermostat-scheduler.md) - when to open it
```

With `--dir` the exit code is 0 for clean, 1 for orphans, 2 for a missing folder. As a hook it always exits 0 and is silent when all is well.

The data is invented, the output is real.

## How it works

It collects whole file names mentioned in `MEMORY*.md` and in `hub-*.md` (sub-indexes), and lists notes that are not among them. Simple wiki pointers such as `[[backup-rotation]]` name `backup-rotation.md`. For a filename with spaces, use a Markdown destination such as `[Plan](<my plan.md>)` or `[Plan](my%20plan.md)`. Files starting with `_` are drafts and are skipped.

## Install and undo

```sh
python3 install.py add memory_index_check             # shows the change, writes nothing
python3 install.py add memory_index_check --apply     # writes it, keeps a backup of settings.json
python3 install.py remove memory_index_check --apply  # takes out this hook only
```

## Limits

- It only reports. To fold a long index and repair orphans, see [claude-memory-tidy](https://github.com/tonydzi/claude-memory-tidy).
- Subfolders of `memory/` are not checked.

[Back to the list](../README.md)
