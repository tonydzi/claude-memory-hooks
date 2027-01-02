# claude-memory-hooks

Ten small hooks for Claude Code that make the agent look into its memory before it works, and keep that memory from going bad. Plus two commands for "does this already exist?" and "is it really gone?".

- Each hook is one Python file. Install one, ignore the rest.
- Python 3.9 or newer, standard library only. macOS, Linux, Windows.
- No model calls. Nothing leaves your computer: only `vault_recall` uses the network, and only to a server that you run.
- If a hook breaks, your prompt or edit goes through.

## Try it in a minute

```sh
git clone https://github.com/tonydzi/claude-memory-hooks
cd claude-memory-hooks
python3 hooks/memory_recall.py --prompt "a topic you worked on with Claude last month"
```

It prints up to three of your own memory notes, or nothing when no note fits. Nothing is installed yet. If you like the answer:

```sh
python3 install.py add memory_recall            # shows the change
python3 install.py add memory_recall --apply    # writes ~/.claude/settings.json, keeps a backup
```

Start a new Claude Code session. `/hooks` shows what is active. To take it out: `python3 install.py remove memory_recall --apply`.

On Windows type `python` where you see `python3`. The hooks run from this folder, so do not move it after installing.

## The hooks

**Remember before working**

| Hook | What it does | When |
|---|---|---|
| [memory_recall](docs/memory_recall.md) | names the notes that cover the topic of your prompt | every prompt |
| [vault_recall](docs/vault_recall.md) | asks your own search server about the topic | first prompt, then new tasks |
| [spawned_brief_recall](docs/spawned_brief_recall.md) | searches for a session that was started by another session | first prompt with a brief |
| [session_resume](docs/session_resume.md) | shows where the last session stopped and how to continue it | session start |
| [ask_recall_gate](docs/ask_recall_gate.md) | sends the agent back when it asks you what a note already answers | end of a turn, question tool |

**Keep the memory in order**

| Hook | What it does | Can it block? |
|---|---|---|
| [memory_index_check](docs/memory_index_check.md) | names notes that no index points to | no |
| [memory_write_gate](docs/memory_write_gate.md) | refuses new over-long lines in `MEMORY.md` | yes, the edit |
| [memory_write_guard](docs/memory_write_guard.md) | lets one session at a time edit `MEMORY.md` or `CLAUDE.md` | yes, the edit |
| [memory_provenance_hint](docs/memory_provenance_hint.md) | asks for the source of a new note | no |
| [memory_author_stamp](docs/memory_author_stamp.md) | writes the session id into a new note; the only hook that changes your notes | no |

**Commands, not hooks**

| Command | What it does |
|---|---|
| [prior_art](docs/prior_art.md) | looks for a ready tool before you write one, or an earlier case of a failure |
| [surface_sweep](docs/surface_sweep.md) | says "absent" only when every place on your list was read |

Each page has the problem, real output on invented data, how it works, how to undo it, and its limits.

Good first set: `memory_recall`, `session_resume`, `memory_index_check`. None of them can block anything.

## Where your data goes

- The hooks read your memory notes and the transcripts of your project, and put short pieces of them into the context of your own session.
- `vault_recall` sends the start of your prompt to the address in `VAULT_RECALL_URL`. Any computer other than yours is refused until you allow it.
- Small "already done" marks are kept in the temp folder, and leases in `~/.claude/state/memory-leases`.

## What is not verified yet

- **Live runs.** In a real Claude Code session (2.1.358, macOS) we saw the installer's settings load and `memory_recall` fire. The other nine were run as separate processes with the JSON that the hook documentation describes, not inside a live session.
- **These are rewrites.** We use longer versions of these hooks every day, tied to our own setup. This repository holds the mechanism, rewritten in English, and has not been through months of use itself.
- **Usefulness.** We have not measured how often a hint changes what the agent does, or how often a hint is wrong.
- **Review.** Models from four other vendors read the first version. Three rejected it (OpenAI, Google, Moonshot), one accepted it (Qwen). We fixed the bugs they found; nobody has reviewed the fixed version yet.
- **Speed.** Measured once, on one machine: see [memory_recall](docs/memory_recall.md).

## Tests

```sh
python3 -m unittest discover -s tests
```

79 tests run each hook as a process in a temporary home folder and touch none of your files. We also broke the code on purpose, one place at a time: 33 places before the community changes and 16 after them. The tests noticed each one.

## Contributing

Problems we know about are in the [issues](https://github.com/tonydzi/claude-memory-hooks/issues); those marked `good first issue` name the file and say how to check the result. Two rules: standard library only, and a bug fix comes with a test that fails without it. Please use invented data in tests and reports, because real notes and transcripts are private.

## Related

- [claude-memory-tidy](https://github.com/tonydzi/claude-memory-tidy) keeps `MEMORY.md` short enough to be loaded whole.
- [hot-session-search](https://github.com/tonydzi/hot-session-search) searches the last 14 days of your agent sessions.
- [second-brain-starter-kit](https://github.com/tonydzi/second-brain-starter-kit) is the whole setup these pieces come from.

MIT license.
