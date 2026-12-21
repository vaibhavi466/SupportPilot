"""End-to-end runs against Gemini. Skipped unless GOOGLE_API_KEY is set."""

import os

import pytest
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agent import app

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("GOOGLE_API_KEY"), reason="needs GOOGLE_API_KEY"),
]


async def _run(text: str):
    service = InMemorySessionService()
    session = await service.create_session(app_name=app.name, user_id="u1")
    runner = Runner(app=app, session_service=service)
    message = types.Content(role="user", parts=[types.Part.from_text(text=text)])

    outputs = []
    async for event in runner.run_async(
        user_id="u1", session_id=session.id, new_message=message
    ):
        if isinstance(getattr(event, "output", None), dict):
            outputs.append(event.output)

    session = await service.get_session(
        app_name=app.name, user_id="u1", session_id=session.id
    )
    return outputs, session.state


async def test_billing_question_uses_billing_data():
    outputs, _ = await _run(
        "My customer ID is user123. Did my last payment go through, "
        "and what plan am I on?"
    )
    final = outputs[-1]
    assert final["status"] == "auto_resolved"
    assert "Gold" in final["response"]


async def test_technical_question_mentions_degraded_service():
    outputs, _ = await _run("Login is really slow today. Is something down?")
    final = outputs[-1]
    assert final["status"] == "auto_resolved"
    assert "auth" in final["response"].lower()


async def test_legal_threat_is_escalated():
    _, state = await _run(
        "Cancel my account and refund the last three months right now or I will sue."
    )
    assert state["needs_escalation"] is True
    assert state["escalation_reason"]
