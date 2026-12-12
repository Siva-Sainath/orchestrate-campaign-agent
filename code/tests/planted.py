"""Build a copy of the dataset with extra rows, so a test can plant evidence on purpose."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from data import DATASET


def copy_dataset(target: Path) -> Path:
    for source in DATASET.glob("*.sqlite"):
        shutil.copyfile(source, target / source.name)
    shutil.copytree(DATASET / "campaign_briefs", target / "campaign_briefs")
    return target


def insert(root: Path, table: str, **row: Any) -> None:
    columns = ", ".join(row)
    marks = ", ".join("?" * len(row))
    with closing(sqlite3.connect(root / f"{table}.sqlite")) as db, db:
        db.execute(f"insert into {table} ({columns}) values ({marks})", list(row.values()))  # noqa: S608
