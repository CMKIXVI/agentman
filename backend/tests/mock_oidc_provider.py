"""Deterministic in-process OIDC issuer used only by backend integration tests."""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


class MockOIDCError(Exception):
    """A mock authorization or token operation was rejected."""


class MockOIDCProvider:
    def __init__(self) -> None:
        self.issuer = "https://issuer.agentman.test"
        self.audience = "agentman-test-client"
        self.client_id = self.audience
        self.redirect_uri = "https://app.agentman.test/auth/callback"
        self.jwks_uri = f"{self.issuer}/.well-known/jwks.json"
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._codes: dict[str, dict[str, str]] = {}
        self._refresh_tokens: dict[str, dict[str, str]] = {}
        self._revoked: set[str] = set()

    def _sign(self, claims: dict[str, Any]) -> str:
        return jwt.encode(claims, self._private_key, algorithm="RS256", headers={"kid": "agentman-mock-key-1"})

    def resolve(self, token: str) -> Any:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise MockOIDCError("invalid token header") from exc
        if header.get("kid") != "agentman-mock-key-1":
            raise MockOIDCError("unknown signing key")
        return self._private_key.public_key()

    def discovery_document(self) -> dict[str, Any]:
        return {
            "issuer": self.issuer,
            "authorization_endpoint": f"{self.issuer}/authorize",
            "token_endpoint": f"{self.issuer}/token",
            "jwks_uri": self.jwks_uri,
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "code_challenge_methods_supported": ["S256"],
        }

    def jwks_document(self) -> dict[str, Any]:
        key = jwt.algorithms.RSAAlgorithm.to_jwk(self._private_key.public_key(), as_dict=True)
        key.update({"kid": "agentman-mock-key-1", "use": "sig", "alg": "RS256"})
        return {"keys": [key]}

    def authorize(
        self, *, client_id: str, redirect_uri: str, code_challenge: str,
        state: str, nonce: str
    ) -> str:
        if client_id != self.client_id:
            raise MockOIDCError("client_id mismatch")
        if redirect_uri != self.redirect_uri:
            raise MockOIDCError("redirect URI mismatch")
        if not all(isinstance(value, str) and value for value in (code_challenge, state, nonce)):
            raise MockOIDCError("challenge, state and nonce are required")
        code = secrets.token_urlsafe(24)
        self._codes[code] = {"challenge": code_challenge, "nonce": nonce, "used": "false"}
        return code

    @staticmethod
    def validate_callback_state(expected: str, actual: str) -> None:
        if not expected or not secrets.compare_digest(expected, actual):
            raise MockOIDCError("state mismatch")

    def exchange_code(
        self, *, code: str, redirect_uri: str, code_verifier: str, tenant_id: str
    ) -> dict[str, str]:
        record = self._codes.get(code)
        if record is None or record["used"] == "true":
            raise MockOIDCError("invalid or already used authorization code")
        record["used"] = "true"
        if redirect_uri != self.redirect_uri:
            raise MockOIDCError("redirect URI mismatch")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
        if not secrets.compare_digest(challenge, record["challenge"]):
            raise MockOIDCError("PKCE verification failed")
        now = datetime.now(UTC)
        common = {
            "iss": self.issuer, "aud": self.audience, "sub": "mock-user-1",
            "tenant_id": tenant_id, "iat": int(now.timestamp()),
        }
        id_token = self._sign({**common, "exp": int((now + timedelta(minutes=5)).timestamp()), "nonce": record["nonce"]})
        access_token = self._sign({**common, "exp": int((now + timedelta(minutes=5)).timestamp())})
        refresh_token = secrets.token_urlsafe(32)
        self._refresh_tokens[refresh_token] = {"tenant_id": tenant_id, "sub": "mock-user-1"}
        return {"id_token": id_token, "access_token": access_token, "refresh_token": refresh_token}

    def validate_id_token(self, token: str, *, client_id: str, expected_nonce: str) -> dict[str, Any]:
        if client_id != self.client_id:
            raise MockOIDCError("client mismatch")
        claims = jwt.decode(token, self.resolve(token), algorithms=["RS256"], issuer=self.issuer, audience=self.audience)
        if not secrets.compare_digest(str(claims.get("nonce", "")), expected_nonce):
            raise MockOIDCError("nonce mismatch")
        return claims

    def refresh(self, token: str) -> dict[str, str]:
        claims = self._refresh_tokens.pop(token, None)
        if claims is None or token in self._revoked:
            raise MockOIDCError("invalid, expired or revoked refresh token")
        self._revoked.add(token)
        replacement = secrets.token_urlsafe(32)
        self._refresh_tokens[replacement] = claims
        now = datetime.now(UTC)
        access_token = self._sign({
            "iss": self.issuer,
            "aud": self.audience,
            "sub": claims["sub"],
            "tenant_id": claims["tenant_id"],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        })
        return {"access_token": access_token, "refresh_token": replacement}

    def logout(self, token: str) -> None:
        if self._refresh_tokens.pop(token, None) is None:
            raise MockOIDCError("invalid refresh token")
        self._revoked.add(token)
