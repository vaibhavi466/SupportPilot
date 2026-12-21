from app.mcp_server import (
    check_billing_status,
    lookup_policy,
    mask_email,
    retrieve_system_status,
)


def test_billing_status_for_known_customer():
    out = check_billing_status("user123")
    assert "Enterprise Gold" in out
    assert "Paid" in out
    assert "$199.99" in out


def test_billing_status_masks_email():
    out = check_billing_status("user123")
    assert "user123@example.com" not in out
    assert "u***@example.com" in out


def test_mask_email():
    assert mask_email("jane.doe@example.com") == "j***@example.com"


def test_billing_status_for_overdue_customer():
    assert "Overdue" in check_billing_status("user456")


def test_billing_status_unknown_customer():
    assert "not found" in check_billing_status("nobody")


def test_policy_lookup_is_case_and_space_insensitive():
    assert lookup_policy("  Refund ").startswith("Refund Policy")


def test_policy_lookup_unknown_topic_lists_options():
    out = lookup_policy("shipping")
    assert "No policy found" in out
    for topic in ("refund", "cancellation", "warranty"):
        assert topic in out


def test_system_status_lists_every_service():
    out = retrieve_system_status()
    for service in ("api_gateway", "database", "billing_service", "auth_service"):
        assert service in out
    assert "Degraded" in out
