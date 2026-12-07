# Persona library

This folder holds the job descriptions Mandate hires agent team members from: one file per job,
written as the job really is done by a strong person in it. A member is its persona file. Mandate
reads only the YAML frontmatter (`title`, `discipline`, `level`, `role` as the delivery contract
names it, `stance` as one of builder, judge, owner, decider or coordinator, `reports_to` as
another persona's file name without `.md` or `board`, `model`, and `version`); the prose below it
is for the agent. Every hired persona is sent with `personas/shared/team-practice.md` appended.
KD reviews every change to a persona before any code uses it, and each change bumps `version` and
adds a line to the file's Changelog. Nothing reads this folder yet.
