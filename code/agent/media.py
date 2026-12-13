"""Turn each ad's image or video into timestamped text once, then reuse it.

python3 agent/media.py [--model NAME]   describe every ad not yet cached for that model
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import av
import openai
from data import DATASET, ROOT, table
from dotenv import load_dotenv
from faster_whisper import WhisperModel  # type: ignore[import-untyped]

from budget import Meter

CACHE = ROOT / "code" / "memory" / "media_notes.json"
DEFAULT_MODEL = "gpt-6-luna"
FRAMES = 8  # picked by hand: frames sampled evenly from a video
WIDTH = 640  # pixels; picked by hand, longest side of a frame sent for reading
PROMPT = (
    "These are {what} of one advertisement. Report only what is visible: on-screen text word for "
    "word, people, objects, setting, and for frames what happens at each timestamp. Then one "
    "line naming the opening hook and the call to action. No opinions. At most 150 words."
)


def _data_url(image: Any) -> str:
    image.thumbnail((WIDTH, WIDTH))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def frames(path: Path) -> list[tuple[float, str]]:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        length = float((stream.duration or 0) * (stream.time_base or 0))
        wanted = [length * i / FRAMES for i in range(FRAMES)]
        found: list[tuple[float, str]] = []
        for frame in container.decode(stream):
            if wanted and frame.time is not None and frame.time >= wanted[0]:
                found.append((frame.time, _data_url(frame.to_image())))  # type: ignore[no-untyped-call]
                wanted.pop(0)
    return found


def speech(path: Path, model: WhisperModel) -> str:
    segments, _ = model.transcribe(str(path), vad_filter=True)
    return " ".join(f"[{s.start:.0f}-{s.end:.0f}s] {s.text.strip()}" for s in segments)


def paths(ad: dict[str, Any]) -> list[Path]:
    """A carousel lists several files, one per line."""
    return [DATASET / line.strip() for line in ad["media_path"].splitlines() if line.strip()]


def _image(path: Path) -> dict[str, str]:
    encoded = base64.b64encode(path.read_bytes()).decode()
    return {"type": "input_image", "image_url": "data:image/jpeg;base64," + encoded}


def _content(files: list[Path], spoken: str) -> list[dict[str, str]]:
    if files[0].suffix.lower() != ".mp4":
        what = "the still image" if len(files) == 1 else "the carousel cards in order"
        return [{"type": "input_text", "text": PROMPT.format(what=what)}, *map(_image, files)]
    parts = [{"type": "input_text", "text": PROMPT.format(what="frames in order")}]
    for seconds, url in frames(files[0]):
        parts.append({"type": "input_text", "text": f"Frame at {seconds:.1f}s"})
        parts.append({"type": "input_image", "image_url": url})
    if spoken:
        parts.append({"type": "input_text", "text": f"Speech transcript: {spoken}"})
    return parts


def cache_for(model: str) -> Path:
    """Each vision model keeps its own notes, so two can be compared."""
    return CACHE if model == DEFAULT_MODEL else CACHE.with_name(f"media_notes.{model}.json")


def main() -> int:
    load_dotenv(ROOT / "code" / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=os.environ.get("VISION_MODEL", DEFAULT_MODEL))
    model = parser.parse_args().model
    cache = cache_for(model)
    client = openai.OpenAI(max_retries=3, timeout=120)
    meter = Meter("bakeoff", "media-notes")
    cache.parent.mkdir(exist_ok=True)
    notes = json.loads(cache.read_text()) if cache.exists() else {}
    todo = [a for a in table("ads") if a["ad_id"] not in notes and a["media_path"]]
    whisper = WhisperModel("base", device="cpu", compute_type="int8")
    spoken = {
        a["ad_id"]: speech(paths(a)[0], whisper) for a in todo if a["media_path"].endswith(".mp4")
    }

    def describe(ad: dict[str, Any]) -> tuple[str, dict[str, str]]:
        heard = spoken.get(ad["ad_id"], "")
        content = _content(paths(ad), heard)
        request = {
            "model": model,
            "input": [{"role": "user", "content": content}],
            "reasoning": {"effort": "low"},
            "max_output_tokens": 1500,
            "store": False,
        }
        seen = meter.create(client, request).output_text
        return ad["ad_id"], {"seen": seen, "heard": heard}

    with ThreadPoolExecutor(5) as pool:
        notes.update(dict(pool.map(describe, todo)))
    cache.write_text(json.dumps(notes, indent=1, sort_keys=True))
    print(f"{len(notes)} ads described, {len(spoken)} videos transcribed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
