---
contract-version: 3
skill: write-prd
skill-version: 3.0.0-rc.6
role: product-manager
lane: pm
---

# INIT-FX-030

## summary
Returning visitors re-check a past name without retyping (PDC-01). Reverses
INIT-FX-000's no-history line in part (PDC-02). Open risk: ASM-01.

## intent
Today visitors retype; after this they pick a past entry.

## job
Re-check a past name without retyping. Shapes: fill on load, browser suggestions (chosen, PDC-01), no build.

## why-now
No trigger. Harm low.

## success-measure
Submits picked from a suggestion / all submits; 15% in 30 days; counted in CTR-01.

## actors
Returning visitor; second person on a shared device (PDC-03).

## capabilities
| ID | Capability | Journeys |
|---|---|---|
| CAP-01 | Pick a past entry | JRN-01 |

## requirements
| ID | CAP | Condition | Result | Evidence |
|---|---|---|---|---|
| REQ-01 | CAP-01 | Visitor focuses the field | Past entries are offered | live JRN-01 |
| REQ-02 | CAP-01 | Submit fails | Failure notice shown | live JRN-01 |
| REQ-03 | CAP-01 | Reply pending | Waiting state, failure after 10 s | live JRN-01 |

## journeys
| ID | Steps | CAPs |
|---|---|---|
| JRN-01 | Open, focus, pick, submit | CAP-01 |

## negative-paths
| REQ | Condition | Behaviour | Why |
|---|---|---|---|
| REQ-02 | API fails | Failure notice | No false confirm |
| REQ-03 | Waiting | Bounded at 10 s | Waiting is not failure |

## contracts
| ID | Provider | Consumer | Operation |
|---|---|---|---|
| CTR-01 | fx-api | fx-web | Count picked vs typed |

## nfr
| Area | Requirement |
|---|---|
| Security | Visitor text is shown as text, never markup |

## constraints
One name per submit.

## non-goals
History lists.

## assumptions
| ID | Assumption | Evidence | Confirm-by | Status |
|---|---|---|---|---|
| ASM-01 | Browsers offer past entries | none | spike before the prd gate | open |

## decisions
| ID | Decision | Chosen | Why | Source |
|---|---|---|---|---|
| PDC-01 | Shape | browser suggestions | nothing shows on load | outline: which shape |
| PDC-02 | INIT-FX-000 history line | reverse in part | one name only | outline: adjacent line |
| PDC-03 | Shared device | accept | the browser owns the list | outline: shared device |
| PDC-04 | Waiting bound | 10 s | spec would guess | readiness: waiting bound |
| PDC-05 | Promote candidate 1 | candidate 1 is the live PRD | the PM's answer to the promote question | promote: Q2 |

## seams
Web owns the field; API owns the count.

## open-questions
| ID | Question | Owner | Blocking | Required by | Default |
|---|---|---|---|---|---|
| OPQ-01 | Retention of totals | PM | no | spec | 90 days |

## manifest
```json
{
  "id": "INIT-FX-030",
  "candidate": null,
  "supersedes": null,
  "read": [
    "docs/outline/INIT-FX-030.md",
    "docs/prd/INIT-FX-000.md",
    "config/service-catalog.yaml"
  ],
  "outline_questions": [
    "Q1",
    "Q2",
    "Q3"
  ],
  "ids": {
    "caps": [
      {
        "id": "CAP-01",
        "journeys": [
          "JRN-01"
        ]
      }
    ],
    "reqs": [
      {
        "id": "REQ-01",
        "cap": "CAP-01",
        "evidence": "live",
        "journeys": [
          "JRN-01"
        ]
      },
      {
        "id": "REQ-02",
        "cap": "CAP-01",
        "evidence": "live",
        "journeys": [
          "JRN-01"
        ]
      },
      {
        "id": "REQ-03",
        "cap": "CAP-01",
        "evidence": "live",
        "journeys": [
          "JRN-01"
        ]
      }
    ],
    "journeys": [
      "JRN-01"
    ],
    "contracts": [
      {
        "id": "CTR-01",
        "provider": "fx-api",
        "consumer": "fx-web"
      }
    ],
    "open_questions": [
      {
        "id": "OPQ-01",
        "owner": "PM",
        "blocking": false,
        "required_by": "spec",
        "default": "90 days"
      }
    ]
  },
  "negative_paths": {
    "CAP-01": {
      "error": "REQ-02",
      "empty": "n/a: a picked entry is never blank",
      "unavailable": "REQ-02",
      "waiting": {
        "req": "REQ-03",
        "bound": "10 s"
      },
      "repeat": "n/a: each submit is its own round trip",
      "unauthorized": "n/a: no accounts",
      "partial": "n/a: one name per submit"
    }
  },
  "success": {
    "counted_by": "actor",
    "counted": "submits picked from a suggestion / all submits",
    "threshold": "15%",
    "window": "30 days",
    "lands_in": "CTR-01"
  },
  "nfr": {
    "areas": {
      "security": "specified",
      "reliability": "specified",
      "performance": "specified",
      "observability": "specified",
      "privacy": "specified",
      "migration": "specified",
      "rollback": "specified",
      "operations": "specified"
    }
  },
  "adjacent": [
    {
      "prd": "INIT-FX-000",
      "line": "No history across visits.",
      "effect": "reversed-in-part",
      "decision": "PDC-02"
    }
  ],
  "exposures": [
    {
      "what": "past entries on focus",
      "who": "second person, shared device",
      "decision": "PDC-03"
    }
  ],
  "assumptions": [
    {
      "id": "ASM-01",
      "evidence": "none",
      "kills_shape": true,
      "confirm_by": {
        "who": "Platform engineer",
        "stage": "spike"
      },
      "status": "open"
    }
  ],
  "decisions": [
    {
      "id": "PDC-01",
      "source_stage": "outline",
      "q": "Q1",
      "kind": "shape"
    },
    {
      "id": "PDC-02",
      "source_stage": "outline",
      "q": "Q2",
      "kind": "adjacent-change"
    },
    {
      "id": "PDC-03",
      "source_stage": "outline",
      "q": "Q3",
      "kind": "exposure"
    },
    {
      "id": "PDC-04",
      "source_stage": "readiness",
      "q": "Q1",
      "kind": "user-visible"
    },
    {
      "id": "PDC-05",
      "kind": "promote",
      "source_stage": "promote",
      "q": "Q2"
    }
  ],
  "challenge": {
    "C3": "asked",
    "C4": "asked",
    "C5": "asked",
    "C6": "asked",
    "C7": "asked",
    "C1": "settled",
    "C2": "settled"
  },
  "data_flows": [],
  "untrusted_input": [
    {
      "input": "the name a user submits",
      "used_where": "shown back in the reply",
      "handling": "escaped",
      "decision": "PDC-01"
    }
  ],
  "handoff": {
    "stage": "write-prd",
    "outcome": "promoted",
    "next": "prd-pr-action",
    "forge": {
      "title": "prd: INIT-FX-030",
      "body-from": "docs/prd/INIT-FX-030.md",
      "includable": [
        "docs/prd/INIT-FX-030.md"
      ]
    }
  },
  "promote": {
    "q": "Q2",
    "chosen_n": 1,
    "readiness_recommended": 1,
    "why": "candidate 1, because the shared screen must stay clean",
    "answers": []
  }
}
```
