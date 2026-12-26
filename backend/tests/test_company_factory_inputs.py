from __future__ import annotations

import pytest

from app.company_factory import normalize_department_names
from app.enterprise_context import ContextValidationError


@pytest.mark.parametrize(
    "value",
    [
        None,
        " ",
        "",
        121 * "x",
        64 * "x",
        "---",
        12,
        {"name": "Sales"},
    ],
)
def test_department_names_reject_invalid_values(value):
    with pytest.raises(ContextValidationError):
        normalize_department_names([value])


@pytest.mark.parametrize("value", [None, [], (), "Sales", [None], [1], ["Sales", " "]])
def test_department_collection_requires_one_to_thirty_nonempty_strings(value):
    with pytest.raises(ContextValidationError):
        normalize_department_names(value)


def test_department_names_are_trimmed_and_slugged_without_changing_display_labels():
    assert normalize_department_names(["  Customer Support  ", "R&D"]) == [
        ("customer-support", "Customer Support"),
        ("r-d", "R&D"),
    ]


@pytest.mark.parametrize(
    "values",
    [
        ["Sales", " sales "],
        ["R&D", "R D"],
        ["Finance", "FINANCE"],
    ],
)
def test_department_names_reject_collisions_after_slug_normalization(values):
    with pytest.raises(ContextValidationError, match="unique after normalization"):
        normalize_department_names(values)


def test_department_names_allow_thirty_distinct_entries():
    values = [f"Department {index}" for index in range(30)]
    result = normalize_department_names(values)
    assert len(result) == 30
    assert result[0] == ("department-0", "Department 0")


def test_department_names_reject_more_than_thirty_entries():
    with pytest.raises(ContextValidationError, match="between 1 and 30"):
        normalize_department_names([f"Department {index}" for index in range(31)])


from app.company_factory import normalize_company_name, normalize_industry


@pytest.mark.parametrize(
    "value",
    [None, "", " ", 7, [], {}, 121 * "x", "---", "///", "\\x00"],
)
def test_company_name_rejects_invalid_display_values(value):
    with pytest.raises(ContextValidationError):
        normalize_company_name(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Acme", ("acme", "Acme")),
        ("  Acme Corporation  ", ("acme-corporation", "Acme Corporation")),
        ("R&D Labs", ("r-d-labs", "R&D Labs")),
        ("North America / West", ("north-america-west", "North America / West")),
    ],
)
def test_company_name_preserves_label_and_generates_compatible_slug(value, expected):
    assert normalize_company_name(value) == expected


@pytest.mark.parametrize("value", [None, 1, [], {}, 121 * "x"])
def test_industry_rejects_non_string_and_overlong_values(value):
    with pytest.raises(ContextValidationError):
        normalize_industry(value)


@pytest.mark.parametrize(("value", "expected"), [("", ""), ("  SaaS  ", "SaaS"), ("Finance", "Finance")])
def test_industry_is_trimmed_without_changing_its_case(value, expected):
    assert normalize_industry(value) == expected


from app.company_factory import create_company_hierarchy


@pytest.mark.parametrize("payload", [None, [], (), "company", 1, {"name": "Acme"}])
def test_company_hierarchy_rejects_non_object_or_incomplete_payload_before_context_access(payload):
    with pytest.raises(ContextValidationError):
        create_company_hierarchy(None, "tenant-a", "actor-a", payload)


@pytest.mark.parametrize("tenant_id", [None, "", " ", 1, [], 257 * "t"])
def test_company_hierarchy_rejects_invalid_tenant_identity_before_context_access(tenant_id):
    with pytest.raises(ContextValidationError, match="tenant identity"):
        create_company_hierarchy(None, tenant_id, "actor-a", {"name": "Acme", "departments": ["Sales"]})
