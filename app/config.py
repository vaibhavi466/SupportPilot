import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "False")  # use the Gemini API key


def _default_injection_keywords() -> list[str]:
    return [
        "ignore instructions",
        "ignore previous",
        "system prompt",
        "jailbreak",
        "override instructions",
    ]


@dataclass
class AgentConfig:
    # gemini-2.5-flash-lite also works if you hit free-tier limits
    model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    pii_redaction_enabled: bool = True
    injection_detection_enabled: bool = True
    # Trained by scripts/train_injection.py. If the file is missing, the keyword
    # list below is used instead.
    injection_model_path: str = str(
        Path(__file__).resolve().parent.parent / "models" / "injection_tfidf.joblib"
    )
    injection_threshold: float = 0.5
    injection_keywords: list[str] = field(default_factory=_default_injection_keywords)
    max_query_length: int = 2000

    # There's no login, so the session is tied to this customer. Billing
    # lookups for any other ID are refused.
    demo_customer_id: str = os.getenv("DEMO_CUSTOMER_ID", "user123")


config = AgentConfig()
