from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from scripts import copy_walkthrough as cw

# A real screenshot from the copied set stands in for the source repo's files.
SHOT = next(iter(sorted(cw.IMAGES_OUT.glob("*.jpg"))))

MARKDOWN = """# A walkthrough

Opening paragraph.

## Step 1

1. Click **Add**.

   ![The Add button](walkthrough/one.jpg)

<sub>Optional ([screenshot](walkthrough/two.jpg)).</sub>

See [Install](../README.md#install) or [the site](https://example.org/).
"""


@pytest.fixture
def source(tmp_path) -> Path:
    docs = tmp_path / "docs"
    (docs / "walkthrough").mkdir(parents=True)
    for name in ("one.jpg", "two.jpg", "unused.jpg"):
        shutil.copy(SHOT, docs / "walkthrough" / name)
    md = docs / "walkthrough.md"
    md.write_text(MARKDOWN, encoding="utf-8")
    return md


def run(source: Path, tmp_path: Path) -> int:
    out = tmp_path / "out"
    return cw.main(
        [
            str(source),
            "--markdown-out",
            str(out / "walkthrough.md"),
            "--images-out",
            str(out / "img"),
            "--html-out",
            str(out / "walkthrough.html"),
        ]
    )


def test_copies_the_markdown_and_only_the_referenced_images(source, tmp_path):
    stale = tmp_path / "out" / "img" / "old.jpg"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    assert run(source, tmp_path) == 0
    out = tmp_path / "out"
    assert (out / "walkthrough.md").read_bytes() == source.read_bytes()
    assert sorted(p.name for p in (out / "img").iterdir()) == ["one.jpg", "two.jpg"]
    page = (out / "walkthrough.html").read_text(encoding="utf-8")
    width, height = cw.image_size(SHOT.read_bytes())
    assert (
        f'<img src="/static/walkthrough/one.jpg" alt="The Add button" width="{width}" '
        f'height="{height}" loading="lazy" decoding="async" />'
    ) in page
    assert page.startswith("<h2>A walkthrough</h2>")
    assert "<h3>Step 1</h3>" in page
    assert '<a href="/static/walkthrough/two.jpg">' in page
    assert '<a href="https://github.com/jdzhrch/Open-Civic-Query#install" target="_blank"' in page
    assert '<a href="https://example.org/" target="_blank" rel="noopener noreferrer">' in page
    assert "<sub>" in page


@pytest.mark.parametrize(
    "change, problem",
    [
        (lambda t: t.replace("one.jpg", "gone.jpg"), "missing"),
        (lambda t: t + "\n<script>alert(1)</script>\n", "raw HTML"),
        (lambda t: t + '\nText <span style="color:red">red</span>.\n', "raw HTML"),
        (lambda t: t.replace("The Add button", ""), "no alt text"),
        (lambda t: t + "\n[x](javascript:alert(1))\n", "javascript"),
        (lambda t: t + "\n[x](mailto:a@example.org)\n", "neither"),
        (lambda t: t.replace("# A walkthrough", "A walkthrough"), "title"),
    ],
)
def test_nothing_is_copied_when_a_check_fails(source, tmp_path, capsys, change, problem):
    source.write_text(change(MARKDOWN), encoding="utf-8")
    assert run(source, tmp_path) == 1
    assert problem in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_image_size_reads_jpeg_and_png():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (640).to_bytes(4) + (480).to_bytes(4)
    assert cw.image_size(png) == (640, 480)
    with pytest.raises(cw.WalkthroughError):
        cw.image_size(b"GIF89a")
