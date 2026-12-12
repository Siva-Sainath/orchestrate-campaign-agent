"""The files one case's Freehand agent may see: the same gated records, nothing else."""

from __future__ import annotations

import csv
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from creative import heard
from data import ROOT
from plan import PLAN_SCHEMA
from toolbox import load_tables

DOCS = (ROOT / "problem_statement.md", ROOT / "dataset" / "output_json.md")


def build(folder: Path, records: dict[str, Any], seen: dict[str, Any]) -> None:
    """`seen` is what the vision model reported for each client ad."""
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "case.sqlite")) as db:
        load_tables(db, records)
    request = records["request"]
    with (folder / "request.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(request))
        writer.writeheader()
        writer.writerow(request)
    (folder / "brief.md").write_text(records["brief"], encoding="utf-8")
    (folder / "schema.json").write_text(json.dumps(PLAN_SCHEMA), encoding="utf-8")
    for source in DOCS:
        shutil.copyfile(source, folder / source.name)
    spoken = {ad: heard(ad) for ad in seen if heard(ad)}
    (folder / "creatives.json").write_text(json.dumps(seen), encoding="utf-8")
    if spoken:
        (folder / "speech.json").write_text(json.dumps(spoken), encoding="utf-8")
