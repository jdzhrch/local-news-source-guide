from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts import copy_guide

SAMPLE = Path(__file__).resolve().parent / "fixtures" / "guide"


@pytest.fixture
def guide(tmp_path) -> Path:
    folder = tmp_path / "guide"
    shutil.copytree(SAMPLE, folder)
    return folder


def outputs(tmp_path: Path) -> list[str]:
    return [
        "--data-out",
        str(tmp_path / "out" / "guide-data.json"),
        "--knowledge-out",
        str(tmp_path / "out" / "knowledge.md"),
    ]


def test_copies_both_files_byte_for_byte(guide, tmp_path, capsys):
    assert copy_guide.main([str(guide), *outputs(tmp_path)]) == 0
    out = tmp_path / "out"
    assert (out / "guide-data.json").read_bytes() == (guide / "data.json").read_bytes()
    assert (out / "knowledge.md").read_bytes() == (guide / "knowledge.md").read_bytes()
    assert "Copied 2 stories, 4 entry points, 3 tools" in capsys.readouterr().out


def test_sample_has_the_shape_the_page_reads():
    data = json.loads((SAMPLE / "data.json").read_text(encoding="utf-8"))
    story_keys = {
        "id",
        "outlet",
        "title",
        "headline",
        "url",
        "about_city",
        "awards",
        "categories",
        "years",
        "note",
        "uses",
    }
    award_keys = {"program", "organizer", "year", "category", "division", "placement"}
    point_keys = {
        "name",
        "kind",
        "level",
        "stories",
        "url",
        "official_interface",
        "official_interface_url",
        "official_interface_current",
        "free_service",
        "free_service_url",
        "paid_service",
        "paid_service_url",
        "tools_named",
        "tools_class",
        "tool_limits",
        "how_to_get",
    }
    tool_keys = {
        "name",
        "kind",
        "record_types",
        "places",
        "period",
        "gives",
        "price",
        "price_category",
        "ai_interface",
        "status",
        "url",
    }
    source_keys = {"source", "holder", "kind", "obtained", "official_url"}
    names = {p["name"] for p in data["entry_points"]}
    for story in data["stories"]:
        assert set(story) == story_keys
        assert all(set(a) == award_keys for a in story["awards"])
        for use in story["uses"]:
            assert use["entry_point"] in names
            assert len(use["needs"]) == len(use["sources"])
            assert all(set(s) == source_keys for s in use["sources"])
    assert all(set(p) == point_keys for p in data["entry_points"])
    for point in data["entry_points"]:
        for limit in point["tool_limits"]:
            assert set(limit) == {"tool", "excludes"}
            assert limit["tool"] in point["tools_named"] + point["tools_class"]
    assert isinstance(data["scope"]["tools_method"], str)
    assert all(set(t) == tool_keys for t in data["tools"])


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not json", "not valid JSON"),
        ("[]", "JSON object"),
        ('{"scope": {}, "stories": [], "entry_points": [], "tools": []}', "no stories"),
        ('{"scope": {}, "stories": [{}], "entry_points": {}, "tools": []}', "'entry_points'"),
        ('{"stories": [{}], "entry_points": [], "tools": []}', "'scope'"),
        ('{"scope": {"n": NaN}, "stories": [{}], "entry_points": [], "tools": []}', "NaN"),
        ('{"scope": {}, "stories": [null], "entry_points": [], "tools": []}', "stories[0]"),
        ('{"scope": {}, "stories": [{"id": 1}], "entry_points": [], "tools": [3]}', "tools[0]"),
        ('{"scope": {}, "stories": [{"id": 1}], "entry_points": [], "tools": []}', "list of uses"),
        (
            '{"scope": {}, "stories": [{"id": 1, "uses": [{"needs": ["a"], "sources": []}]}],'
            ' "entry_points": [], "tools": []}',
            "same length",
        ),
    ],
)
def test_bad_data_copies_nothing(guide, tmp_path, capsys, content, message):
    (guide / "data.json").write_text(content, encoding="utf-8")
    assert copy_guide.main([str(guide), *outputs(tmp_path)]) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("problem", ["missing", "empty", "binary"])
def test_bad_knowledge_copies_nothing(guide, tmp_path, capsys, problem):
    path = guide / "knowledge.md"
    if problem == "missing":
        path.unlink()
    elif problem == "empty":
        path.write_text("  \n", encoding="utf-8")
    else:
        path.write_bytes(b"\xff\xfe\x00")
    assert copy_guide.main([str(guide), *outputs(tmp_path)]) == 1
    assert "Nothing copied" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_missing_guide_folder(tmp_path, capsys):
    assert copy_guide.main([str(tmp_path / "nowhere"), *outputs(tmp_path)]) == 1
    assert "missing" in capsys.readouterr().err


def test_guide_folder_is_required(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        copy_guide.main(outputs(tmp_path))
    assert exc.value.code == 2
    assert "guide_dir" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_outputs_must_differ(guide, tmp_path, capsys):
    same = str(tmp_path / "out" / "both")
    assert copy_guide.main([str(guide), "--data-out", same, "--knowledge-out", same]) == 1
    assert "must differ" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_copy_replaces_old_files_and_leaves_no_temp(guide, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "guide-data.json").write_text("old", encoding="utf-8")
    assert copy_guide.main([str(guide), *outputs(tmp_path)]) == 0
    assert (out / "guide-data.json").read_bytes() == (guide / "data.json").read_bytes()
    assert sorted(p.name for p in out.iterdir()) == ["guide-data.json", "knowledge.md"]
