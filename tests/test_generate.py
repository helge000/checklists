"""generate.py: emergency placement, CLI/meta handling and full renders."""

import os
import shutil
from pathlib import Path

import pytest

from conftest import ROOT, checklist, column_of, section, text_positions


# ── Emergency placement on the right half (page 2) ──────────────────────────
@pytest.mark.parametrize("columns, emergency, preflight, meta, cli, expected", [
    # 2 cols/half, no preflight: emergency on p.2 col 2 (physical 4), p.2 col 1 free
    (4, 1, 0, {}, [], {"EMERG 1": 4}),
    (4, 1, 0, {"emergency_align": "auto"}, [], {"EMERG 1": 4}),
    # two emergency columns fill page 2
    (4, 2, 0, {}, [], {"EMERG 1": 3, "EMERG 2": 4}),
    # opt out: old placement, next to the fold
    (4, 1, 0, {"emergency_align": "left"}, [], {"EMERG 1": 3}),
    (4, 1, 0, {"emergency_align": "LEFT "}, [], {"EMERG 1": 3}),
    # CLI flag beats YAML meta
    (4, 1, 0, {"emergency_align": "left"}, ["--emergency-align", "right"], {"EMERG 1": 4}),
    # with a preflight block emergency always starts at p.2 col 1
    (4, 1, 1, {}, [], {"EMERG 1": 3, "PRE 1": 4}),
    (4, 1, 1, {"emergency_align": "right"}, [], {"EMERG 1": 3, "PRE 1": 4}),
    # 3 cols/half: auto stays left, right is opt-in
    (6, 1, 0, {}, [], {"EMERG 1": 4}),
    (6, 3, 0, {}, [], {"EMERG 1": 4, "EMERG 2": 5, "EMERG 3": 6}),
    (6, 1, 0, {"emergency_align": "right"}, [], {"EMERG 1": 6}),
    (6, 2, 0, {"emergency_align": "right"}, [], {"EMERG 1": 5, "EMERG 2": 6}),
    (6, 2, 1, {}, [], {"EMERG 1": 4, "EMERG 2": 5, "PRE 1": 6}),
])
def test_emergency_column(run_generate, columns, emergency, preflight, meta, cli, expected):
    g, pdf = run_generate(checklist(columns, emergency, preflight, **meta), *cli)
    for title, col in expected.items():
        assert column_of(g, pdf, title) == col, title


def with_normal_cols(doc, n):
    doc["normal"] = [{"col": c, "sections": [section(f"NORM {c}")]} for c in range(1, n + 1)]
    return doc


@pytest.mark.parametrize("columns, normal, emergency, preflight, meta, expected", [
    # normal col 3 takes the free p.2 col 1, emergency stays on p.2 col 2
    (4, 3, 1, 0, {}, {"NORM 3": 3, "EMERG 1": 4}),
    (4, 3, 1, 0, {"emergency_align": "right"}, {"NORM 3": 3, "EMERG 1": 4}),
    # no emergency: normal may fill page 2
    (4, 4, 0, 0, {}, {"NORM 3": 3, "NORM 4": 4}),
    # 3 per half, emergency pushed right: normal continues on p.2 col 1-2
    (6, 5, 1, 0, {"emergency_align": "right"}, {"NORM 4": 4, "NORM 5": 5, "EMERG 1": 6}),
    # no emergency, preflight on the outer column
    (4, 3, 0, 1, {}, {"NORM 3": 3, "PRE 1": 4}),
])
def test_normal_continues_on_page_2(run_generate, columns, normal, emergency, preflight, meta, expected):
    doc = with_normal_cols(checklist(columns, emergency, preflight, **meta), normal)
    g, pdf = run_generate(doc)
    for title, col in expected.items():
        assert column_of(g, pdf, title) == col, title


