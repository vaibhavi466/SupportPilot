# The agent is loaded on first access rather than at import time, so that
# `python -m app.mcp_server` starts quickly without pulling in ADK and Gemini.


def __getattr__(name: str):
    if name == "app":
        from .agent import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["app"]
