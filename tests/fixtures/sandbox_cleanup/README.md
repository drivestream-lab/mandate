# Sandbox cleanup fixture

The first step of tests/verify/verify_intake_to_prd.py removes what earlier waves left on the
sandbox repositories, through two pull requests that pass Mandate's v3 check at the closure gate
(signed by mandate-challenger, merged by Mandate's App):

- mandate-sandbox-svc, develop: .github/workflows/walking-skeleton-*.yml and
  walking-skeleton-*.txt of the three skeleton runs.
- mandate-sandbox-meta, develop: mandate-merges.txt, mandate-merges-moved.txt, planning/,
  prd/, wiki/, work/, and the lines of README.md and AGENTS.md that described prd/ and work/.

The step skips every file that is already gone, so running it again changes nothing. The paths it
removes are listed in tests/verify/sandbox_cleanup.py.
