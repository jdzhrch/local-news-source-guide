"""Copy the two guide files into this repo.

Usage:
    uv run python scripts/copy_guide.py GUIDE_DIR

GUIDE_DIR is a folder holding two files built together from the same tables
in the public data repository (github.com/jdzhrch/local-news-source-data):

    data.json     -> static/data/guide-data.json  (the page tables)
    knowledge.md  -> knowledge/knowledge.md       (the model's knowledge)

The folder is only read. Both files are copied byte for byte, so the tables
and the model always use the same content. Nothing is copied unless both
files pass a basic shape check. To try the page without real data, pass
tests/fixtures/guide, a small invented sample in the same shape.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "static" / "data" / "guide-data.json"
KNOWLEDGE_OUT = ROOT / "knowledge" / "knowledge.md"

# Top-level keys the page reads, with the type each must have.
SHAPE = {"scope": dict, "stories": list, "entry_points": list, "tools": list}


class GuideError(Exception):
    pass


def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise GuideError(f"{path} is missing") from exc
    except OSError as exc:
        raise GuideError(f"{path} could not be read: {exc}") from exc


def reject_constant(name: str) -> None:
    # Browsers cannot parse NaN or Infinity, so the page would fail to load.
    raise ValueError(f"{name} is not allowed in JSON")


def check_data(path: Path, raw: bytes) -> dict:
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise GuideError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise GuideError(f"{path} must hold a JSON object")
    for key, kind in SHAPE.items():
        if not isinstance(data.get(key), kind):
            raise GuideError(f"{path} needs a {kind.__name__} under {key!r}")
    if not data["stories"]:
        raise GuideError(f"{path} has no stories")
    for key in ("stories", "entry_points", "tools"):
        for n, item in enumerate(data[key]):
            if not isinstance(item, dict):
                raise GuideError(f"{path}: {key}[{n}] is not an object")
    for story in data["stories"]:
        uses = story.get("uses")
        if not isinstance(uses, list):
            raise GuideError(f"{path}: story {story.get('id')} has no list of uses")
        for use in uses:
            if not isinstance(use, dict):
                raise GuideError(f"{path}: story {story.get('id')} has a use that is not an object")
            needs, sources = use.get("needs"), use.get("sources")
            # The page pairs each need with the source at the same position.
            if not (isinstance(needs, list) and isinstance(sources, list)) or len(needs) != len(
                sources
            ):
                raise GuideError(
                    f"{path}: story {story.get('id')}, {use.get('entry_point')!r}: "
                    "needs and sources must be lists of the same length"
                )
    return data


def check_knowledge(path: Path, raw: bytes) -> None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GuideError(f"{path} is not UTF-8 text") from exc
    if not text.strip():
        raise GuideError(f"{path} is empty")


def write_atomically(target: Path, raw: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.copying")
    temp.write_bytes(raw)
    os.replace(temp, target)


def copy_guide(
    guide_dir: Path, data_out: Path = DATA_OUT, knowledge_out: Path = KNOWLEDGE_OUT
) -> dict:
    if data_out.resolve() == knowledge_out.resolve():
        raise GuideError("the two output paths must differ")
    # Read each file once and write exactly the bytes that were checked, so a
    # rebuild running at the same time cannot slip an unchecked file through.
    data_raw = read_bytes(guide_dir / "data.json")
    knowledge_raw = read_bytes(guide_dir / "knowledge.md")
    data = check_data(guide_dir / "data.json", data_raw)
    check_knowledge(guide_dir / "knowledge.md", knowledge_raw)
    # Each file is swapped in whole, so a reader never sees a half-written one.
    write_atomically(data_out, data_raw)
    write_atomically(knowledge_out, knowledge_raw)
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("guide_dir", type=Path, help="folder with data.json and knowledge.md")
    parser.add_argument("--data-out", type=Path, default=DATA_OUT)
    parser.add_argument("--knowledge-out", type=Path, default=KNOWLEDGE_OUT)
    args = parser.parse_args(argv)
    try:
        data = copy_guide(args.guide_dir, args.data_out, args.knowledge_out)
    except GuideError as exc:
        print(f"Nothing copied: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Copy failed, check both output files: {exc}", file=sys.stderr)
        return 1
    print(
        f"Copied {len(data['stories'])} stories, {len(data['entry_points'])} entry points, "
        f"{len(data['tools'])} tools to {args.data_out}, and knowledge to {args.knowledge_out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
