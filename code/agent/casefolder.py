"""The files one case's Freehand agent may see: the same gated records, nothing else."""

from __future__ import annotations

import base64
import csv
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from creative import client_ads, heard
from data import ROOT
from media import frames, paths
from plan import PLAN_SCHEMA
from toolbox import load_tables

DOCS = (ROOT / "problem_statement.md", ROOT / "dataset" / "output_json.md")


def _media(folder: Path, records: dict[str, Any]) -> None:
    for ad in client_ads(records):
        target = folder / "media" / ad["ad_id"]
        target.mkdir(parents=True, exist_ok=True)
        files = paths(ad)
        if files[0].suffix.lower() != ".mp4":
            for number, source in enumerate(files, 1):
                shutil.copyfile(source, target / f"card_{number}{source.suffix.lower()}")
            continue
        for seconds, url in frames(files[0]):
            data = base64.b64decode(url.split(",", 1)[1])
            (target / f"frame_{seconds:05.1f}s.jpg").write_bytes(data)
        if spoken := heard(ad["ad_id"]):
            (target / "speech.txt").write_text(spoken, encoding="utf-8")


def build(folder: Path, records: dict[str, Any]) -> None:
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
    _media(folder, records)
