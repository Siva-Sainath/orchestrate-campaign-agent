"""The architectures that can be run."""

from __future__ import annotations

from decide import Design
from freehand import Freehand
from graph import Graph
from pipeline import Pipeline


def designs() -> dict[str, Design]:
    return {"freehand": Freehand(), "pipeline": Pipeline(), "graph": Graph()}
