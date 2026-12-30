"""The web endpoint. Settings come from environment variables."""

import json
import os
from pathlib import Path

from . import models
from .auth import Verifier, app_check
from .core import Gateway
from .limits import Limits

MAX_BODY = 32_768


def build(env=os.environ):
    provider = env["MODEL_PROVIDER"]
    if provider == "gemini":
        model = models.gemini(env["GCP_PROJECT"], env["GCP_REGION"], env["MODEL"])
    elif provider == "azure":
        model = models.azure_openai(env["AZURE_OPENAI_ENDPOINT"], env["MODEL"], env["AZURE_OPENAI_KEY"])
    elif provider == "bedrock":
        model = models.bedrock(env["MODEL"], env["AWS_REGION"])
    elif provider == "echo":
        model = models.echo
    else:
        raise ValueError(f"unknown MODEL_PROVIDER: {provider}")
    return Gateway(
        app_check(env["FIREBASE_PROJECT_NUMBER"], env["FIREBASE_APP_IDS"].split(",")),
        Verifier(env["OIDC_JWKS_URL"], env["OIDC_ISSUER"], env["OIDC_AUDIENCE"]),
        Limits(int(env.get("REQUESTS_PER_MINUTE", 10)), int(env.get("TOKENS_PER_DAY", 50_000))),
        json.loads(Path(env.get("TEMPLATES", "examples/templates.json")).read_text(encoding="utf-8")),
        model,
        lambda record: print(json.dumps({"event": "ai_request", **record}), flush=True),
        env["AUDIT_KEY"].encode(),
    )


def make_app(gateway):
    def app(environ, start_response):
        path, method = environ.get("PATH_INFO"), environ.get("REQUEST_METHOD")
        if path == "/health" and method == "GET":
            status, answer = 200, {"ok": True}
        elif path != "/v1/generate" or method != "POST":
            status, answer = 404, {"error": "not found"}
        else:
            status, answer = _generate(environ)
        body = json.dumps(answer).encode()
        reasons = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
                   413: "Content Too Large", 429: "Too Many Requests", 502: "Bad Gateway"}
        start_response(f"{status} {reasons[status]}", [
            ("Content-Type", "application/json"), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")])
        return [body]

    def _generate(environ):
        try:
            size = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return 400, {"error": "bad content length"}
        if not 0 <= size <= MAX_BODY:
            return 413, {"error": "request too large"}
        scheme, _, token = environ.get("HTTP_AUTHORIZATION", "").partition(" ")
        return gateway.handle(
            environ.get("HTTP_X_FIREBASE_APPCHECK", ""),
            token if scheme.lower() == "bearer" else "",
            environ["wsgi.input"].read(size))
    return app


def create():
    return make_app(build())
