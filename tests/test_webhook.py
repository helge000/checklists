"""deploy/webhook.py: signature check and event handling."""

import hashlib
import hmac
import importlib.util
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer

import pytest

from conftest import ROOT


@pytest.fixture
def webhook():
    spec = importlib.util.spec_from_file_location("webhook", ROOT / "deploy" / "webhook.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def serve(webhook, monkeypatch):
    deploys = []
    monkeypatch.setattr(webhook, "_deploy", lambda: deploys.append(1))
    httpd = HTTPServer(("127.0.0.1", 0), webhook.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(method="POST", body=b"", headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}/webhook",
                                     data=body if method == "POST" else None,
                                     headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    yield request, deploys
    httpd.shutdown()
    httpd.server_close()


def sign(secret, body):
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def test_verify(webhook):
    assert webhook._verify(b"", b"x", "")
    assert webhook._verify(b"s", b"x", sign(b"s", b"x"))
    assert not webhook._verify(b"s", b"x", "sha256=bad")
    assert not webhook._verify(b"s", b"x", None)


def test_handler_events(webhook, serve, monkeypatch):
    request, deploys = serve
    monkeypatch.setattr(webhook, "SECRET", b"s3cret")
    assert request("GET") == (200, b"ok")
    assert request(body=b"{}", headers={"X-GitHub-Event": "push"})[0] == 403

    def post(event, body):
        return request(body=body, headers={"X-GitHub-Event": event,
                                           "X-Hub-Signature-256": sign(b"s3cret", body)})

    assert post("ping", b"{}") == (200, b"pong")
    assert post("push", b'{"ref": "refs/heads/main"}') == (200, b"ok")
    assert post("push", b"not json") == (200, b"ok")
    assert post("issues", b"{}") == (200, b"ok")
    for _ in range(50):
        if len(deploys) == 2:
            break
        threading.Event().wait(0.05)
    assert len(deploys) == 2


@pytest.mark.parametrize("exists, rc", [(True, 0), (True, 1), (False, 0)])
def test_deploy(webhook, monkeypatch, tmp_path, exists, rc):
    script = tmp_path / "deploy.sh"
    if exists:
        script.write_text("true\n")
    monkeypatch.setattr(webhook, "DEPLOY_SH", script)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, rc, "out", "err")

    monkeypatch.setattr(webhook.subprocess, "run", fake_run)
    webhook._deploy()
    assert calls[0][0] == ("bash" if exists else "git")
