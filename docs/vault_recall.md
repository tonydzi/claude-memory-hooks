# vault_recall: ask your own search engine

Code: [`hooks/vault_recall.py`](../hooks/vault_recall.py). Event: `UserPromptSubmit`.

## The problem

The memory folder is small. The thousands of notes in your vault need a real index, and the agent does not think of asking it.

## What it looks like

Start the small demo server on a folder of notes, then ask:

```console
$ python3 tools/demo_search_server.py vault 8791 &
$ VAULT_RECALL_URL=http://127.0.0.1:8791/api python3 hooks/vault_recall.py --prompt "how do we set up the guest network"
[vault-recall] Notes that may already answer this. Check them before starting from zero:
  - router-setup
      The guest network is on channel eleven.
```

The data is invented, the output is real.

## How it works

The hook searches on the first real prompt of a session, and later only when a prompt looks like a new task ("how do we", "set up", "find"). It sends `GET <VAULT_RECALL_URL>?q=<text>` and expects:

```json
{"hits": [{"title": "router-setup", "snippet": "...", "score": 3, "date": "2026-05-03", "type": "note"}]}
```

Only `title` is required, so any engine fits behind a few lines of code. When the server is down, the person sees one status line and the prompt goes on.

## Install and undo

```sh
python3 install.py add vault_recall             # shows the change, writes nothing
python3 install.py add vault_recall --apply     # writes it, keeps a backup of settings.json
python3 install.py remove vault_recall --apply  # takes out this hook only
```

## Limits

- It brings no search engine. The demo server counts shared words and reads all notes on each request; use it to try the hook, not for a big vault.
- The first 1,000 characters of your prompt go to the server. A server on another computer is refused until you set `VAULT_RECALL_ALLOW_REMOTE=1`, and redirects are never followed.
- The list of "task" phrases covers English, Russian and simplified Chinese (e.g. `查找`, `如何`, `搭建`). The minimum prompt lengths are unchanged; Chinese search quality still depends on the configured search engine.
- The wait is up to 3.5 s when the server hangs (`VAULT_RECALL_TIMEOUT`).

[Back to the list](../README.md)
