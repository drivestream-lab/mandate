---
skill: run-readiness
lane: pm
---

# Readiness — INIT-FX-030

## impact
fx-web, fx-api.

## grounding
Not done from meta.

## questions
See questions.md.

## eval
Tables per candidate.

## red-team
RIVAL.

## manifest
```json
{
  "id": "INIT-FX-030",
  "round": 1,
  "read": [
    "docs/prd/INIT-FX-030/1.md",
    "docs/prd/INIT-FX-000.md",
    "config/service-catalog.yaml"
  ],
  "candidates": [
    {
      "n": 1,
      "handover": "yes",
      "rows": {
        "R1": {
          "verdict": "PASS",
          "quote": "R1: quoted evidence"
        },
        "R2": {
          "verdict": "PASS",
          "quote": "R2: quoted evidence"
        },
        "R3": {
          "verdict": "PASS",
          "quote": "R3: quoted evidence"
        },
        "R4": {
          "verdict": "PASS",
          "quote": "R4: quoted evidence"
        },
        "R5": {
          "verdict": "PASS",
          "quote": "R5: quoted evidence"
        },
        "R6": {
          "verdict": "PASS",
          "quote": "R6: quoted evidence"
        },
        "R7": {
          "verdict": "PASS",
          "quote": "R7: quoted evidence"
        },
        "R8": {
          "verdict": "PASS",
          "quote": "R8: quoted evidence"
        },
        "R9": {
          "verdict": "PASS",
          "quote": "R9: quoted evidence"
        },
        "R10": {
          "verdict": "PASS",
          "quote": "R10: quoted evidence"
        },
        "R11": {
          "verdict": "PASS",
          "quote": "R11: quoted evidence"
        },
        "R12": {
          "verdict": "PASS",
          "quote": "R12: quoted evidence"
        },
        "R13": {
          "verdict": "PASS",
          "quote": "R13: quoted evidence"
        },
        "R14": {
          "verdict": "PASS",
          "quote": "R14: quoted evidence"
        },
        "R15": {
          "verdict": "PASS",
          "quote": "R15: quoted evidence"
        },
        "R7a": {
          "verdict": "PASS",
          "quote": "R7a: quoted evidence"
        },
        "R7b": {
          "verdict": "PASS",
          "quote": "R7b: quoted evidence"
        },
        "V1": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V1: quoted evidence"
        },
        "V2": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V2: quoted evidence"
        },
        "V3": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V3: quoted evidence"
        },
        "V4": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V4: quoted evidence"
        },
        "V5": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V5: quoted evidence"
        },
        "V6": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V6: quoted evidence"
        },
        "H1": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "H1: counted_by actor matches REQ-01; adjacent effect matches PDC-02"
        }
      },
      "adjacent_checks": [
        {
          "prd": "INIT-FX-000",
          "line": "No history across visits.",
          "declared_effect": "reversed-in-part",
          "holds": true,
          "prose_id": "PDC-02",
          "quote": "PDC-02: reverse in part, one name only"
        }
      ],
      "exposure_checks": [
        {
          "what": "past entries on focus",
          "holds": true,
          "prose_id": "PDC-03",
          "quote": "PDC-03: accept, the browser owns the list"
        }
      ],
      "data_checks": [],
      "input_checks": [
        {
          "input": "the name a user submits",
          "holds": true,
          "prose_id": "PDC-01",
          "quote": "PDC-01 and nfr Security: the name is shown as text"
        }
      ]
    },
    {
      "n": 2,
      "handover": "yes",
      "rows": {
        "R1": {
          "verdict": "PASS",
          "quote": "R1: quoted evidence"
        },
        "R2": {
          "verdict": "PASS",
          "quote": "R2: quoted evidence"
        },
        "R3": {
          "verdict": "PASS",
          "quote": "R3: quoted evidence"
        },
        "R4": {
          "verdict": "PASS",
          "quote": "R4: quoted evidence"
        },
        "R5": {
          "verdict": "PASS",
          "quote": "R5: quoted evidence"
        },
        "R6": {
          "verdict": "PASS",
          "quote": "R6: quoted evidence"
        },
        "R7": {
          "verdict": "PASS",
          "quote": "R7: quoted evidence"
        },
        "R8": {
          "verdict": "PASS",
          "quote": "R8: quoted evidence"
        },
        "R9": {
          "verdict": "PASS",
          "quote": "R9: quoted evidence"
        },
        "R10": {
          "verdict": "PASS",
          "quote": "R10: quoted evidence"
        },
        "R11": {
          "verdict": "PASS",
          "quote": "R11: quoted evidence"
        },
        "R12": {
          "verdict": "PASS",
          "quote": "R12: quoted evidence"
        },
        "R13": {
          "verdict": "PASS",
          "quote": "R13: quoted evidence"
        },
        "R14": {
          "verdict": "PASS",
          "quote": "R14: quoted evidence"
        },
        "R15": {
          "verdict": "PASS",
          "quote": "R15: quoted evidence"
        },
        "R7a": {
          "verdict": "PASS",
          "quote": "R7a: quoted evidence"
        },
        "R7b": {
          "verdict": "PASS",
          "quote": "R7b: quoted evidence"
        },
        "V1": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V1: quoted evidence"
        },
        "V2": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V2: quoted evidence"
        },
        "V3": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V3: quoted evidence"
        },
        "V4": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V4: quoted evidence"
        },
        "V5": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V5: quoted evidence"
        },
        "V6": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "V6: quoted evidence"
        },
        "H1": {
          "verdict": "PASS",
          "severity": "none",
          "quote": "H1: counted_by actor matches REQ-01; adjacent effect matches PDC-02"
        }
      },
      "adjacent_checks": [
        {
          "prd": "INIT-FX-000",
          "line": "No history across visits.",
          "declared_effect": "reversed-in-part",
          "holds": true,
          "prose_id": "PDC-02",
          "quote": "PDC-02: reverse in part, one name only"
        }
      ],
      "exposure_checks": [
        {
          "what": "past entries on focus",
          "holds": true,
          "prose_id": "PDC-03",
          "quote": "PDC-03: accept, the browser owns the list"
        }
      ],
      "data_checks": [],
      "input_checks": [
        {
          "input": "the name a user submits",
          "holds": true,
          "prose_id": "PDC-01",
          "quote": "PDC-01 and nfr Security: the name is shown as text"
        }
      ]
    }
  ],
  "red_team": {
    "verdict": "RIVAL",
    "rival_shape": "site-owned opt-in list",
    "same_job": true,
    "assumption": "visitors notice the list",
    "removes_cost": "shared-device exposure"
  },
  "recommend": {
    "action": "promote",
    "n": 1,
    "reasons": [
      {
        "id": "1",
        "text": "candidate 1: fewer exposures"
      },
      {
        "id": "2",
        "text": "candidate 1: no new store"
      }
    ]
  },
  "handoff": {
    "stage": "run-readiness",
    "outcome": "pass",
    "next": "write-prd"
  },
  "promote_decision": {
    "q": "Q2",
    "chosen_n": 1,
    "why": "candidate 1, because the shared screen must stay clean",
    "answers": []
  }
}
```
