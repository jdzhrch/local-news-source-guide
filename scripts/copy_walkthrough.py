"""Copy the OpenCivicQuery walkthrough into this repo for its page under How to start.

Usage:
    uv run python scripts/copy_walkthrough.py [WALKTHROUGH_MD]

WALKTHROUGH_MD is docs/walkthrough.md in a copy of the OpenCivicQuery repo.
By default the script looks for that copy beside this repo. That repo is only
read. The script writes three things:

    content/walkthrough.md      the Markdown, byte for byte
    static/walkthrough/*.jpg    only the screenshots the Markdown points to
    templates/walkthrough.html  the Markdown as HTML, set into /start/opencivicquery

The HTML is made here, once, so the site needs no Markdown library when it
runs. Headings move down one level, so the walkthrough's title is an h2 under
the page's h1 and its steps are h3s, with no level skipped. Each
screenshot gets its width and height, lazy loading and its alt text from the
Markdown. Links to other pages of the OpenCivicQuery repo point to the repo on
GitHub; outside links open in a new tab, like the tool links on the home page.
Raw HTML other than <sub> stops the copy. Nothing is written unless every
check passes. Run it again whenever the walkthrough changes over there.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token

ROOT = Path(__file__).resolve().parent.parent
# A clone of the repository is named Open-Civic-Query; an older local copy may
# be named opencivicquery.
_REPO_NAMES = ("Open-Civic-Query", "opencivicquery")
_SOURCES = [ROOT.parent / name / "docs" / "walkthrough.md" for name in _REPO_NAMES]
DEFAULT_SOURCE = next((path for path in _SOURCES if path.exists()), _SOURCES[0])
MARKDOWN_OUT = ROOT / "content" / "walkthrough.md"
IMAGES_OUT = ROOT / "static" / "walkthrough"
HTML_OUT = ROOT / "templates" / "walkthrough.html"

# Where the images are served, and where the source repo's own pages live.
IMAGE_URL = "/static/walkthrough/"
REPO_URL = "https://github.com/jdzhrch/Open-Civic-Query"
# The walkthrough's h1 becomes an h2 under the session page's own h1, and its
# h2s become h3s. The committed HTML was made with this shift, so changing it
# means copying the walkthrough again.
HEADING_SHIFT = 1
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
ALLOWED_HTML = {"<sub>", "</sub>"}


class WalkthroughError(Exception):
    pass


def image_size(raw: bytes) -> tuple[int, int]:
    """Width and height of a JPEG or PNG, read from its header."""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", raw[16:24])
    if raw[:2] != b"\xff\xd8":
        raise WalkthroughError("not a JPEG or PNG file")
    i = 2
    while i + 9 < len(raw):
        if raw[i] != 0xFF:
            i += 1
            continue
        marker = raw[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        (length,) = struct.unpack(">H", raw[i + 2 : i + 4])
        # Start-of-frame markers carry the size; C4, C8 and CC do not.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", raw[i + 5 : i + 9])
            return width, height
        i += 2 + length
    raise WalkthroughError("no image size found in the JPEG header")


def local_target(href: str) -> PurePosixPath | None:
    """A relative link or image path as a clean path, or None for a web address."""
    parts = urlsplit(href)
    if parts.scheme or parts.netloc:
        return None
    return PurePosixPath(parts.path)


def is_image_path(path: PurePosixPath) -> bool:
    return len(path.parts) == 2 and path.parts[0] == "walkthrough" and path.suffix in IMAGE_SUFFIXES


def referenced_images(text: str) -> list[str]:
    """File names of the screenshots the Markdown shows or links to, in order."""
    names: list[str] = []
    for token in MarkdownIt("commonmark").parse(text):
        for child in token.children or []:
            href = child.attrGet("src") if child.type == "image" else child.attrGet("href")
            if child.type not in ("image", "link_open") or not href:
                continue
            path = local_target(str(href))
            if path is not None and is_image_path(path) and path.name not in names:
                names.append(path.name)
    return names


def _fix_link(token: Token) -> None:
    href = str(token.attrGet("href") or "")
    parts = urlsplit(href)
    if parts.scheme in ("http", "https"):
        token.attrSet("target", "_blank")
        token.attrSet("rel", "noopener noreferrer")
        return
    if parts.scheme or parts.netloc:
        raise WalkthroughError(f"link {href!r} is neither a web address nor a relative path")
    path = PurePosixPath(parts.path)
    fragment = f"#{parts.fragment}" if parts.fragment else ""
    if is_image_path(path):
        token.attrSet("href", IMAGE_URL + path.name)
        return
    if not parts.path:
        return  # a link to a heading on the same page
    # Another page of the source repo: docs/<path> resolved against the repo root.
    resolved: list[str] = []
    for part in PurePosixPath("docs", path).parts:
        if part == "..":
            if not resolved:
                raise WalkthroughError(f"link {href!r} leaves the source repo")
            resolved.pop()
        elif part != ".":
            resolved.append(part)
    target = "/".join(resolved)
    # GitHub shows the README on the repo's front page.
    url = REPO_URL if target == "README.md" else f"{REPO_URL}/blob/main/{target}"
    url += fragment
    token.attrSet("href", url)
    token.attrSet("target", "_blank")
    token.attrSet("rel", "noopener noreferrer")


def render(text: str, sizes: dict[str, tuple[int, int]]) -> str:
    """The walkthrough Markdown as an HTML fragment for the page.

    `sizes` maps each screenshot's file name to its width and height.
    """
    md = MarkdownIt("commonmark")
    tokens = md.parse(text)
    for token in tokens:
        if token.type in ("heading_open", "heading_close"):
            level = min(int(token.tag[1]) + HEADING_SHIFT, 6)
            token.tag = f"h{level}"
        if token.type == "html_block":
            raise WalkthroughError(f"raw HTML block is not allowed: {token.content.strip()!r}")
        for child in token.children or []:
            if child.type == "html_inline" and child.content not in ALLOWED_HTML:
                raise WalkthroughError(f"raw HTML is not allowed: {child.content!r}")
            if child.type == "link_open":
                _fix_link(child)
            if child.type == "image":
                src = str(child.attrGet("src") or "")
                path = local_target(src)
                if path is None or not is_image_path(path):
                    raise WalkthroughError(f"image {src!r} is not in the walkthrough folder")
                if path.name not in sizes:
                    raise WalkthroughError(f"image {src!r} has no file")
                alt = "".join(c.content for c in child.children or [])
                if not alt.strip():
                    raise WalkthroughError(f"image {src!r} has no alt text")
                width, height = sizes[path.name]
                child.attrSet("src", IMAGE_URL + path.name)
                child.attrSet("width", str(width))
                child.attrSet("height", str(height))
                child.attrSet("loading", "lazy")
                child.attrSet("decoding", "async")
    out = md.renderer.render(tokens, md.options, {})
    for banned in ("<script", "<style", " style=", "javascript:"):
        if banned in out.lower():
            raise WalkthroughError(f"the HTML would contain {banned.strip()!r}")
    return out


def write_atomically(target: Path, raw: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.copying")
    temp.write_bytes(raw)
    os.replace(temp, target)


def copy_walkthrough(
    source: Path,
    markdown_out: Path = MARKDOWN_OUT,
    images_out: Path = IMAGES_OUT,
    html_out: Path = HTML_OUT,
) -> tuple[str, list[str]]:
    try:
        raw = source.read_bytes()
        text = raw.decode("utf-8")
    except FileNotFoundError as exc:
        raise WalkthroughError(f"{source} is missing") from exc
    except UnicodeDecodeError as exc:
        raise WalkthroughError(f"{source} is not UTF-8 text") from exc
    if not text.lstrip().startswith("# "):
        raise WalkthroughError(f"{source} does not start with a title")
    names = referenced_images(text)
    images: dict[str, bytes] = {}
    sizes: dict[str, tuple[int, int]] = {}
    for name in names:
        path = source.parent / "walkthrough" / name
        try:
            images[name] = path.read_bytes()
        except FileNotFoundError as exc:
            raise WalkthroughError(f"{path} is missing") from exc
        try:
            sizes[name] = image_size(images[name])
        except (WalkthroughError, struct.error) as exc:
            raise WalkthroughError(f"{path}: {exc}") from exc
    fragment = render(text, sizes)
    # Every check passed: write the images first, then the text that uses them.
    for name, data in images.items():
        write_atomically(images_out / name, data)
    for old in images_out.glob("*"):
        if old.is_file() and old.suffix.lower() in IMAGE_SUFFIXES and old.name not in images:
            old.unlink()
    write_atomically(markdown_out, raw)
    write_atomically(html_out, fragment.encode("utf-8"))
    return fragment, names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", nargs="?", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--markdown-out", type=Path, default=MARKDOWN_OUT)
    parser.add_argument("--images-out", type=Path, default=IMAGES_OUT)
    parser.add_argument("--html-out", type=Path, default=HTML_OUT)
    args = parser.parse_args(argv)
    try:
        _, names = copy_walkthrough(args.source, args.markdown_out, args.images_out, args.html_out)
    except WalkthroughError as exc:
        print(f"Nothing copied: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Copy failed, check the output files: {exc}", file=sys.stderr)
        return 1
    print(f"Copied the walkthrough and {len(names)} screenshots to {args.html_out.parent.parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
