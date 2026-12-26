"""Conformance kit: check a bot endpoint for protocol correctness, legal answers and latency.

The cases (`conformance_cases.json`) are real game states from the public practice set: trump
decisions by the forehand and by the partner after a push, and card decisions in all six trump modes,
including single-legal-card positions and the last trick. Every answer must be in `legal_actions`.
"""
from __future__ import annotations

import json
import statistics
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .protocol import PROTOCOL, ActResponse, InfoResponse

CASES_PATH = Path(__file__).with_name("conformance_cases.json")
Transport = Callable[[str, str, bytes], "tuple[int, Any]"]


def load_cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text())


def http_transport(base_url: str, timeout_s: float = 660.0) -> Transport:
    base = base_url.rstrip("/")

    def send(method: str, path: str, body: bytes) -> tuple[int, Any]:
        req = urllib.request.Request(base + path, data=body if method == "POST" else None, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode(errors="replace")

    return send


def _act(send: Transport, case: dict, clock: Callable[[], float]) -> tuple[str | None, str | None, float]:
    """(action, error, seconds) for one request."""
    body = json.dumps({k: v for k, v in case.items() if k != "tag"}).encode()
    start = clock()
    try:
        status, payload = send("POST", "/v1/act", body)
    except Exception as e:  # connection refused, timeout
        return None, f"{type(e).__name__}: {e}", clock() - start
    elapsed = clock() - start
    if status != 200:
        return None, f"HTTP {status}: {str(payload)[:200]}", elapsed
    try:
        return ActResponse.model_validate(payload).action, None, elapsed
    except ValidationError as e:
        return None, f"bad response: {e.errors()[0]['msg']}", elapsed


def _percentile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def run_check(send: Transport, cases: list[dict] | None = None, clock: Callable[[], float] = time.perf_counter,
              concurrency: int = 8) -> dict:
    cases = cases if cases is not None else load_cases()
    checks: dict[str, dict] = {}

    try:
        status, info = send("GET", "/v1/info", b"")
        info_model = InfoResponse.model_validate(info) if status == 200 else None
    except Exception as e:  # noqa: BLE001
        status, info_model, info = None, None, str(e)
    checks["info"] = {"ok": info_model is not None and PROTOCOL in info_model.protocols,
                      "detail": info_model.model_dump() if info_model else f"{status}: {info}"}
    try:
        checks["healthz"] = {"ok": send("GET", "/healthz", b"")[0] == 200}
    except Exception as e:  # noqa: BLE001
        checks["healthz"] = {"ok": False, "detail": str(e)}

    answers, failures, latency = [], [], {"trump": [], "card": []}
    for case in cases:
        action, error, seconds = _act(send, case, clock)
        answers.append(action)
        latency[case["decision"]].append(seconds * 1000)
        if error or action not in case["legal_actions"]:
            failures.append({"request_id": case["request_id"], "tag": case["tag"], "action": action,
                             "error": error, "legal_actions": case["legal_actions"]})
    checks["legality"] = {"ok": not failures, "cases": len(cases), "failures": failures}

    extra = {**cases[-1], "x_future_field": {"nested": [1, 2]}}
    action, error, _ = _act(send, extra, clock)
    checks["unknown_fields"] = {"ok": error is None and action in extra["legal_actions"], "error": error}

    if info_model is not None and info_model.deterministic:
        again = [_act(send, c, clock)[0] for c in cases]
        diff = [c["request_id"] for c, a, b in zip(cases, answers, again) if a != b]
        checks["determinism"] = {"ok": not diff, "mismatches": diff}

    with ThreadPoolExecutor(concurrency) as pool:
        results = list(pool.map(lambda c: _act(send, c, clock), cases[:concurrency * 2]))
    errors = [e for _, e, _ in results if e]
    checks["concurrency"] = {"ok": not errors, "parallel": concurrency, "errors": errors[:5]}

    budgets = {k: next(c["time_budget_ms"] for c in cases if c["decision"] == k) for k in latency if latency[k]}
    report_latency = {
        k: {"n": len(v), "p50_ms": statistics.median(v), "p95_ms": _percentile(v, 0.95), "max_ms": max(v),
            "budget_ms": budgets[k]}
        for k, v in latency.items() if v
    }
    checks["latency"] = {"ok": all(v["max_ms"] <= v["budget_ms"] for v in report_latency.values())}
    return {"ok": all(c["ok"] for c in checks.values()), "checks": checks, "latency": report_latency}


def format_report(report: dict) -> str:
    lines = [f"{'PASS' if report['ok'] else 'FAIL'}  jass-sdk conformance ({PROTOCOL})"]
    for name, c in report["checks"].items():
        lines.append(f"  {'ok ' if c['ok'] else 'BAD'} {name}")
        for f in c.get("failures", [])[:5]:
            lines.append(f"      {f['tag']} {f['request_id']}: answered {f['action']!r} {f['error'] or ''}")
    for kind, v in report["latency"].items():
        lines.append(f"  latency {kind}: p50 {v['p50_ms']:.1f} ms, p95 {v['p95_ms']:.1f} ms, "
                     f"max {v['max_ms']:.1f} ms (budget {v['budget_ms']} ms)")
    return "\n".join(lines)
