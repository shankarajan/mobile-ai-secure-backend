"""Verify signed tokens. Used for both the app (App Check) and the user (OIDC)."""

import jwt


class Verifier:
    def __init__(self, jwks_url, issuer, audience, subjects=None, keys=None):
        self.issuer, self.audience = issuer, audience
        self.subjects = set(subjects) if subjects is not None else None
        self.keys = keys or jwt.PyJWKClient(jwks_url)

    def __call__(self, token):
        """Return the claims, or None if anything about the token is wrong."""
        if not token:
            return None
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=["RS256"], audience=self.audience, issuer=self.issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError:
            return None
        if self.subjects is not None and claims["sub"] not in self.subjects:
            return None
        return claims


def app_check(project_number, app_ids):
    """Firebase App Check: proves the request came from your real app."""
    return Verifier(
        "https://firebaseappcheck.googleapis.com/v1/jwks",
        f"https://firebaseappcheck.googleapis.com/{project_number}",
        f"projects/{project_number}",
        subjects=app_ids,
    )
