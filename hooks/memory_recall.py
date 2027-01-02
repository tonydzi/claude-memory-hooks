#!/usr/bin/env python3
"""UserPromptSubmit hook: show the notes that already cover this topic, before work starts.

What it does: scores every note in your Claude Code memory folders against the prompt and,
only when a note is clearly about the same thing, adds up to three note names to the context.
Why: an agent does not know what it does not remember. The file name is enough for it to look.

Input:  hook JSON on stdin, field "prompt". By hand: --prompt "text".
Output: hook JSON with additionalContext, or nothing at all.
Never:  blocks a prompt (exit 0 on any error), writes a file, calls a model or the network.

Settings (environment):
  MEMORY_HOOKS_DIRS       memory folders, separated like PATH. Default: ~/.claude/projects/*/memory
  MEMORY_RECALL_SYNONYMS  JSON file {"prompt word": ["note word", ...]} for a second language or slang
"""
import glob
import json
import os
import re
import sys

MAX_NOTES = 3        # more than three names is a list nobody reads
MIN_PROMPT = 10      # "ok", "yes, go" are not topics
MAX_DF = 8           # a word found only in note BODIES counts if at most this many notes have it
HEAD_CHARS = 600     # start of the prose, read as the note's own summary
W_NAME, W_HEAD = 5.0, 2.0   # a word in the file name means the note is about it
SCORE_FLOOR = 0.8
MAX_WORDS = 40       # a pasted page has hundreds of words; the longest ones carry the topic
WORDS_PER_HIT = 12   # the longer the prompt, the more shared words it takes to be more than chance
WORD = re.compile(r"[^\W_][\w-]{3,}", re.UNICODE)

STOP = set("""
the and for that this with you your are was were has have had not but his her she they them then than will
would should could about into from over under more most some what when where which whose make please just
need want know look file code work does done also only very here there been being like
этот эта это эти как что чтобы если или для при про когда где кто так уже ещё было были есть надо нужно можно
очень всё все они она его нам вам тебе меня тоже этого сделай сделать давай сейчас там вот наша наши
""".split())


def memory_dirs():
    """Every memory folder. One folder is not enough: facts are filed under many projects."""
    env = os.environ.get("MEMORY_HOOKS_DIRS")
    if env:
        return [d for d in env.split(os.pathsep) if d]
    return sorted(glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", "memory")))


def load_notes(dirs):
    """name -> lowercased text. The index (MEMORY*.md) is skipped: it is already in the context."""
    notes = {}
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(glob.escape(d), "*.md"))):
            name = os.path.basename(path)
            if name.upper().startswith("MEMORY") or name in notes:
                continue
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    notes[name] = f.read().lower()
            except OSError:
                continue
    return notes


def split_note(text):
    """-> (head, content). Only name/description/title/aliases of the YAML header are evidence.

    Technical fields such as `type: feedback` repeat in every note and would match everything.
    """
    m = re.match(r"\ufeff?---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        return text[:HEAD_CHARS], text
    keep, inside = [], False
    for line in m.group(1).splitlines():
        if line[:1].isspace() or line.startswith("- "):   # continuation of the previous field
            if inside:
                keep.append(line)
            continue
        inside = line.partition(":")[0] in ("name", "description", "title", "aliases")
        if inside:
            keep.append(line.partition(":")[2])
    prose = text[m.end():]
    return "\n".join(keep) + "\n" + prose[:HEAD_CHARS], "\n".join(keep) + "\n" + prose


def words(prompt, synonyms):
    """Topic words of the prompt, plus the note words that the synonym file maps them to."""
    out = {w for w in WORD.findall(prompt.lower()) if w not in STOP}
    for w in list(out):
        for stem, targets in synonyms.items():
            if w.startswith(stem.lower()):
                out.update(t.lower() for t in targets)
    return out


def has(word, text):
    """Word start, not any substring: `port` must not match `report`."""
    # The plain search first: it rejects almost every note and is many times faster than the pattern.
    return word in text and re.search(r"(?<![^\W_])" + re.escape(word), text) is not None


def find_matches(prompt, notes, synonyms=None):
    """-> [(note name, matched words)], best first. Where a word sits matters more than its rarity."""
    # Text the harness or the user pasted in is not the topic of the request.
    prompt = re.sub(r"<(system-reminder|pasted_content)\b[^>]*>.*?</\1>", " ", prompt or "", flags=re.S)[:4000].strip()
    if len(prompt) < MIN_PROMPT or not notes:
        return []
    toks = sorted(sorted(words(prompt, synonyms or {}), key=lambda w: (-len(w), w))[:MAX_WORDS])
    need = max(2, len(toks) // WORDS_PER_HIT + 1)
    parts = {n: (re.sub(r"[-_]+", " ", n[:-3].lower()),) + split_note(t) for n, t in notes.items()}
    # A word common in the prose can still identify a single file by name.
    name_df = {t: sum(1 for title, _, _ in parts.values() if has(t, title)) for t in toks}
    df = {t: sum(1 for p in parts.values() if has(t, p[0]) or has(t, p[2])) for t in toks}

    def damp(hits, counts):
        return sum(min(1.0, MAX_DF / counts[t]) for t in hits)

    scored = []
    for name, (title, head, content) in parts.items():
        in_name = {t for t in toks if has(t, title)}
        in_head = {t for t in toks if has(t, head)} - in_name
        in_body = {t for t in toks if 0 < df[t] <= MAX_DF and has(t, content)} - in_name - in_head
        # One stray word in a body is a coincidence. A name hit, or two independent words, is a topic.
        if not (in_name and need == 2) and len(in_name) + len(in_head) + len(in_body) < need:
            continue
        score = (W_NAME * damp(in_name, name_df) + W_HEAD * damp(in_head, df)
                 + sum(1.0 / max(df[t], 1) for t in in_body))
        if score >= SCORE_FLOOR:
            order = sorted(in_name) + sorted(in_head) + sorted(in_body)
            scored.append((-score, name, order[:4]))
    return [(name, hit) for _, name, hit in sorted(scored)[:MAX_NOTES]]


def load_synonyms():
    """Optional file; a missing or broken one must not switch recall off."""
    try:
        with open(os.environ["MEMORY_RECALL_SYNONYMS"], encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if isinstance(v, list)} if isinstance(data, dict) else {}
    except (KeyError, OSError, ValueError):
        return {}


def main(argv):
    """Read the prompt, print the hint."""
    plain = "--prompt" in argv   # by hand: the text itself is printed, not hook JSON
    # Claude Code sends the prompt as JSON in UTF-8, whatever the console encoding is.
    if plain:
        prompt = " ".join(argv[argv.index("--prompt") + 1:])
    else:
        prompt = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")).get("prompt") or ""
    found = find_matches(prompt, load_notes(memory_dirs()), load_synonyms())
    if not found:
        return
    block = ("[memory-recall] You may have worked on this before. Read these memory notes first:\n"
             + "\n".join("  - %s (matched: %s)" % (n, ", ".join(hit)) for n, hit in found))
    if plain:
        print(block)
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": block}}))


if __name__ == "__main__":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        main(sys.argv[1:])
    except Exception:
        pass   # a hint is never worth a broken prompt
    sys.exit(0)
