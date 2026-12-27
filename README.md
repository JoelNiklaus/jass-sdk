# jass-sdk

The protocol, a bot server and the conformance kit of the
[Jass Leaderboard](https://joelniklaus-jass-leaderboard.hf.space): Duplicate Schieber (Swiss Jass) played by bots,
ranked by team points per deal out of 157.

| | |
|---|---|
| `jass_sdk.ActRequest`, `ActResponse`, `InfoResponse` | the protocol `jass-arena/1` as pydantic models |
| `jass_sdk.serve(act)` | serve `def act(obs) -> action` over HTTP |
| `jass-sdk check URL` | the conformance kit the leaderboard runs on every submitted image |
| `jass-sdk schemas DIR` | the protocol as JSON Schema files, for bots in other languages |

To enter a bot, start from the [starter bot](https://github.com/JoelNiklaus/jass-bot-starter) (standard library
only, with a local referee) and submit it on the [Submit](https://joelniklaus-jass-leaderboard.hf.space/submit) page.

For Rust, [jass-bot-kit](https://github.com/JoelNiklaus/jass-bot-kit) serves the same `jass-arena/1` protocol.
Use `jass-sdk check http://localhost:8080` against either implementation.

## Install

```bash
pip install "jass-sdk @ git+https://github.com/JoelNiklaus/jass-sdk@v1.0.0"   # Python 3.10+, needs pydantic 2
```

## A bot in a few lines

```python
from jass_sdk import serve


def act(obs):
    """obs is a jass_sdk.ActRequest: seat, hand, tricks, current trick, trump, legal_actions, ..."""
    return obs.legal_actions[0]


serve(act, port=8080, name="first-legal", version="1", deterministic=True)
```

A bot is a function `act(obs) -> action` or an object with `choose_trump(obs)` and `choose_card(obs)`. Return one
of `obs.legal_actions`, or a `jass_sdk.ActResponse` to add an `info` object (a small private log, at most 4 KB).

## Check it

```bash
jass-sdk check http://localhost:8080            # exit code 0: it conforms
jass-sdk check http://localhost:8080 --json report.json
```

The kit asks real positions from the public practice deals and checks: `GET /v1/info` and `GET /healthz`, a legal
answer to every position (trump decisions by the forehand and after a push, cards in all six modes, single legal
cards, the last trick), unknown request fields, determinism (if the bot declares it), concurrent requests and the
time limits. The leaderboard runs the same kit on every image it receives.

## The protocol (`jass-arena/1`)

A bot is an HTTP server on port 8080:

| Request | Answer |
|---|---|
| `GET /healthz` | `200` once it is ready |
| `GET /v1/info` | `{"name": ..., "version": ..., "protocols": ["jass-arena/1"], "rulesets": ["schieber-dup/1"], "deterministic": true, "max_concurrency": 2}` |
| `POST /v1/act` | `{"action": "<one of legal_actions>"}`, optionally with `"info": {...}` |

Every `POST /v1/act` is one decision and carries everything the seat may see, so a bot needs no state:

```json
{"protocol": "jass-arena/1", "ruleset": "schieber-dup/1", "request_id": "...", "game_token": "...",
 "decision": "card", "seat": 2, "dealer": 0, "forehand": 3, "pushed": false, "declarer": 3, "trump": "H",
 "hand": ["DA", "D6", "H9", "SK"],
 "tricks": [{"leader": 3, "cards": ["HA", "H6", "H7", "HQ"], "winner": 3, "points": 14}],
 "current_trick": {"leader": 3, "cards": ["D10"]},
 "points": {"team_of_seat": 14, "other_team": 0},
 "legal_actions": ["DA", "D6", "H9"], "time_budget_ms": 60000, "rng_seed": 123}
```

- **Seats** are absolute: N=0, E=1, S=2, W=3; N/S play against E/W; play passes from seat `p` to `(p + 3) % 4`.
- **Cards** are suit + rank: suits `D H S C`, ranks `A K Q J 10 9 8 7 6` (`DA`, `H10`, `C6`).
- **Trump decisions** have `"decision": "trump"` and `legal_actions` among `D H S C OBE UNE` (Obe-abe: high cards
  win; Une-ufe: low cards win), plus `PUSH` for the forehand before a push: the partner must then choose.
- **Rules:** Schieber with 36 cards and nine tricks, 157 points per deal; no Weis, no Stöck, no multipliers.
  Every deal is played twice with the cards swapped (duplicate), so luck largely cancels.
- **Time:** `time_budget_ms` is the real limit (60 s per card, 600 s per trump decision). A late, illegal or failed
  answer is replaced by a random legal card.
- **Ignore fields you do not know:** later versions of the protocol may add some.

`jass-sdk schemas DIR` writes `act_request.schema.json`, `act_response.schema.json` and `info_response.schema.json`;
the same files are in [`protocol/v1`](protocol/v1).

## Licence

MIT (see [LICENSE](LICENSE)).

[Changelog](CHANGELOG.md) · [Citation](CITATION.cff)
