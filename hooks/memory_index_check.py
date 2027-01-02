#!/usr/bin/env python3
"""SessionStart hook: name the memory notes that no index points to.

What it does: lists notes of the current project that are mentioned neither in MEMORY*.md nor in
a hub-*.md sub-index.
Why: Claude Code loads the index, not the notes. A note written just before a session broke off
stays on disk without its index line, and nothing ever leads to it again.

Input:  hook JSON on stdin (transcript_path or cwd). By hand: --dir FOLDER.
Output: a warning on stdout, which SessionStart adds to the context. Silent when all is well.
Exit:   0 always as a hook. With --dir: 0 clean, 1 orphans found, 2 folder missing.
Never:  changes a file.
"""
import glob
import json
import os
import re
import sys
from urllib.parse import quote, unquote

SHOW = 10


# Match a link target as one unit before looking for loose filenames. Otherwise
# the tail of [Plan](<my plan.md>) would also count as a pointer to plan.md.
POINTER = re.compile(
    r"\[\[([^\[\]\r\n/\\|#]+)\]\]"
    r"|\]\(<([^<>\r\n/\\]+\.md)>\)"
    r"|\]\(([^\s()<>/\\]+\.md)\)"
    r"""|([^\s()\[\]/\\|<>"'`]+\.md)""", re.I)


def pointer_names(text):
    """Note file names that an index text points to: wiki links, Markdown links and bare names."""
    for wiki, angle, link, bare in POINTER.findall(text):
        if wiki:
            name = wiki.strip()
            yield name if name.lower().endswith(".md") else name + ".md"
        else:
            yield unquote(angle or link) if angle or link else bare


def orphans(folder):
    """-> (notes without a pointer, number of notes checked)."""
    names = [os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.md"))]
    is_index = lambda n: n.upper().startswith("MEMORY") or n.lower().startswith("hub-")
    known = set()
    for n in filter(is_index, names):
        with open(os.path.join(folder, n), encoding="utf-8", errors="replace") as f:
            known.update(name.lower() for name in pointer_names(f.read()))
    notes = [n for n in names if not is_index(n) and not n.startswith("_")]
    return sorted(n for n in notes if n.lower() not in known), len(notes)


def report(folder):
    """Print the warning. -> True when something is wrong."""
    lost, total = orphans(folder)
    if lost:
        print("[memory-index] %d of %d memory notes have no line in MEMORY.md or a hub file, "
              "so no session will find them:" % (len(lost), total))
        for n in lost[:SHOW]:
            print("  - " + n)
        if len(lost) > SHOW:
            print("  ... and %d more" % (len(lost) - SHOW))
        print("Fix: add one line per note to %s:  - [Title](%s) - when to open it"
              % (os.path.join(folder, "MEMORY.md"), quote(lost[0])))
    return bool(lost)


def main(argv):
    """Find the memory folder of this project and check it."""
    if "--dir" in argv:
        folder = argv[argv.index("--dir") + 1] if len(argv) > argv.index("--dir") + 1 else ""
        if not os.path.isdir(folder):
            print("folder not found: %s" % folder)
            return 2
        if report(folder):
            return 1
        print("ok: every note has a pointer")
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if data.get("transcript_path"):
            project = os.path.dirname(data["transcript_path"])
        else:   # Claude Code names the folder after the path, other characters become "-"
            project = os.path.join(os.path.expanduser("~"), ".claude", "projects",
                                   re.sub(r"[^A-Za-z0-9]", "-", data.get("cwd") or os.getcwd()))
        report(os.path.join(project, "memory"))
    except Exception:
        pass   # never break a session start
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
