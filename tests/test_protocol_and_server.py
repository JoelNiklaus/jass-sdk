"""Protocol jass-arena/1: models, JSON Schema files and the SDK server handler."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from jass_sdk import protocol
from jass_sdk.protocol import ActRequest, ActResponse, InfoResponse
from jass_sdk.server import make_handler

# the canonical schema files: protocol/v1 next to the SDK (its public repository) or in the jass-leaderboard checkout
REPO = next(p for p in Path(__file__).resolve().parents[1:3] if (p / "protocol" / "v1").is_dir())

CARD_REQUEST = {
    "protocol": "jass-arena/1",
    "ruleset": "schieber-dup/1",
    "request_id": "r_1",
    "game_token": "g_1",
    "decision": "card",
    "seat": 2,
    "dealer": 1,
    "forehand": 0,
    "pushed": True,
    "declarer": 2,
    "trump": "H",
    "hand": ["HJ", "H9", "HA", "S10", "C6", "D7"],
    "tricks": [
        {"leader": 0, "cards": ["HK", "H6", "HQ", "H7"], "winner": 0, "points": 7},
        {"leader": 0, "cards": ["SA", "S6", "S9", "SK"], "winner": 0, "points": 15},
    ],
    "current_trick": {"leader": 0, "cards": ["C9", "CK"]},
    "points": {"team_of_seat": 22, "other_team": 0},
    "legal_actions": ["HJ", "H9", "HA", "C6"],
    "time_budget_ms": 60000,
    "rng_seed": 1849120337,
}


def test_card_request_from_the_proposal_parses():
    req = ActRequest.model_validate(CARD_REQUEST)
    assert req.decision == "card" and req.trump == "H" and req.current_trick.cards == ["C9", "CK"]


def test_unknown_fields_are_ignored_in_both_directions():
    req = ActRequest.model_validate({**CARD_REQUEST, "future_field": 1})
    assert not hasattr(req, "future_field")
    assert ActResponse.model_validate({"action": "HJ", "later": True}).action == "HJ"


def test_invalid_card_code_and_decision_are_rejected():
    with pytest.raises(ValidationError):
        ActRequest.model_validate({**CARD_REQUEST, "hand": ["XX"]})
    with pytest.raises(ValidationError):
        ActRequest.model_validate({**CARD_REQUEST, "decision": "bid"})


def test_response_info_is_capped_at_4kb():
    with pytest.raises(ValidationError):
        ActResponse.model_validate({"action": "HJ", "info": {"x": "a" * 5000}})


def test_observation_helpers_give_relative_seats():
    req = ActRequest.model_validate(CARD_REQUEST)
    # Play passes p -> (p+3) % 4, so after South (2) comes East (1), before it West (3).
    assert (req.partner, req.left, req.right) == (0, 1, 3)


@pytest.mark.parametrize("name", sorted(protocol.SCHEMAS))
def test_published_json_schema_files_match_the_models(name):
    path = REPO / "protocol" / "v1" / f"{name}.schema.json"
    assert json.loads(path.read_text()) == protocol.SCHEMAS[name].model_json_schema(), (
        "regenerate with: python -m jass_sdk.protocol protocol/v1"
    )


def _bot(obs):
    return obs.legal_actions[-1]


def test_server_answers_info_healthz_and_act():
    handle = make_handler(_bot, name="last", version="1.0")
    status, body = handle("GET", "/v1/info", b"")
    assert status == 200 and InfoResponse.model_validate(body).name == "last"
    assert body["protocols"] == ["jass-arena/1"]
    assert handle("GET", "/healthz", b"")[0] == 200
    status, body = handle("POST", "/v1/act", json.dumps(CARD_REQUEST).encode())
    assert (status, body) == (200, {"action": "C6"})


def test_server_rejects_bad_requests_and_unknown_paths():
    handle = make_handler(_bot, name="last", version="1.0")
    assert handle("POST", "/v1/act", b"{not json")[0] == 400
    assert handle("POST", "/v1/act", b'{"decision": "card"}')[0] == 400
    assert handle("GET", "/nope", b"")[0] == 404


def test_server_accepts_a_bot_object_with_trump_and_card_methods():
    class Bot:
        name, version = "obj", "2"

        def choose_trump(self, obs):
            return "OBE"

        def choose_card(self, obs):
            return obs.legal_actions[0]

    handle = make_handler(Bot())
    trump_req = {**CARD_REQUEST, "decision": "trump", "trump": None, "tricks": [], "current_trick": None,
                 "legal_actions": ["D", "H", "S", "C", "OBE", "UNE", "PUSH"], "pushed": False, "declarer": None}
    assert handle("POST", "/v1/act", json.dumps(trump_req).encode())[1] == {"action": "OBE"}
    assert handle("POST", "/v1/act", json.dumps(CARD_REQUEST).encode())[1] == {"action": "HJ"}
    assert handle("GET", "/v1/info", b"")[1]["name"] == "obj"


def test_server_reports_a_crashing_bot_as_500():
    def boom(obs):
        raise RuntimeError("bug")

    assert make_handler(boom)("POST", "/v1/act", json.dumps(CARD_REQUEST).encode())[0] == 500
