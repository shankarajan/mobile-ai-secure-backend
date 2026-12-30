"""Decide whether a request may reach the model."""

import hashlib
import hmac
import json


class Gateway:
    def __init__(self, check_app, check_user, limits, templates, model, audit, audit_key,
                 max_input=4000, max_output=800):
        if len(audit_key) < 16:
            raise ValueError("audit key must be at least 16 bytes")
        self.check_app, self.check_user = check_app, check_user
        self.limits, self.templates, self.model = limits, templates, model
        self.audit, self.audit_key = audit, audit_key
        self.max_input, self.max_output = max_input, max_output

    def handle(self, app_token, user_token, body):
        """Return (HTTP status, response). Every request leaves one audit record."""
        record = {"user": None, "template": None, "tokens": 0}
        status, answer = self._handle(app_token, user_token, body, record)
        self.audit({**record, "status": status, "reason": answer.get("error")})
        return status, answer

    def _handle(self, app_token, user_token, body, record):
        if not self.check_app(app_token):
            return 401, {"error": "app not verified"}
        user = self.check_user(user_token)
        if not user:
            return 401, {"error": "user not verified"}
        record["user"] = hmac.new(self.audit_key, user["sub"].encode(), hashlib.sha256).hexdigest()[:16]

        try:
            request = json.loads(body)
            template, text = request["template"], request["input"]
        except (ValueError, KeyError, TypeError):
            return 400, {"error": "send JSON with template and input"}
        if not isinstance(template, str) or template not in self.templates:
            return 400, {"error": "unknown template"}
        if not isinstance(text, str) or not text.strip() or len(text) > self.max_input:
            return 400, {"error": "input is empty or too long"}
        record["template"] = template

        system = self.templates[template]
        # UTF-8 bytes are a deliberately high estimate of the input tokens.
        worst = len(system.encode()) + len(text.encode()) + self.max_output
        held, reason = self.limits.reserve(user["sub"], worst)
        if not held:
            return 429, {"error": reason}
        try:
            reply, tokens = self.model(system, text, self.max_output)
        except Exception as error:  # the caller must never see provider details
            record["provider_error"] = type(error).__name__
            return 502, {"error": "model unavailable"}
        self.limits.settle(held, tokens)
        record["tokens"] = tokens
        return 200, {"output": reply}
