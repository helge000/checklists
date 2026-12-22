"""Shared helpers: run generate.py in-process and inspect the PDF it writes."""

import runpy
import sys
from pathlib import Path

import pytest
import yaml
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
GENERATE = ROOT / "generate.py"


@pytest.fixture
def run_generate(tmp_path, monkeypatch):
    """Run generate.py like the CLI does and return (globals, pdf_path).

    ``doc`` is a dict (dumped to YAML) or a raw YAML string.
    """
    def _run(doc, *cli, output=True):
        src = tmp_path / "input.yaml"
        src.write_text(doc if isinstance(doc, str) else yaml.safe_dump(doc), encoding="utf-8")
        pdf = tmp_path / "out.pdf"
        argv = ["generate.py", str(src)] + ([str(pdf)] if output else []) + list(cli)
        monkeypatch.setattr(sys, "argv", argv)
        g = runpy.run_path(str(GENERATE), run_name="__main__")
        return g, (pdf if output else src.with_suffix(".pdf"))
    return _run


def text_positions(pdf_path):
    """Map each text string drawn on page 1 to the list of x positions it appears at."""
    positions = {}

    def visit(text, cm, tm, font_dict, font_size):
        text = text.strip()
        if text:
            positions.setdefault(text, []).append(tm[4] * cm[0] + cm[4])

    PdfReader(str(pdf_path)).pages[0].extract_text(visitor_text=visit)
    return positions


def physical_col(g, x):
    """1-based physical column containing x, using the generator's own geometry."""
    for col in range(1, g["N_COLS"] + 1):
        left = g["col_x"](col)
        if left <= x <= left + g["COL_W"]:
            return col
    raise AssertionError(f"x={x} is outside every column")


def section(title, *items, **extra):
    return {"title": title, "items": list(items) or [{"Item": "CHECK"}], **extra}


def checklist(columns, emergency=1, preflight=0, **meta):
    """A minimal checklist: one titled section per column (EMERG n / PRE n / NORM n)."""
    left = (columns + 1) // 2
    doc = {
        "meta": {"callsign": "D-TEST", "icao_type": "DA40", "columns": columns, **meta},
        "normal": [{"col": c, "sections": [section(f"NORM {c}")]} for c in range(1, left + 1)],
        "emergency": [{"col": c, "sections": [section(f"EMERG {c}")]} for c in range(1, emergency + 1)],
    }
    if preflight:
        doc["preflight"] = [{"col": c, "sections": [section(f"PRE {c}")]} for c in range(1, preflight + 1)]
    return doc


def column_of(g, pdf, title):
    xs = text_positions(pdf)[title]
    return physical_col(g, xs[0])
