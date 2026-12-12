"""The creative analyst: a vision model looks at the images and video frames themselves."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

from data import ROOT
from llm import Session
from media import CACHE as TRANSCRIBED
from media import _image, frames, paths
from plan import TEXT, _array, _object
from settings import model

MAX_ADS = 8
STORE = ROOT / "synthetic_data" / "creative"
LOCK = threading.Lock()
NOTE = _object(
    elements=_array(_object(element=TEXT, detail=TEXT, reference=TEXT)),
    hook=TEXT,
    cta=TEXT,
)
PROMPT = (
    "Look at this advertisement. List what a viewer sees or hears that could change a funding or "
    "editing decision: on-screen text word for word, people, objects, setting, offer. reference is "
    "a timestamp for video, or the card or image detail. Report only what is there."
)


def heard(ad_id: str) -> str:
    """Speech was already transcribed once; reuse it."""
    if not TRANSCRIBED.exists():
        return ""
    return str(json.loads(TRANSCRIBED.read_text()).get(ad_id, {}).get("heard", ""))


def content(ad: dict[str, Any]) -> list[dict[str, str]]:
    files = paths(ad)
    head = f"{PROMPT}\nAd copy: {ad['ad_copy']}\nButton: {ad['cta']}"
    if files[0].suffix.lower() != ".mp4":
        return [{"type": "input_text", "text": head}, *map(_image, files)]
    parts = [{"type": "input_text", "text": head}]
    for seconds, url in frames(files[0]):
        parts.append({"type": "input_text", "text": f"Frame at {seconds:.1f}s"})
        parts.append({"type": "input_image", "image_url": url})
    if spoken := heard(ad["ad_id"]):
        parts.append({"type": "input_text", "text": f"Speech transcript: {spoken}"})
    return parts


def _look(session: Session, ad: dict[str, Any]) -> dict[str, Any]:
    shape = {"type": "json_schema", "name": "creative", "schema": NOTE, "strict": True}
    items = [{"role": "user", "content": content(ad)}]
    response = session.call(f"look:{ad['ad_id']}", items, text={"format": shape})
    seen: dict[str, Any] = json.loads(response.output_text)
    return seen


def client_ads(records: dict[str, Any]) -> list[dict[str, Any]]:
    campaign = records["request"]["campaign_id"]
    mine = [
        a
        for a in records["ads"]
        if a["ad_source"] == "campaign" and a["campaign_id"] == campaign and a["media_path"]
    ]
    return mine[:MAX_ADS]


def notes(session: Session, records: dict[str, Any], store: Path = STORE) -> dict[str, Any]:
    """One look per ad and vision model; later cases reuse it."""
    name = model("vision")
    session = replace(session, model=name, effort="low", system="You describe advertisements.")
    path = store / f"{name}.json"
    found = {}
    for ad in client_ads(records):
        with LOCK:
            cache = json.loads(path.read_text()) if path.exists() else {}
        seen = cache.get(ad["ad_id"]) or _look(session, ad)
        with LOCK:
            cache = json.loads(path.read_text()) if path.exists() else {}
            cache[ad["ad_id"]] = seen
            path.parent.mkdir(parents=True, exist_ok=True)
            # Other runs read this file too, so it is replaced whole.
            part = path.with_suffix(f".{os.getpid()}.part")
            part.write_text(json.dumps(cache, indent=1), encoding="utf-8")
            part.replace(path)
        found[ad["ad_id"]] = seen
    session.used_tool("look_at_creative", json.dumps(sorted(found)), json.dumps(found))
    return found
