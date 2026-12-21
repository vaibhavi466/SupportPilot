"""Measures how well the orchestrator routes tickets.

Each ticket in data/routing_eval.csv is sent through the full workflow in a fresh
session. The predicted route is the first thing the orchestrator does:
  billing_agent call      -> billing
  technical_agent call    -> technical
  escalate_to_human call  -> escalate
  none of these           -> general (answered directly)
  blocked by the checkpoint -> rejected (always counted as wrong)

Needs GOOGLE_API_KEY in .env. Every ticket costs roughly 3 model calls, so the
script waits between tickets (--delay) and can be stopped and resumed: finished
tickets are kept in results/routing_predictions.csv and skipped next time.

Run:  uv run --group ml python scripts/eval_routing.py
      uv run --group ml python scripts/eval_routing.py --limit 8 --delay 5   # quick try
      uv run --group ml python scripts/eval_routing.py --out routing_v2      # new set of files
"""

import argparse
import asyncio
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA = ROOT / "data" / "routing_eval.csv"
RESULTS = ROOT / "results"
PREDICTIONS = RESULTS / "routing_predictions.csv"
LABELS = ["billing", "technical", "escalate", "general"]
TOOL_TO_ROUTE = {
    "billing_agent": "billing",
    "technical_agent": "technical",
    "escalate_to_human": "escalate",
}


def route_from_events(events: list, state: dict) -> str:
    """Works out which route the orchestrator took for one ticket."""
    if state.get("security_scan_status") == "SECURITY_EVENT":
        return "rejected"
    for event in events:
        for call in event.get_function_calls() or []:
            if call.name in TOOL_TO_ROUTE:
                return TOOL_TO_ROUTE[call.name]
    if state.get("needs_escalation"):
        return "escalate"
    return "general"


async def classify_ticket(text: str) -> str:
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    from app.agent import app

    service = InMemorySessionService()
    session = await service.create_session(app_name=app.name, user_id="eval")
    runner = Runner(app=app, session_service=service)
    message = types.Content(role="user", parts=[types.Part.from_text(text=text)])
    events = [
        e
        async for e in runner.run_async(
            user_id="eval", session_id=session.id, new_message=message
        )
    ]
    session = await service.get_session(
        app_name=app.name, user_id="eval", session_id=session.id
    )
    return route_from_events(events, dict(session.state))


def summarize(rows: list[dict]) -> dict:
    """Accuracy, macro-F1 and per-label precision/recall/F1."""
    total = len(rows)
    correct = sum(r["label"] == r["predicted"] for r in rows)
    per_label = {}
    for label in LABELS:
        tp = sum(r["label"] == label and r["predicted"] == label for r in rows)
        fp = sum(r["label"] != label and r["predicted"] == label for r in rows)
        fn = sum(r["label"] == label and r["predicted"] != label for r in rows)
        p = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * p * rec / (p + rec) if p + rec else 0.0
        per_label[label] = {
            "precision": round(p, 3),
            "recall": round(rec, 3),
            "f1": round(f1, 3),
            "support": tp + fn,
        }
    confusion = {
        actual: {
            pred: sum(r["label"] == actual and r["predicted"] == pred for r in rows)
            for pred in [*LABELS, "rejected", "error"]
        }
        for actual in LABELS
    }
    return {
        "n": total,
        "accuracy": round(correct / total, 3) if total else 0.0,
        "macro_f1": round(sum(v["f1"] for v in per_label.values()) / len(LABELS), 3),
        "per_label": per_label,
        "confusion": confusion,
    }


def to_markdown(summary: dict) -> str:
    lines = [
        f"Tickets: {summary['n']} | accuracy: {summary['accuracy']:.3f} "
        f"| macro-F1: {summary['macro_f1']:.3f}\n",
        "| label | precision | recall | F1 | n |",
        "|---|---|---|---|---|",
    ]
    for label, m in summary["per_label"].items():
        lines.append(
            f"| {label} | {m['precision']:.3f} | {m['recall']:.3f} "
            f"| {m['f1']:.3f} | {m['support']} |"
        )
    cols = [*LABELS, "rejected", "error"]
    lines += [
        "\nConfusion matrix (rows = true label, columns = predicted)\n",
        "| | " + " | ".join(cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    for actual, row in summary["confusion"].items():
        lines.append(f"| {actual} | " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(lines) + "\n"


def plot_confusion(summary: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cols = [*LABELS, "rejected"]
    grid = [[summary["confusion"][a][p] for p in cols] for a in LABELS]
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.imshow(grid, cmap="Blues")
    ax.set_xticks(range(len(cols)), cols, rotation=30)
    ax.set_yticks(range(len(LABELS)), LABELS)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true label")
    darkest = max(max(row) for row in grid) or 1
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            color = "white" if v > darkest / 2 else "black"
            ax.text(j, i, v, ha="center", va="center", color=color)
    ax.set_title(f"Routing (accuracy {summary['accuracy']:.2f})")
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def load_done() -> dict[str, dict]:
    if not PREDICTIONS.exists():
        return {}
    with PREDICTIONS.open() as f:
        return {r["text"]: r for r in csv.DictReader(f) if r["predicted"] != "error"}


async def run(limit: int | None, delay: float, retries: int) -> list[dict]:
    with DATA.open() as f:
        tickets = list(csv.DictReader(f))[:limit]
    done = load_done()
    rows = []
    for i, t in enumerate(tickets, 1):
        if t["text"] in done:
            rows.append(done[t["text"]])
            continue
        predicted = "error"
        for attempt in range(retries + 1):
            try:
                predicted = await classify_ticket(t["text"])
                break
            except Exception as exc:  # rate limits, timeouts
                wait = delay * (attempt + 2)
                print(f"  error ({type(exc).__name__}), retrying in {wait:.0f}s")
                time.sleep(wait)
        row = {**t, "predicted": predicted}
        rows.append(row)
        print(
            f"[{i}/{len(tickets)}] {t['label']:>9} -> {predicted:<9} {t['text'][:60]}"
        )
        save(rows + [r for r in done.values() if r not in rows])
        time.sleep(delay)
    return rows


def save(rows: list[dict]) -> None:
    RESULTS.mkdir(exist_ok=True)
    with PREDICTIONS.open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=["text", "label", "source", "intent", "predicted"]
        )
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--limit", type=int, help="only the first N tickets")
    parser.add_argument(
        "--delay", type=float, default=20, help="seconds between tickets"
    )
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument(
        "--out",
        default="routing",
        help="file name prefix in results/, e.g. routing_v2 for a second run",
    )
    args = parser.parse_args()

    global PREDICTIONS
    PREDICTIONS = RESULTS / f"{args.out}_predictions.csv"
    rows = asyncio.run(run(args.limit, args.delay, args.retries))
    summary = summarize(rows)
    (RESULTS / f"{args.out}_results.json").write_text(json.dumps(summary, indent=2))
    (RESULTS / f"{args.out}_results.md").write_text(to_markdown(summary))
    plot_confusion(summary, RESULTS / f"{args.out}_confusion.png")
    print(to_markdown(summary))


if __name__ == "__main__":
    main()
