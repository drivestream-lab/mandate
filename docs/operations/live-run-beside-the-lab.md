# Running a second Mandate beside the lab

A live run (for example the W2-22 PM-lane walk) may run its own Mandate containers on the lab
network, next to `lab-mandate`. Two rules keep it from breaking the lab deploy.

1. Never mount the lab deploy's password volume (`lab-mandate-secrets`). The runner's deployer
   removes and recreates that volume on every develop deploy. If another container holds it, the
   removal fails, `lab-mandate` is left stopped, and develop turns red. This happened on 3 Dec 2026
   at develop 84fce91 (issue #69).
2. Give the second Mandate its own password volume, filled from the same source files under
   `~/.mandate/lab/secrets/` by a one-off root container: the owner password at mode 600, the app
   password at 644. A plain bind mount is refused by the entrypoint, because the service user
   could read the owner password.

Use a separate database and Temporal namespace for the second Mandate (W2-22 uses `mandate_wave`
and `mandate-wave` on the lab's own Postgres and Temporal), so purging it never touches the lab.
