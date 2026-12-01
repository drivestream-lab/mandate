"""The pinned meta commit the verify scripts give their programme: the programme configuration and
every role card, committed to a run branch of the sandbox meta repository."""

import base64
from pathlib import Path

import yaml

from src.models.gate_models import GateClassType
from src.models.role_models import RoleCard
from tests.journeys.journey_support import SANDBOX_REPOS, AppCredentials, RunNamespace
from tests.journeys.outline_to_initiative.support import role_cards
from tests.journeys.release_a_wave.support import client
from tests.verify.sandbox_cleanup import META

PROGRAMME_CONFIG = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "onboard_a_programme"
    / "sandbox_meta_config"
    / "programme.yaml"
)
GATES: dict[str, tuple[GateClassType, ...]] = {
    "intent-decider": (GateClassType.INTENT,),
    "design-decider": (GateClassType.DESIGN,),
    "release-decider": (GateClassType.VERIFICATION,),
    "housekeeping-decider": (GateClassType.HOUSEKEEPING,),
}


def cards() -> dict[str, RoleCard]:
    """The programme's role cards: the journeys' cards, with each decider holding its gate class."""
    return {
        role: card.model_copy(update={"gates_held": GATES.get(role, ())})
        for role, card in role_cards().items()
    }


def commit_programme(credentials: AppCredentials, namespace: RunNamespace) -> str:
    """Commit the programme configuration and every role card to a run branch of the meta
    repository and return the commit that holds them: the programme's pin."""
    token = credentials.installation_token(SANDBOX_REPOS)
    files = {"config/programme.yaml": PROGRAMME_CONFIG.read_bytes()}
    for role, card in cards().items():
        files[f"config/roles/{role}.yaml"] = yaml.safe_dump(card.model_dump(mode="json")).encode()
    with client(META, token) as http:
        base = http.get("/git/ref/heads/develop").raise_for_status().json()["object"]["sha"]
        branch = namespace.branch("programme-pin")
        http.post("/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}).raise_for_status()
        commit = str(base)
        for path, content in files.items():
            body: dict[str, str] = {
                "message": f"{namespace.prefix} {path}",
                "content": base64.b64encode(content).decode(),
                "branch": branch,
            }
            current = http.get(f"/contents/{path}", params={"ref": branch})
            if current.status_code == 200:
                body["sha"] = current.json()["sha"]
            put = http.put(f"/contents/{path}", json=body).raise_for_status()
            commit = str(put.json()["commit"]["sha"])
    return commit
