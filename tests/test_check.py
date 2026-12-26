"""Conformance kit: `jass-sdk check <url>` against good and broken bots (in-process transport)."""
import json
import threading
from pathlib import Path

from jass_sdk.check import CASES_PATH, load_cases, run_check
from jass_sdk.cli import main
from jass_sdk.server import make_handler, make_server


def _transport(bot, **info):
    handle = make_handler(bot, **info)
    return lambda method, path, body: handle(method, path, body)


def first_legal(obs):
    return obs.legal_actions[0]


def test_cases_cover_every_trump_mode_push_and_edge_cases():
    cases = load_cases()
    kinds = {c["tag"] for c in cases}
    assert {"forehand_trump", "after_push_trump", "single_legal", "last_trick"} <= kinds
    assert {c["trump"] for c in cases if c["decision"] == "card"} == {"D", "H", "S", "C", "OBE", "UNE"}
    assert any(c["pushed"] for c in cases if c["decision"] == "card")


def test_a_correct_bot_passes():
    report = run_check(_transport(first_legal, name="ok", version="1", deterministic=True))
    assert report["ok"], report
    assert report["checks"]["legality"]["failures"] == []
    assert report["latency"]["card"]["budget_ms"] == 60_000 and report["latency"]["trump"]["budget_ms"] == 600_000


def test_a_bot_that_pushes_after_a_push_fails_legality():
    report = run_check(_transport(lambda o: "PUSH" if o.decision == "trump" else o.legal_actions[0]))
    assert not report["ok"]
    assert any(f["tag"] == "after_push_trump" for f in report["checks"]["legality"]["failures"])


def test_a_non_deterministic_bot_that_claims_determinism_fails():
    n = [0]

    def flaky(obs):
        n[0] += 1
        return obs.legal_actions[n[0] % len(obs.legal_actions)]

    report = run_check(_transport(flaky, deterministic=True))
    assert not report["checks"]["determinism"]["ok"] and not report["ok"]


def test_a_slow_bot_fails_latency_on_a_fake_clock():
    t = [0.0]

    def slow(obs):
        t[0] += 601.0  # over the 60 s card and 600 s trump budgets
        return obs.legal_actions[0]

    report = run_check(_transport(slow), clock=lambda: t[0])
    assert not report["checks"]["latency"]["ok"] and report["latency"]["card"]["max_ms"] >= 601_000


def test_cli_checks_a_real_local_server(capsys, tmp_path):
    server = make_server(first_legal, port=0, name="local", version="1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        out = tmp_path / "report.json"
        code = main(["check", f"http://127.0.0.1:{server.server_address[1]}", "--json", str(out)])
    finally:
        server.shutdown()
    assert code == 0 and json.loads(out.read_text())["ok"]
    assert "PASS" in capsys.readouterr().out


def test_cases_file_ships_inside_the_package():
    assert CASES_PATH.parent.name == "jass_sdk" and Path(CASES_PATH).exists()
