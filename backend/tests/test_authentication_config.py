from copy import deepcopy

import pytest

from app.authentication_config import validate_authentication_config


@pytest.fixture
def valid_config():
    return {
        "schema_version": "1.0",
        "provider": "oidc",
        "issuer": "https://identity.example.test/",
        "audience": "agentman-api",
        "jwks_uri": "https://identity.example.test/.well-known/jwks.json",
        "algorithms": ["RS256"],
        "tenant_claim": "tenant_id",
        "subject_claim": "sub",
        "leeway_seconds": 0,
        "jwks_timeout_seconds": 5,
    }


def test_valid_oidc_config_is_accepted(valid_config):
    assert validate_authentication_config(valid_config) == []


@pytest.mark.parametrize(
    ("field", "url", "message"),
    [
        ("issuer", "https://user:secret@identity.example.test/", "user information"),
        ("jwks_uri", "https://user@identity.example.test/keys", "user information"),
        ("issuer", "https://identity.example.test/#tenant", "fragment"),
        ("jwks_uri", "https://identity.example.test/keys#fragment", "fragment"),
        ("issuer", "https://identity.example.test/?tenant=one", "query"),
        ("issuer", "https://identity.example.test:99999/", "malformed"),
        ("jwks_uri", "https://", "HTTPS"),
    ],
)
def test_ambiguous_or_unsafe_endpoint_urls_are_rejected(
    valid_config, field, url, message
):
    valid_config[field] = url
    errors = validate_authentication_config(valid_config)
    assert any(field in error and message in error for error in errors)


def test_jwks_query_is_allowed_for_provider_routing(valid_config):
    valid_config["jwks_uri"] += "?tenant=public"
    assert validate_authentication_config(valid_config) == []


@pytest.mark.parametrize(
    "field",
    ["issuer", "jwks_uri"],
)
def test_endpoint_validation_does_not_mutate_input(valid_config, field):
    original = deepcopy(valid_config)
    validate_authentication_config(valid_config)
    assert valid_config == original


def test_non_object_config_returns_schema_error():
    assert validate_authentication_config(["not", "an", "object"])


def test_unknown_configuration_properties_are_rejected(valid_config):
    valid_config["allow_http_fallback"] = True
    assert any(
        "allow_http_fallback" in error
        for error in validate_authentication_config(valid_config)
    )


def test_duplicate_signing_algorithms_are_rejected(valid_config):
    valid_config["algorithms"] = ["RS256", "RS256"]
    assert validate_authentication_config(valid_config)