@pytest.mark.parametrize("columns, normal, emergency, preflight, meta, message", [
    (4, 3, 1, 0, {"emergency_align": "left"},
     "emergency col 1 and normal col 3 both land on page 2 col 1. Set meta.emergency_align: right"),
    (4, 3, 2, 0, {}, "emergency col 1 and normal col 3 both land on page 2 col 1"),
    (4, 3, 1, 1, {}, "emergency col 1 and normal col 3 both land on page 2 col 1"),
    (6, 4, 1, 0, {}, "emergency col 1 and normal col 4 both land on page 2 col 1"),
    (4, 4, 0, 1, {}, "preflight col 1 and normal col 4 both land on page 2 col 2."),
    (4, 5, 0, 0, {}, "normal col 5 does not fit on a 4-column page"),
    (4, 2, 3, 0, {}, "emergency col 3 does not fit on a 4-column page"),
])
def test_column_clash_is_an_error(run_generate, capsys, columns, normal, emergency, preflight, meta, message):
    doc = with_normal_cols(checklist(columns, emergency, preflight, **meta), normal)
    with pytest.raises(SystemExit):
        run_generate(doc)
    assert message in capsys.readouterr().err


def test_free_column_is_empty(run_generate):
    """Nothing at all is drawn in p.2 col 1 on the default 2-per-half page."""
    g, pdf = run_generate(checklist(4, 1, 0))
    left = g["col_x"](3)
    body = [t for t, xs in text_positions(pdf).items()
            for x in xs if left <= x <= left + g["COL_W"] and t not in ("D-TEST  DA40",)]
    assert body == []


@pytest.mark.parametrize("right, pre, used, align, offset", [
    (2, 0, 1, "auto", 1), (2, 0, 2, "auto", 0), (2, 0, 1, "left", 0), (2, 0, 1, "right", 1),
    (2, 1, 1, "auto", 0), (2, 1, 1, "right", 0), (2, 0, 0, "auto", 0),
    (3, 0, 1, "auto", 0), (3, 0, 1, "right", 2), (3, 0, 3, "right", 0), (3, 0, 5, "right", 0),
    (1, 0, 1, "auto", 0),
])
def test_emergency_offset(run_generate, right, pre, used, align, offset):
    g, _ = run_generate(checklist(4))
    assert g["emergency_offset"](right, pre, used, align) == offset


# ── Errors ───────────────────────────────────────────────────────────────────
def test_invalid_emergency_align_meta(run_generate, capsys):
    with pytest.raises(SystemExit) as e:
        run_generate(checklist(4, emergency_align="middle"))
    assert e.value.code == 2
    assert "emergency_align must be one of" in capsys.readouterr().err


def test_invalid_emergency_align_cli(run_generate):
    with pytest.raises(SystemExit):
        run_generate(checklist(4), "--emergency-align", "middle")


def test_non_mapping_yaml(run_generate, capsys):
    with pytest.raises(SystemExit):
        run_generate("- just\n- a list\n")
    assert "expected a YAML mapping" in capsys.readouterr().err


def test_missing_input(monkeypatch, capsys):
    import runpy, sys
    monkeypatch.setattr(sys, "argv", ["generate.py", "/nonexistent/x.yaml"])
    with pytest.raises(SystemExit):
        runpy.run_path(str(ROOT / "generate.py"), run_name="__main__")
    assert "Input file not found" in capsys.readouterr().err


# ── Rendering ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", sorted((ROOT / "aircraft").glob("*.yaml")), ids=lambda p: p.name)
def test_shipped_checklists_render(run_generate, path):
    g, pdf = run_generate(path.read_text(encoding="utf-8"))
    assert pdf.read_bytes().startswith(b"%PDF")
    assert "Generated using https://checklists.helgenberger.net/" in text_positions(pdf)


