#!/usr/bin/env python3
"""UserPromptSubmit hook: ask your own search server about the topic and show the top notes.

What it does: sends the prompt to a local HTTP search endpoint (any engine) and adds the best
hits to the context. It fires on the first real prompt of a session, and later only on prompts
that look like a new task ("how do we...", "set up...", "find...").
Why: memory_recall.py reads the small memory folder. The other thousands of notes need an index.

Endpoint contract: GET <VAULT_RECALL_URL>?q=<text> returns
  {"hits": [{"title": "...", "snippet": "...", "score": 1.2, "date": "...", "type": "..."}]}
Only title is required. tools/demo_search_server.py is a tiny server that follows it.

Input:  hook JSON on stdin (prompt, session_id). By hand: --prompt "text".
Output: hook JSON with additionalContext and a one-line status, or nothing.
Never:  blocks a prompt. When the server is down or slow, the person sees one status line,
        because silence would look the same as "nothing found". The exit code stays 0.

Settings (environment):
  VAULT_RECALL_URL        default http://127.0.0.1:8770/api. Your prompt text is sent there,
                          so a host other than this machine is refused unless
                          VAULT_RECALL_ALLOW_REMOTE=1. Proxy variables are ignored for this machine
  VAULT_RECALL_TIMEOUT    seconds, default 3.5
  VAULT_RECALL_MIN_SCORE  drop weaker hits; unset by default, because score scales differ by engine
  MEMORY_HOOKS_STATE   folder for small "already done" marks. Default: claude-memory-hooks in the temp folder
"""
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request

MAX_HITS = 5
LOCAL = ("127.0.0.1", "localhost", "::1")
FIRST_MIN = 20       # length of the first prompt that is worth a search
TASK_MIN = 30        # later prompts need to be longer and look like a task
TASK = re.compile(
    r"\bhow (?:to|do|can|did|should)\b|\bwhat (?:are|do we|did we)\b|\bfind\b|\bsearch for\b|\blook up\b|"
    r"\bset ?up\b|\bconfigure\b|\bintegrate\b|\bimport\b|\bexport\b|\bbuild\b|\bwrite an?\b|"
    r"найди|найти|расскаж|подскаж|объясни|как (?:сделать|настроить|мы)|настрой|импорт|экспорт|интегр|что у нас|"
    r"如何|怎么(?:做|配置|设置|安装|搭建)|查找|查询|搜索|检索|帮我找|查一下|配置|设置|集成|导入|导出|搭建|编写|创建",
    re.I)


def first_of_session(sid, prompt):
    """True once per session, on the first prompt long enough to mean something."""
    if len(prompt) < FIRST_MIN:
        return False
    sid = re.sub(r"[^\w-]", "", str(sid or "unknown"))[:80]
    folder = os.environ.get("MEMORY_HOOKS_STATE") or os.path.join(tempfile.gettempdir(), "claude-memory-hooks")
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "vault-%s.done" % sid), "x"):   # "x": two fast prompts fire once
            return True
    except OSError:
        return False


def endpoint():
    """The configured URL, or None when it would send prompts off this machine without consent."""
    url = os.environ.get("VAULT_RECALL_URL") or "http://127.0.0.1:8770/api"
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None
    if parts.hostname in LOCAL or os.environ.get("VAULT_RECALL_ALLOW_REMOTE") == "1":
        return url
    return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a local server could pass the prompt on to a computer nobody allowed."""

    def redirect_request(self, *args):
        """None makes urllib report the redirect as an error."""
        return None


def fetch(url, query):
    """Top hits. The query is cut: a pasted log would only blur the search and overflow the URL."""
    url += ("&" if "?" in url else "?") + "q=" + urllib.parse.quote_plus(query[:1000])
    local = urllib.parse.urlsplit(url).hostname in LOCAL
    # A corporate proxy must not receive prompts that were meant for this machine.
    opener = urllib.request.build_opener(NoRedirect, *([urllib.request.ProxyHandler({})] if local else []))
    with opener.open(url, timeout=float(os.environ.get("VAULT_RECALL_TIMEOUT") or 3.5)) as r:
        hits = json.loads(r.read().decode("utf-8")).get("hits") or []
    floor = os.environ.get("VAULT_RECALL_MIN_SCORE")
    if floor:
        hits = [h for h in hits if float(h.get("score") or 0) >= float(floor)]
    return [h for h in hits if h.get("title")][:MAX_HITS]


def main(argv):
    """Decide whether to search, search, print."""
    plain = "--prompt" in argv
    if plain:
        prompt = " ".join(argv[argv.index("--prompt") + 1:])
    else:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        prompt = (data.get("prompt") or "").strip()
        first = first_of_session(data.get("session_id"), prompt)
        if not first and not (len(prompt) >= TASK_MIN and TASK.search(prompt)):
            return
    url = endpoint()
    if not prompt:
        return
    try:
        if not url:
            raise ValueError("VAULT_RECALL_URL is not on this machine, see VAULT_RECALL_ALLOW_REMOTE")
        hits = fetch(url, prompt)
    except Exception as e:
        # Say that no search was made: silence would look like "nothing found".
        status = "vault-recall: no search was made (%s)" % str(e)[:150]
        print(status if plain else json.dumps({"systemMessage": status}))
        return
    if not hits:
        return
    clean = lambda v, n: re.sub(r"\s+", " ", str(v or "")).strip()[:n]
    lines = []
    for h in hits:
        extra = ", ".join(x for x in (clean(h.get("type"), 30), clean(h.get("date"), 30)) if x)
        lines.append("  - %s%s" % (clean(h["title"], 120), " (%s)" % extra if extra else ""))
        if h.get("snippet"):
            lines.append("      " + clean(h["snippet"], 200))
    block = "[vault-recall] Notes that may already answer this. Check them before starting from zero:\n" + "\n".join(lines)
    if plain:
        print(block)
        return
    print(json.dumps({"systemMessage": "vault-recall: %d hit(s), top: %s" % (len(hits), clean(hits[0]["title"], 80)),
                      "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": block}}))


if __name__ == "__main__":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        main(sys.argv[1:])
    except Exception:
        pass   # broken input: the prompt goes on without a hint
    sys.exit(0)
