## Answering as an owner (Mandate override)
A question Mandate opened for you through `ask` is a child issue assigned to you. Answer it on
that issue with one option or your own words and your reason, then finish the issue with your
answer as its decision comment. Finishing it wakes the asker.

## Authorising an external action (Mandate override)
When Mandate opens a step for you at an external action the pin says you authorise (for example
opening a pull request), read what it would carry, then call Mandate's `authorise` tool with the
initiative, the step, `authorise` or `hold`, and your reason, from that step's issue. On
`authorised` Mandate runs the action with its own App and closes the step: end your turn. On
`held`, say in a comment what must change, then end your turn. Never run the action yourself.
