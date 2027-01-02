import pytest

from app.agent_capability_admission import AdmissionError, _require_identity, _require_reason


@pytest.mark.parametrize("value", ["tenant-1", "agent:finance", "v1", "a" * 256])
def test_admission_identity_accepts_bounded_nonempty_strings(value):
    assert _require_identity(value, "test") == value


@pytest.mark.parametrize(
    "value",
    [None, 1, [], {}, "", " ", "\t", "\n", "\r", "x" * 257],
)
def test_admission_identity_rejects_invalid_values(value):
    with pytest.raises(AdmissionError):
        _require_identity(value, "test")


def test_admission_identity_does_not_rewrite_persisted_identifiers():
    value = "company:acme:department:finance"
    assert _require_identity(value, "tenant") == value


@pytest.mark.parametrize("value", ["Reason supplied", "  approved by operator  ", "x" * 512])
def test_revocation_reason_is_trimmed_and_bounded(value):
    assert _require_reason(value) == value.strip()


@pytest.mark.parametrize("value", [None, 1, [], {}, "", "   ", "x" * 513])
def test_revocation_reason_rejects_invalid_values(value):
    with pytest.raises(AdmissionError):
        _require_reason(value)
