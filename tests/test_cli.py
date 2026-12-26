"""The `jass-sdk` command an outside author runs: the conformance kit, the protocol's JSON Schemas, the version."""
import json
from pathlib import Path

import pytest

import jass_sdk
from jass_sdk.cli import main

CANONICAL = next(p / "protocol" / "v1" for p in Path(__file__).resolve().parents[1:3] if (p / "protocol" / "v1").is_dir())


def test_schemas_writes_the_canonical_protocol_files(tmp_path, capsys):
    assert main(["schemas", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(p.name for p in CANONICAL.glob("*.schema.json"))
    for name in written:
        assert json.loads((tmp_path / name).read_text()) == json.loads((CANONICAL / name).read_text())
    assert str(tmp_path / "act_request.schema.json") in capsys.readouterr().out


def test_version_is_the_package_version(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0
    assert capsys.readouterr().out.strip() == f"jass-sdk {jass_sdk.__version__}"
    assert jass_sdk.__version__ == "1.0.0"
