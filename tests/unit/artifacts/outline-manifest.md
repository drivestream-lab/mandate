---
contract-version: 3
skill: write-outline
skill-version: 3.0.0-rc.6
role: product-manager
lane: pm
---

# INIT-FX-010 — Remember the last name

## job
Re-check a past name without retyping it. Shapes: fill on load, browser suggestions (chosen by the PM, Q1), no build.

## problem
Returning visitors retype the name.

## actors
Returning visitor; second person on a shared device sees past entries on focus (accepted, Q2).

## users
Same as actors.

## outcome
A returning visitor re-checks without typing.

## why-now
No trigger. Harm low.

## non-goals
Cross-device recall.

## out-of-scope
Same as non-goals.

## adjacent
INIT-FX-000 "No suggestions." is read as site-made suggestions only (Q2).

## kill-assumption
Fails if fewer than 5% of submits are picked in 30 days (Q3).

## success-measure
Submits picked from a suggestion / all submits; 15% in 30 days (Q3); lands in fx-api totals.

## challenge
| Check | Verdict | Q | Evidence |
|---|---|---|---|
| C1 | settled | — | Job is re-check without typing |
| C2 | settled | — | No trigger |
| C3 | asked | Q1 | Three shapes |
| C4 | asked | Q2 | Shared device |
| C5 | asked | Q2 | read-as INIT-FX-000 |
| C6 | asked | Q3 | Kill threshold |
| C7 | asked | Q3 | Success threshold |

## questions
Q1 shape → B browser suggestions. Q2 shared device + read-as → A accept both. Q3 thresholds → "use your number".

## manifest
```json
{
  "id": "INIT-FX-010",
  "status": "complete",
  "read": [
    "brief",
    "docs/prd/INIT-FX-000.md",
    "config/service-catalog.yaml"
  ],
  "shapes": [
    {
      "name": "fill-on-load",
      "verdict": "not-chosen",
      "jobs": [
        "re-check without retyping"
      ]
    },
    {
      "name": "browser-suggestions",
      "verdict": "chosen",
      "q": "Q1",
      "jobs": [
        "re-check without retyping"
      ]
    },
    {
      "name": "no-build",
      "verdict": "not-chosen",
      "jobs": []
    }
  ],
  "adjacent": [
    {
      "prd": "INIT-FX-000",
      "line": "Storing queries across visits.",
      "effect": "stands"
    },
    {
      "prd": "INIT-FX-000",
      "line": "No suggestions.",
      "effect": "read-as",
      "q": "Q2"
    }
  ],
  "exposures": [
    {
      "what": "past entries visible on focus",
      "who": "second person, shared device",
      "q": "Q2"
    }
  ],
  "thresholds": [
    {
      "for": "success",
      "value": "15% / 30 days",
      "q": "Q3"
    },
    {
      "for": "kill",
      "value": "<5% / 30 days",
      "q": "Q3"
    }
  ],
  "parked": [],
  "challenge": {
    "C1": {
      "verdict": "settled"
    },
    "C2": {
      "verdict": "settled"
    },
    "C3": {
      "verdict": "asked",
      "q": "Q1"
    },
    "C4": {
      "verdict": "asked",
      "q": "Q2"
    },
    "C5": {
      "verdict": "asked",
      "q": "Q2"
    },
    "C6": {
      "verdict": "asked",
      "q": "Q3"
    },
    "C7": {
      "verdict": "asked",
      "q": "Q3"
    }
  },
  "questions": [
    {
      "id": "Q1",
      "checks": [
        "C3"
      ],
      "question": "Which shape?",
      "recommendation": "B \u2014 fits the job with the least exposure",
      "answer": "B \u2014 browser suggestions",
      "scenario": "A returning visitor opens the page again.",
      "options": [
        {
          "id": "A",
          "text": "first option",
          "pros": "simple",
          "cons": "limited"
        },
        {
          "id": "B",
          "text": "second option",
          "pros": "flexible",
          "cons": "more work"
        }
      ]
    },
    {
      "id": "Q2",
      "checks": [
        "C4",
        "C5"
      ],
      "question": "Accept shared-device exposure and the read-as?",
      "recommendation": "A \u2014 fits the job with the least exposure",
      "answer": "A \u2014 accept both",
      "scenario": "A returning visitor opens the page again.",
      "options": [
        {
          "id": "A",
          "text": "first option",
          "pros": "simple",
          "cons": "limited"
        },
        {
          "id": "B",
          "text": "second option",
          "pros": "flexible",
          "cons": "more work"
        },
        {
          "id": "C",
          "text": "accept the exposure, keep the line as written",
          "pros": "partial",
          "cons": "narrower"
        }
      ]
    },
    {
      "id": "Q3",
      "checks": [
        "C6",
        "C7"
      ],
      "question": "Thresholds?",
      "recommendation": "A \u2014 fits the job with the least exposure",
      "answer": "use your number",
      "scenario": "A returning visitor opens the page again.",
      "options": [
        {
          "id": "A",
          "text": "first option",
          "pros": "simple",
          "cons": "limited"
        },
        {
          "id": "B",
          "text": "second option",
          "pros": "flexible",
          "cons": "more work"
        }
      ]
    }
  ],
  "data_flows": [],
  "handoff": {
    "stage": "write-outline",
    "outcome": "pass",
    "next": "outline"
  },
  "jobs": [
    {
      "name": "re-check without retyping",
      "actor": "returning user"
    }
  ]
}
```
