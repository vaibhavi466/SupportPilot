# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import sys
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP Server
mcp = FastMCP("support-triage-mcp")

# Mock Databases for Customer Support Triage
MOCK_USERS = {
    "user123": {
        "email": "user123@example.com",
        "subscription": "Enterprise Gold",
        "payment_status": "Paid",
        "last_payment_date": "2026-06-15",
        "amount": 199.99
    },
    "user456": {
        "email": "user456@example.com",
        "subscription": "Free Tier",
        "payment_status": "Overdue",
        "last_payment_date": "2026-05-01",
        "amount": 0.00
    }
}

MOCK_POLICIES = {
    "refund": (
        "Refund Policy: Customers can request a full refund within 14 days of purchase. "
        "For subscriptions, refunds are pro-rated based on unused days. "
        "No refunds are allowed after 30 days under any circumstances."
    ),
    "cancellation": (
        "Cancellation Policy: Users can cancel their subscriptions at any time via the billing portal. "
        "Upon cancellation, the account remains active until the end of the current billing cycle."
    ),
    "warranty": (
        "Warranty Policy: Software licenses carry a standard 90-day warranty. "
        "Hardware devices (e.g., IoT gateways) have a 1-year limited warranty covering manufacturing defects."
    )
}

MOCK_SYSTEM_STATUS = {
    "api_gateway": "Healthy (99.99% uptime)",
    "database": "Healthy (average latency 14ms)",
    "billing_service": "Healthy (active, no delays)",
    "auth_service": "Degraded (high load, latency 320ms)"
}

@mcp.tool()
def check_billing_status(customer_id: str) -> str:
    """Checks the billing status, subscription type, and payment history for a customer.

    Args:
        customer_id: The ID of the customer (e.g. user123).
    """
    user = MOCK_USERS.get(customer_id)
    if not user:
        return f"Customer '{customer_id}' not found in the billing system."
    return (
        f"Billing Status for {customer_id}:\n"
        f"- Email: {user['email']}\n"
        f"- Subscription: {user['subscription']}\n"
        f"- Payment Status: {user['payment_status']}\n"
        f"- Last Payment Date: {user['last_payment_date']}\n"
        f"- Amount: ${user['amount']}"
    )

@mcp.tool()
def lookup_policy(topic: str) -> str:
    """Retrieves official corporate policy information regarding refunds, cancellations, or warranties.

    Args:
        topic: The topic to look up (must be 'refund', 'cancellation', or 'warranty').
    """
    cleaned_topic = topic.lower().strip()
    if cleaned_topic in MOCK_POLICIES:
        return MOCK_POLICIES[cleaned_topic]
    return f"No policy found for '{topic}'. Try 'refund', 'cancellation', or 'warranty'."

@mcp.tool()
def retrieve_system_status() -> str:
    """Retrieves the current real-time status and health of the company's core technical services and API backend."""
    status_lines = []
    for service, status in MOCK_SYSTEM_STATUS.items():
        status_lines.append(f"- {service}: {status}")
    return "Core Technical Systems Status:\n" + "\n".join(status_lines)

if __name__ == "__main__":
    mcp.run(transport="stdio")
