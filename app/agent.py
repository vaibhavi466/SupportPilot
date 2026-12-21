import datetime
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from google.adk import Context
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.events import RequestInput
from google.adk.models import Gemini
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from google.adk.workflow import START, Workflow, node
from google.genai import types
from mcp import StdioServerParameters
from pydantic import BaseModel, Field

from app import security
from app.config import config

logger = logging.getLogger("supportpilot")

# -----------------------------------------------------------------------------
# MCP Toolset Configuration
# -----------------------------------------------------------------------------


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _mcp_env() -> dict[str, str]:
    """Only PATH and HOME. API keys stay out of the subprocess; the MCP library
    adds the few system variables each OS needs."""
    return {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}


mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            # Same interpreter as the app, started directly: skips `uv run`'s
            # startup and environment check each time the server restarts.
            command=sys.executable,
            args=["-m", "app.mcp_server"],
            cwd=str(PROJECT_ROOT),
            env=_mcp_env(),
        ),
        # ADK's default is 5 s, which slow Windows machines can exceed.
        timeout=30,
    )
)

# -----------------------------------------------------------------------------
# Sub-Agents definitions (mode="chat")
# -----------------------------------------------------------------------------

billing_agent = LlmAgent(
    name="billing_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are a specialized billing support agent. You handle customer inquiries "
        "regarding billing, refunds, payments, invoice requests, and subscription status. "
        "Use the check_billing_status tool to verify customer accounts, and look up "
        "official company refund/cancellation policies with lookup_policy.\n"
        "Answer professionally, clearly, and concisely. Keep answers billing-focused.\n"
        "The signed-in customer's ID is {customer_id?}. You can only look up that "
        "account; if the user asks about a different customer, say you can't share it."
    ),
    tools=[mcp_toolset],
    before_tool_callback=security.guard_billing_lookup,
    mode="chat",
)

technical_agent = LlmAgent(
    name="technical_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are a specialized technical support agent. You handle customer inquiries "
        "regarding software errors, bugs, performance issues, setup instructions, "
        "and integration problems. Use retrieve_system_status to verify server health "
        "and check for outages, and look up warranty policies with lookup_policy.\n"
        "Provide accurate, clear, and structured answers."
    ),
    tools=[mcp_toolset],
    mode="chat",
)

# -----------------------------------------------------------------------------
# Orchestrator Tools & Agent
# -----------------------------------------------------------------------------


def escalate_to_human(reason: str, ctx: Context) -> str:
    """Escalates the ticket to a human support agent for manual review.

    Args:
        reason: The reason why this ticket needs human intervention.
    """
    ctx.state["needs_escalation"] = True
    ctx.state["escalation_reason"] = reason
    return f"Ticket successfully flagged for human review. Reason: {reason}"


orchestrator_agent = LlmAgent(
    name="orchestrator_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are the customer support orchestrator agent. "
        "Your task is to analyze the customer's support request and coordinate its resolution. "
        "You have access to two specialized agents (billing_agent and technical_agent) and an escalation tool.\n\n"
        "Instructions:\n"
        "1. If the request is about billing, refunds, invoices, or subscriptions, delegate to billing_agent.\n"
        "2. If the request is about software bugs, crashes, technical setup, or installation, delegate to technical_agent.\n"
        "3. If the request is too complex, contains conflicting information, or requires manual administrative actions, "
        "use the escalate_to_human tool to flag it for human review.\n"
        "4. If the request is about orders (placing, tracking, changing or cancelling an order), "
        "delivery or shipping, account settings (creating, editing, switching or deleting an account), "
        "newsletters or feedback, answer it directly yourself. Do not delegate these to "
        "billing_agent or technical_agent.\n\n"
        "Otherwise, resolve the ticket directly with a helpful, polite message."
    ),
    tools=[
        AgentTool(billing_agent),
        AgentTool(technical_agent),
        escalate_to_human,
    ],
    mode="chat",
)

# -----------------------------------------------------------------------------
# Workflow Function Nodes
# -----------------------------------------------------------------------------


