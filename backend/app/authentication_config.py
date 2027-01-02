"""Versioned OIDC authentication configuration validation."""

from __future__ import annotations

from typing import Any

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


def validate_authentication_config(value: Any) -> list[str]:
    """Return deterministic schema errors without mutating the supplied config."""
    errors = sorted(
        _VALIDATOR.iter_errors(value),
        key=lambda error: (tuple(str(part) for part in error.absolute_path), error.message),
    )
    return [
        f"{'.'.join(str(part) for part in error.absolute_path) or '$'}: {error.message}"
        for error in errors
    ]
