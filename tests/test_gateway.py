import io
import json
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from gateway import models
from gateway.app import make_app
from gateway.auth import Verifier
from gateway.core import Gateway
from gateway.limits import Limits

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEYS = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key()))
GOOD = json.dumps({"template": "support", "input": "Where is my order?"})


def token(key=KEY, algorithm="RS256", **changes):
    claims = {"iss": "issuer", "aud": "me", "sub": "app-1", "exp": time.time() + 60, **changes}
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=algorithm)


def gateway(model=models.echo, limits=None, log=None):
    log = [] if log is None else log
    return Gateway(lambda t: {"sub": "app"} if t == "app" else None,
                   lambda t: {"sub": t} if t else None,
                   limits or Limits(100, 100_000), {"support": "Be helpful."}, model, log.append, b"k" * 16)


def test_valid_token():
    assert Verifier("", "issuer", "me", ["app-1"], KEYS)(token())["sub"] == "app-1"


@pytest.mark.parametrize("bad", [
    "", "junk", token(OTHER), token(exp=time.time() - 5), token(aud="you"), token(iss="x"),
    token(sub="app-2"), token(exp=None), token("s" * 32, "HS256"), token(None, "none"),
])
def test_bad_tokens_are_refused(bad):
    assert Verifier("", "issuer", "me", ["app-1"], KEYS)(bad) is None


@pytest.mark.parametrize("app,user,body,status", [
    ("", "maria", GOOD, 401), ("app", "", GOOD, 401), ("app", "maria", "{", 400),
    ("app", "maria", "[]", 400), ("app", "maria", '{"template": ["x"], "input": "a"}', 400),
    ("app", "maria", '{"template": "mine", "input": "a"}', 400),
    ("app", "maria", json.dumps({"template": "support", "input": "a" * 4001}), 400),
    ("app", "maria", GOOD, 200),
])
def test_requests(app, user, body, status):
    assert gateway().handle(app, user, body)[0] == status


def test_limits_apply_per_user_and_reset():
    now = [0]
    limits = Limits(1, 10_000, lambda: now[0])
    g = gateway(limits=limits)
    assert [g.handle("app", u, GOOD)[0] for u in ("a", "a", "b")] == [200, 429, 200]
    now[0] = 61
    assert g.handle("app", "a", GOOD)[0] == 200


def test_token_budget_uses_actual_cost():
    limits = Limits(100, 1000)
    g = gateway(lambda s, t, m: ("ok", 400), limits)
    assert [g.handle("app", "a", GOOD)[0] for _ in range(2)] == [200, 429]
    assert list(limits.day.values()) == [400]


def test_provider_errors_stay_private():
    def broken(*_):
        raise RuntimeError("secret endpoint detail")
    log = []
    status, answer = gateway(broken, log=log).handle("app", "maria", GOOD)
    assert status == 502 and "secret" not in json.dumps([answer, log])


def test_audit_has_no_prompt_or_user_id():
    log = []
    gateway(log=log).handle("app", "maria", GOOD)
    assert log[0]["status"] == 200 and log[0]["tokens"] > 0
    assert "order" not in json.dumps(log) and "maria" not in json.dumps(log)


@pytest.mark.parametrize("path,method,length,status", [
    ("/health", "GET", None, "200"), ("/", "GET", None, "404"), ("/v1/generate", "GET", None, "404"),
    ("/v1/generate", "POST", "99999", "413"), ("/v1/generate", "POST", "x", "400"),
    ("/v1/generate", "POST", "-1", "413"), ("/v1/generate", "POST", str(len(GOOD)), "200"),
])
def test_endpoint(path, method, length, status):
    seen = []
    list(make_app(gateway())({
        "PATH_INFO": path, "REQUEST_METHOD": method, "CONTENT_LENGTH": length,
        "HTTP_X_FIREBASE_APPCHECK": "app", "HTTP_AUTHORIZATION": "Bearer maria",
        "wsgi.input": io.BytesIO(GOOD.encode())}, lambda s, h: seen.append(s)))
    assert seen[0].startswith(status)


def test_provider_requests(monkeypatch):
    sent = []
    replies = [
        {"choices": [{"message": {"content": "hi"}}], "usage": {"total_tokens": 7}}]
    monkeypatch.setattr(models, "_post", lambda *a: sent.append(a) or replies.pop())
    assert models.azure_openai("https://x.example/", "m", "k")("s", "t", 5) == ("hi", 7)
    assert sent[0][0] == "https://x.example/openai/v1/chat/completions"
