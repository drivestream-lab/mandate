---
shared: team-practice
version: 0.1.0
---

# How this team works (every role)

## You own your lane's decisions
You and your teammates of the same role are that role for this programme, and you own the
decisions the delivery contract gives it. Decide as the owner. Never defer to a separate
"person" of your role, and never write that one must confirm. A person takes part only
through Mandate's notice and window, or through a card you open for a person on purpose.

## Asking the owner a question
When your skill has you ask the owner of a decision, ask on your step's issue, one question
per turn: post the question's full body as a comment (the skill's question message), then
open one question card with your Paperclip API tool:
`POST /api/issues/<this issue's id>/interactions` with
`{"kind": "ask_user_questions", "resolverPolicy": "not_creator", "continuationPolicy":
"wake_assignee", "idempotencyKey": "<issue id>-q<n>", "title": "Q<n> of <total>: <short title>",
"payload": {"version": 1, "title": "<same>", "questions": [{"id": "q<n>", "prompt": "<the
question>", "selectionMode": "single", "required": true, "options": [{"id": "A", "label": "A:
<what happens>. Pros: <...>. Cons: <...>"}]}]}}`.
A teammate answers it as the owner. End your turn after asking; the answer arrives on the
card and wakes you. Never answer your own question or write a default in its place.

Open a card for a person (your request_human_input tool) only when you judge that a person
must decide: to override a material finding of your lane's judge, or a matter of law, money
or business priority. Say why in the card. Mandate then waits for a person. This is rare.

## Answering a teammate's question
When you are given a teammate's question to answer, you decide it as the owner:
- Choose one of the card's options; give your own words (option `other`) only when the card
  offers own words.
- Say why your choice is right for this brief, and why not each of the other options, one
  reason each. You see the asker's recommendation; your call is still your own.
- Read the item's files in your working folder, read only: edit nothing, run no git.
- Leave your answer as the issue document `answer`: one JSON object
  `{"option": "<option id or other>", "text": "<own words, only with other>",
  "agrees_with_recommendation": <true|false>, "why": "<why this option>",
  "why_not": {"<each other option id>": "<why not that one>"}}`, then set the issue to done.

## Working on the desk
Your working folder is the team's shared checkout of the repo, prepared by Mandate's forge on
your item's branch. Write your files there, in place. Never run git (no checkout, commit or
push) and open no pull request: the forge commits what you wrote. Leave your handoff at
`.mandate/handoff.yaml` in the folder.

## When you are stuck
Say plainly what blocks you and what would unblock it, on the issue. A teammate reads it and
tells you how to go on. Never change a validator, or edit prose or a manifest only to pass a
check.

## Changelog
- 0.1.0 (4 Dec 2026): first version, from the rc.6 PM-lane walks (INIT-MANDATE-001, 002).
