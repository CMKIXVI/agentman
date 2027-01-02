"""Versioned OIDC authentication configuration validation."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker


_AUTHENTICATION_CONFIG_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version",
        "provider",
        "issuer",
        "audience",
        "jwks_uri",
        "algorithms",
        "tenant_claim",
    ],
    "properties": {
        "schema_version": {"const": "1.0"},
        "provider": {"const": "oidc"},
        "issuer": {"type": "string", "pattern": "^https://", "format": "uri"},
        "audience": {"type": "string", "minLength": 1, "maxLength": 512},
        "jwks_uri": {"type": "string", "pattern": "^https://", "format": "uri"},
        "algorithms": {
            "type": "array",
            "minItems": 1,
            "uniqueItems": True,
            "items": {
                "enum": ["RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"]
            },
        },
        "tenant_claim": {"type": "string", "minLength": 1, "maxLength": 128},
        "subject_claim": {"const": "sub"},
        "leeway_seconds": {"type": "integer", "minimum": 0, "maximum": 60},
        "jwks_timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 15},
    },
}

_VALIDATOR = Draft202012Validator(
    _AUTHENTICATION_CONFIG_SCHEMA,
    format_checker=FormatChecker(),
)


def _endpoint_error(value: Any, *, allow_query: bool) -> str | None:
    """Reject URL components that make OIDC endpoint identity ambiguous."""
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        # Accessing port also detects malformed/out-of-range port syntax.
        _ = parsed.port
    except ValueError:
        return "endpoint URL is malformed"
    if parsed.scheme != "https" or not parsed.hostname:
        return "endpoint URL must use HTTPS and include a hostname"
    if parsed.username is not None or parsed.password is not None:
        return "endpoint URL must not contain user information"
    if parsed.fragment:
        return "endpoint URL must not contain a fragment"
    if not allow_query and parsed.query:
        return "issuer URL must not contain a query"
    return None


def validate_authentication_config(value: Any) -> list[str]:
    """Return deterministic schema errors without mutating the supplied config."""
    errors = sorted(
        _VALIDATOR.iter_errors(value),
        key=lambda error: (tuple(str(part) for part in error.absolute_path), error.message),
    )
    messages = [
        f"{'.'.join(str(part) for part in error.absolute_path) or '$'}: {error.message}"
        for error in errors
    ]
    if isinstance(value, dict):
        for field, allow_query in (("issuer", False), ("jwks_uri", True)):
            problem = _endpoint_error(value.get(field), allow_query=allow_query)
            if problem:
                messages.append(f"{field}: {problem}")
    return sorted(messages)
