"""`jass-sdk`: the conformance kit against a running bot (`check`) and the protocol's JSON Schemas (`schemas`)."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .check import format_report, http_transport, run_check
from .protocol import write_schemas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jass-sdk")
    parser.add_argument("--version", action="version", version=f"jass-sdk {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check", help="conformance kit against a bot URL")
    check.add_argument("url", help="base URL, e.g. http://localhost:8080")
    check.add_argument("--json", help="also write the full report as JSON to this file")
    schemas = sub.add_parser("schemas", help="write the JSON Schemas of protocol jass-arena/1 into a directory")
    schemas.add_argument("dir")
    args = parser.parse_args(argv)

    if args.cmd == "schemas":
        for path in write_schemas(args.dir):
            print(path)
        return 0
    report = run_check(http_transport(args.url))
    print(format_report(report))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(report, f, indent=2)
    return 0 if report["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
