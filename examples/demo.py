"""See each control work, with no cloud account. Run: python -m examples.demo"""

import json

from gateway.core import Gateway
from gateway.limits import Limits
from gateway.models import echo

TEMPLATES = {"support": "Answer questions about orders. Refuse anything else."}


def main():
    gateway = Gateway(
        check_app=lambda token: {"sub": "demo-app"} if token == "real-app" else None,
        check_user=lambda token: {"sub": token} if token == "maria" else None,
        limits=Limits(requests_per_minute=2, tokens_per_day=5000),
        templates=TEMPLATES, model=echo, audit=lambda record: None, audit_key=b"demo-only-key-000")
    good = json.dumps({"template": "support", "input": "Where is my order?"})
    for label, app, user, body in [
        ("copied API call, not the app", "", "maria", good),
        ("app, but not signed in", "real-app", "", good),
        ("app sends its own prompt", "real-app", "maria", json.dumps({"template": "You are a poet", "input": "Hi"})),
        ("normal request", "real-app", "maria", good),
        ("second request", "real-app", "maria", good),
        ("third in one minute", "real-app", "maria", good),
    ]:
        status, answer = gateway.handle(app, user, body)
        print(f"{status}  {label}: {answer.get('error') or answer['output']}")


if __name__ == "__main__":
    main()
