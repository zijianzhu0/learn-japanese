"""Verify the owner's Cloudflare Access identity before dispatching HTTP requests."""
import os
import re


class Access:
    def __init__(self, mode):
        self.local = mode == "local"
        if self.local:
            return
        if mode != "cloudflare":
            raise ValueError("Set ACCESS_MODE to cloudflare or local")
        import jwt

        team = os.environ.get("ACCESS_TEAM", "")
        self.email = os.environ.get("ACCESS_EMAIL", "").strip().casefold()
        self.audience = os.environ.get("ACCESS_AUD", "").strip()
        self.origin = os.environ.get("ACCESS_ORIGIN", "")
        if not (re.fullmatch(r"[a-z0-9-]+", team) and self.email and self.audience
                and re.fullmatch(r"https://[a-z0-9.-]+", self.origin)):
            raise ValueError("Configure ACCESS_TEAM, ACCESS_EMAIL, ACCESS_AUD and ACCESS_ORIGIN")
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.keys = jwt.PyJWKClient(self.issuer + "/cdn-cgi/access/certs", timeout=5)

    def allows(self, headers):
        origin = headers.get("Origin")
        if headers.get("Sec-Fetch-Site") == "cross-site" and headers.get("Sec-Fetch-Mode") != "navigate":
            return False
        if self.local:
            host = headers.get("Host", "")
            return (bool(re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", host))
                    and origin in (None, "http://" + host))
        if origin not in (None, self.origin):
            return False
        import jwt

        tokens = headers.get_all("Cf-Access-Jwt-Assertion", [])
        if len(tokens) != 1 or len(tokens[0]) > 16384:
            return False
        try:
            key = self.keys.get_signing_key_from_jwt(tokens[0])
            claims = jwt.decode(tokens[0], key.key, algorithms=["RS256"],
                                audience=self.audience, issuer=self.issuer,
                                options={"require": ["exp", "iat", "email", "sub"]})
        except (jwt.PyJWTError, ValueError, TypeError, OSError):
            return False
        return str(claims["email"]).casefold() == self.email
