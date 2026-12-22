"""server.py: HTTP API around generate.py."""

import subprocess
from pathlib import Path

import pytest
import yaml

import server
from conftest import checklist


@pytest.fixture
def client():
    server.app.config.pop("PUBLIC_DIR", None)
    return server.app.test_client()


def test_generate_returns_pdf(client):
    res = client.post("/generate", data=yaml.safe_dump(checklist(4)),
                      content_type="application/yaml")
    assert res.status_code == 200
    assert res.mimetype == "application/pdf"
    assert res.data.startswith(b"%PDF")


def test_generate_passes_every_query_param(client, monkeypatch):
    seen = {}
    real_run = subprocess.run

    def spy(cmd, **kw):
        seen["cmd"] = cmd
        return real_run(cmd, **kw)

    monkeypatch.setattr(server.subprocess, "run", spy)
    qs = ("fold=9&col_gap=2&outer_margin=10&columns=4&font=arial&monospaced=1"
          "&scale=1.2&line_spacing=1.4&emergency_align=left")
    res = client.post(f"/generate?{qs}", data=yaml.safe_dump(checklist(4)))
    assert res.status_code == 200
    cmd = seen["cmd"]
    for flag, val in [("--fold", "9"), ("--col-gap", "2"), ("--outer-margin", "10"), ("--columns", "4"),
                      ("--font", "arial"), ("--scale", "1.2"), ("--line-spacing", "1.4"),
                      ("--emergency-align", "left")]:
        assert cmd[cmd.index(flag) + 1] == val
    assert "--monospaced" in cmd


def test_generate_empty_body(client):
    res = client.post("/generate", data=b"")
    assert res.status_code == 400


def test_generate_bad_yaml_reports_details(client):
    res = client.post("/generate?emergency_align=middle", data=yaml.safe_dump(checklist(4)))
    assert res.status_code == 500
    assert "invalid choice" in res.get_json()["details"]


def test_generate_without_pdf_output(client, monkeypatch):
    monkeypatch.setattr(server.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    res = client.post("/generate", data=b"meta: {}")
    assert res.status_code == 500
    assert "no PDF" in res.get_json()["error"]


def test_health(client, monkeypatch):
    assert client.get("/health").get_json()["status"] == "ok"
    monkeypatch.setattr(server, "GENERATOR", Path("/nonexistent/generate.py"))
    res = client.get("/health")
    assert res.status_code == 503 and res.get_json()["status"] == "degraded"


def test_list_examples(client):
    items = client.get("/examples").get_json()
    paths = {i["path"]: i["label"] for i in items}
    assert "deadx.yaml" in paths
    assert " — " in paths["deadx.yaml"]   # "CALLSIGN  —  model"


def test_list_examples_labels(client, monkeypatch, tmp_path):
    aircraft = tmp_path / "aircraft"
    aircraft.mkdir()
    (aircraft / "a.yaml").write_text("meta: {callsign: D-AAAA}\n")
    (aircraft / "b.yaml").write_text("meta: {model: Some Model}\n")
    (aircraft / "c.yaml").write_text("meta: {}\n")
    (aircraft / "d.yaml").write_text(": : not yaml [\n")
    monkeypatch.setattr(server, "__file__", str(tmp_path / "server.py"))
    labels = [i["label"] for i in client.get("/examples").get_json()]
    assert labels == ["D-AAAA", "Some Model", "c", "d"]


def test_list_examples_without_dir(client, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "__file__", str(tmp_path / "server.py"))
    assert client.get("/examples").get_json() == []


def test_get_example(client):
    res = client.get("/examples/deadx.yaml")
    assert res.status_code == 200 and b"emergency:" in res.data
    assert client.get("/examples/nope.yaml").status_code == 404
    assert client.get("/examples/../server.py").status_code in (403, 404)


def test_get_example_traversal_forbidden():
    with server.app.test_request_context():
        res = server.get_example("../generate.py")
    assert res[1] == 403


def test_index_and_static(client, tmp_path):
    assert b"Aviation Checklist Generator" in client.get("/").data
    assert client.get("/health").status_code == 200
    assert client.get("/examples-x").status_code == 404
    assert client.get("/missing.js").status_code == 404

    pub = tmp_path / "pub"
    pub.mkdir()
    (pub / "app.js").write_text("ok")
    server.app.config["PUBLIC_DIR"] = pub
    assert client.get("/app.js").data == b"ok"

    server.app.config["PUBLIC_DIR"] = tmp_path / "gone"
    assert client.get("/").status_code == 404
    assert client.get("/app.js").status_code == 404
    server.app.config.pop("PUBLIC_DIR")


def test_static_rejects_api_names(client):
    with server.app.test_request_context():
        res = server.static_files("generate")
    assert res[1] == 404