@pytest.mark.parametrize("name, expected", [
    # 3 per half with pre-flight: emergency p.2 col 1-2, pre-flight on the outer column
    ("example.yaml", {"BEFORE START": 1, "AFTER TAKE OFF": 2, "ENGINE FAILURE": 4,
                      "ENGINE FIRE": 5, "GENERAL": 6}),
    # 2 per half: normal col 3 on p.2 col 1, emergency on p.2 col 2
    ("example-2col.yaml", {"BEFORE START": 1, "OPERATING SPEEDS [KIAS]": 2, "AFTER TAKE OFF": 3,
                           "ENGINE FAILURE": 4, "ENGINE FIRE": 4}),
])
def test_examples_render_with_expected_layout(run_generate, name, expected):
    g, pdf = run_generate((ROOT / "aircraft" / name).read_text(encoding="utf-8"))
    assert pdf.read_bytes().startswith(b"%PDF")
    for title, col in expected.items():
        assert column_of(g, pdf, title) == col, title


def test_all_item_styles_and_section_types(run_generate):
    items = [
        "plain string item",
        42,
        {"Normal": "CALLOUT"},
        {"Blue": "STEP", "style": "blue"},
        {"Note text": None, "style": "note"},
        {"WARNING": None, "style": "warn"},
        {"— DIVIDER —": None, "style": "centered"},
        {"SUB PHASE": None, "style": "centered_blue"},
        {"Vne": 178, "style": "red"},
        {"style": "note"},
        {"Unknown style": "X", "style": "sparkly"},
        {"A label long enough that the dot leader has no room to draw at all here": "AND A LONG CALLOUT"},
    ]
    doc = checklist(6, 1, 1, revision="Rev 9", model="Test Model")
    doc["normal"][0]["sections"] = [
        section("STYLES", *items, header_color="green", body_bg=True),
        section("SPEEDS", {"Vr": 59}, {"Vy": 78}, {"Vne": 178, "style": "red"}, {"Vx": None}, type="speeds"),
    ]
    g, pdf = run_generate(doc)
    found = text_positions(pdf)
    for text in ("STYLES", "SPEEDS", "WARNING", "SUB PHASE", "Rev 9", "Test Model", "PRE FLIGHT",
                 "EMERGENCY PROCEDURES", "plain string item"):
        assert text in found, text
    assert g["parse_item"]({"Vne": 178, "style": "red"}) == {"label": "Vne", "callout": "178", "style": "red_bold"}
    assert g["resolve_hdr_color"]("nope") == g["resolve_hdr_color"]("black")


def test_preflight_only_strip_without_emergency_columns(run_generate):
    """Preflight filling the whole right half: no emergency strip, no separator."""
    doc = checklist(4, 0, 2)
    g, pdf = run_generate(doc)
    found = text_positions(pdf)
    assert "PRE FLIGHT" in found and "EMERGENCY PROCEDURES" not in found


def test_cli_overrides(run_generate):
    g, pdf = run_generate(checklist(4, scale=1.0), "--scale", "1.3", "--columns", "6", "--fold", "10",
                          "--col-gap", "2", "--outer-margin", "12", "--line-spacing", "1.6",
                          "--monospaced")
    assert g["N_COLS"] == 6 and g["SCALE"] == 1.3 and g["LINE_SPACING"] == 1.6
    assert g["FONT_CHOICE"] == "dejavu-mono"


def test_meta_font_and_column_clamp(run_generate):
    doc = checklist(4, font="arial")
    doc["meta"]["columns"] = 12
    g, _ = run_generate(doc)
    assert g["N_COLS"] == 6 and g["FONT_CHOICE"] == "arial"
    g, _ = run_generate(checklist(4, monospaced=True))
    assert g["FONT_CHOICE"] == "dejavu-mono"


def test_default_output_path_and_empty_blocks(run_generate):
    g, pdf = run_generate("meta:\nnormal:\nemergency:\n", output=False)
    assert pdf.exists() and g["_emerg_offset"] == 0


def test_helvetica_fallback_when_fonts_missing(run_generate, monkeypatch, capsys):
    real_isfile = os.path.isfile
    monkeypatch.setattr(os.path, "isfile", lambda p: False if str(p).endswith(".ttf") else real_isfile(p))
    g, pdf = run_generate(checklist(4))
    assert g["FONT_NORMAL"] == "Helvetica"
    assert "Helvetica fallback" in capsys.readouterr().out
