# ask_recall_gate: do not ask what you already know

Code: [`hooks/ask_recall_gate.py`](../hooks/ask_recall_gate.py). Events: `Stop`, and `PreToolUse` for `AskUserQuestion`.

## The problem

You told the agent in May that you take the aisle seat. In June it asks again. Recall at the start of a prompt does not help, because the question is born at the end of the answer.

## What it looks like

```console
$ python3 hooks/ask_recall_gate.py --check "Do you prefer the aisle seat on long flights?"
[ask-recall] Your memory already covers this question.
  question: Do you prefer the aisle seat on long flights?
  note: notes/memory/seat-preference.md
  it says: aisle seat on long flights, never a window
Open the note and act on it. If it may be out of date, ask again and say so, naming the note.
$ python3 hooks/ask_recall_gate.py --check "Do you want to pay 40 dollars for a seat on the flight?"
pass
```

The data is invented, the output is real.

## How it works

It takes the questions addressed to you and compares their topic words with the file name and description of memory notes of type `user` or `feedback`: only those are about you or your standing orders. Two words and 40% of the question must match.

These questions always pass: money, deletion, secrets, codes from a phone, a choice between options, and a paragraph that already mentions the memory. The hook objects to a question once per session, so a deliberate second try gets through and there is no loop.

## Install and undo

```sh
python3 install.py add ask_recall_gate             # shows the change, writes nothing
python3 install.py add ask_recall_gate --apply     # writes it, keeps a backup of settings.json
python3 install.py remove ask_recall_gate --apply  # takes out this hook only
```

## Limits

- It compares words. "Window or aisle?" asked in other words than the note is missed.
- It can object wrongly when a note shares two words with a different question. The cost is one extra turn. We replayed 11,863 turns of our own sessions: 107 held a question the hook looks at, it objected to 3, and by our reading 2 of those 3 objections were wrong. One was a question quoted inside an answer.
- English and Russian questions are recognised. Simplified Chinese support is conservative: single-clause personal-preference questions ending in `吗` or `呢`, such as `你喜欢长途飞行的靠窗座位吗？` can match two whole topic fragments in a note (e.g. `长途飞行时喜欢靠窗座位`). This is not a Chinese word segmenter or a semantic matcher; different wording, paragraphs containing Latin letters or digits, or unfamiliar question shapes pass.
- Chinese question-tool groups and structured options pass without an objection. The hook cannot reliably infer what a choice means from its labels.
- Our internal version has two more filters, for needless permission questions and for chores handed to the person. They depend on house rules and are not here.

[Back to the list](../README.md)
