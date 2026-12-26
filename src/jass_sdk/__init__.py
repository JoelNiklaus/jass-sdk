"""jass-sdk: write a Duplicate Schieber bot as `def act(obs) -> action` and serve it (protocol jass-arena/1)."""
from importlib.metadata import PackageNotFoundError, version

from .protocol import (
    CARDS,
    PROTOCOL,
    PUSH,
    RULESET,
    TRUMPS,
    ActRequest,
    ActResponse,
    InfoResponse,
    Observation,
)
from .server import make_handler, make_server, serve

try:
    __version__ = version("jass-sdk")
except PackageNotFoundError:  # pragma: no cover - a source tree that is not installed
    __version__ = "0+unknown"

__all__ = [
    "CARDS", "PROTOCOL", "PUSH", "RULESET", "TRUMPS", "ActRequest", "ActResponse", "InfoResponse",
    "Observation", "make_handler", "make_server", "serve", "__version__",
]