@node
def security_checkpoint(ctx: Context, node_input: Any):
    """Scrubs PII and checks for prompt injections or spam before routing the request."""
    query = ""
    if isinstance(node_input, dict):
        query = node_input.get("query", "")
    elif isinstance(node_input, str):
        query = node_input
    elif isinstance(node_input, types.Content):
        query = "".join(part.text for part in node_input.parts if part.text is not None)
    elif isinstance(node_input, types.Part):
        query = node_input.text or ""
    elif node_input is not None:
        query = str(node_input)

    result = security.scan(query)
    severity, route = result.severity, result.route
    scrubbed_query = result.scrubbed_query

    audit_log = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
        "event": "security_scan",
        "severity": severity,
        "pii_redacted": result.pii_found,
        "route": route,
        "reason": result.reason,
    }

    if severity in ("WARNING", "CRITICAL"):
        logger.warning(json.dumps(audit_log))
    else:
        logger.info(json.dumps(audit_log))

    # Initialize / save to state
    ctx.state["query"] = scrubbed_query
    ctx.state["security_scan_status"] = route
    ctx.state["needs_escalation"] = False
    ctx.state["escalation_reason"] = ""
    ctx.state.setdefault("customer_id", config.demo_customer_id)
    ctx.route = route

    return scrubbed_query


@node
def rejection_node(ctx: Context):
    """Outputs a standard rejection message for security check failures."""
    status = ctx.state.get("security_scan_status", "SECURITY_EVENT")
    if status == "SECURITY_EVENT":
        message = (
            "Access denied: The request failed our input security validation checks."
        )
    else:
        message = "Request rejected due to a security policy violation."

    return {"status": "rejected", "response": message}


class HumanResolution(BaseModel):
    resolution: str = Field(
        description="The manual resolution or response to the customer support ticket."
    )


def _redact_reply(text: Any) -> Any:
    """Runs outgoing text through the same PII redaction as incoming text."""
    if config.pii_redaction_enabled and isinstance(text, str):
        return security.redact_pii(text)[0]
    return text


@node(rerun_on_resume=True)
async def orchestrator_node(ctx: Context):
    """Orchestrates ticket resolution, handling human-in-the-loop escalation if required."""
    # 1. Check if we are resuming from human approval
    if "human_approval" in ctx.resume_inputs:
        human_input = ctx.resume_inputs["human_approval"]
        resolution = ""
        if isinstance(human_input, dict):
            resolution = human_input.get("resolution", "")
        else:
            resolution = getattr(human_input, "resolution", str(human_input))

        resolution = _redact_reply(resolution)
        ctx.state["human_resolution"] = resolution

        # Log manual resolution decision audit log
        audit_log = {
            "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
            "event": "human_resolution_applied",
            "severity": "INFO",
            "resolution": resolution,
        }
        logger.info(json.dumps(audit_log))

        return {
            "status": "resolved_by_human",
            "response": f"Ticket resolved by human support agent:\n{resolution}",
        }

    # 2. Get the clean query from state
    query = ctx.state.get("query", "")
    if not query:
        return {"status": "error", "response": "No query found in workflow state."}

    # 3. Execute the orchestrator LlmAgent
    response = await ctx.run_node(orchestrator_agent, node_input=query)

    # Extract the last model text response from session events if response is None
    if response is None:
        logger.info(
            "orchestrator_agent returned None response, searching session events."
        )
        for ev in reversed(ctx.session.events):
            if ev.content and ev.content.parts:
                text = "".join(
                    p.text
                    for p in ev.content.parts
                    if p.text is not None and not p.thought
                )
                if text.strip():
                    response = text
                    logger.info(f"Recovered response from event: {response}")
                    break

    # 4. If the orchestrator flagged for escalation
    if ctx.state.get("needs_escalation"):
        reason = ctx.state.get("escalation_reason", "No reason specified.")

        # Log escalation request audit log
        audit_log = {
            "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
            "event": "escalated_to_human",
            "severity": "WARNING",
            "reason": reason,
        }
        logger.warning(json.dumps(audit_log))

        # Suspend workflow and request manual input
        return RequestInput(
            interrupt_id="human_approval",
            message=f"Ticket escalated: {reason}. Please provide resolution text.",
            response_schema=HumanResolution,
            payload={"customer_query": query, "escalation_reason": reason},
        )

    # Otherwise, return the auto-resolution
    return {"status": "auto_resolved", "response": _redact_reply(response)}


# -----------------------------------------------------------------------------
# Workflow Definition
# -----------------------------------------------------------------------------

workflow = Workflow(
    name="supportpilot_workflow",
    edges=[
        (START, security_checkpoint),
        (
            security_checkpoint,
            {"CLEAN": orchestrator_node, "SECURITY_EVENT": rejection_node},
        ),
    ],
)

# -----------------------------------------------------------------------------
# ADK Application
# -----------------------------------------------------------------------------

app = App(
    root_agent=workflow,
    name="app",
)
