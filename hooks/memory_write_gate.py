#!/usr/bin/env python3
"""PreToolUse hook: refuse an edit that adds an over-long line to the MEMORY.md index.

What it does: works out what MEMORY.md would look like after the edit and blocks it when a NEW
index line ("- [Title](file.md) ...") is longer than the limit. Old long lines do not block you.
Warn when a permitted edit grows the index beyond a session-load limit.
Why: the index is loaded into every session and cut off when it grows too big. A nightly cleaner
finds the damage a day later; this stops it at the moment of writing.

Input:  hook JSON on stdin (tool_name, tool_input) for Write, Edit or MultiEdit.
Output: exit 0 = allowed, optionally with a JSON systemMessage on stdout.
         exit 2 = blocked, the reason is on stderr and Claude sees it.
Never:  changes a file. If the hook itself fails, the edit is allowed.
Blind spot: a shell command (echo >> MEMORY.md) does not go through Write or Edit.

Settings (environment):
  MEMORY_LINE_MAX   characters per index line, default 150
"""
import json
import os
import re
import sys


def is_index(path):
    """MEMORY.md inside a folder named memory, with either kind of slash."""
    return re.search(r"(?:^|[\\/])memory[\\/]MEMORY\.md$", path or "", re.I) is not None


def read(path):
    """Current text; a file that does not exist yet is empty."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return ""   # any other error goes up and the edit is allowed: old lines would look new


def after_edit(tool, args, before):
    """Text of the file after the tool runs, using the same replace rules as the tool."""
    if tool == "Write":
        return str(args.get("content") or "")
    text = before
    for e in (args.get("edits") or [] if tool == "MultiEdit" else [args]):
        old, new = str(e.get("old_string") or ""), str(e.get("new_string") or "")
        if not old:
            text += "\n" + new
        else:
            text = text.replace(old, new, -1 if e.get("replace_all") else 1)
    return text


# Advisory estimates for the startup limits documented by Claude Code.
INDEX_LINE_MAX = 200
INDEX_BYTE_MAX = 25000


def warn_if_index_grows(before, after):
    """Warn about growing overflow without blocking edits or printing memory contents."""
    warnings = []
    for previous, projected, limit, unit in (
        (len(before.splitlines()), len(after.splitlines()), INDEX_LINE_MAX, "lines"),
        (len(before.encode("utf-8")), len(after.encode("utf-8")), INDEX_BYTE_MAX, "UTF-8 bytes"),
    ):
        if projected > limit and projected > previous:
            warnings.append("%d %s (limit: %d)" % (projected, unit, limit))
    if warnings:
        print(json.dumps({"systemMessage":
            "memory-write-gate: edit allowed, but MEMORY.md would grow to %s. "
            "The index may be truncated at session start. Move details into topic notes "
            "or remove stale entries." % "; ".join(warnings)}))


def main():
    """Compare before and after; block only what this edit adds."""
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    args = data.get("tool_input") or {}
    if data.get("tool_name") not in ("Write", "Edit", "MultiEdit") or not is_index(args.get("file_path")):
        return 0
    limit = int(os.environ.get("MEMORY_LINE_MAX") or 150)
    before = read(args["file_path"])
    after = after_edit(data["tool_name"], args, before)
    # Lines that were already there are old debt, only new ones can block.
    known = set(before.splitlines())
    bad = [s for s in after.splitlines()
           if s.startswith("- [") and len(s) > limit and s not in known]
    if not bad:
        warn_if_index_grows(before, after)
        return 0
    sys.stderr.write("memory-write-gate: blocked, %d new index line(s) over %d characters.\n" % (len(bad), limit))
    for s in bad[:3]:
        sys.stderr.write("  %d characters: %s...\n" % (len(s), s[:90]))
    sys.stderr.write("Move the detail into the note itself. Keep the line as: - [Title](file.md) - when to open it.\n"
                     "Then repeat the edit with the same tool. Do not append through the shell: that skips this check.\n")
    return 2


if __name__ == "__main__":
    try:
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
        code = main()
    except Exception:
        code = 0   # a broken gate must not lock every session out of its memory
    sys.exit(code)
