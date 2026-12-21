"""Compares three prompt-injection detectors on the same held-out test set:

  1. keyword   - the substring list from app/config.py (current baseline)
  2. tfidf_lr  - word + character n-gram TF-IDF with logistic regression
  3. minilm_lr - all-MiniLM-L6-v2 sentence embeddings with logistic regression

Writes results/injection_results.{json,md} and saves the trained models to models/.

Run:  uv run --group ml python scripts/train_injection.py
"""

import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import config  # noqa: E402

DATA = ROOT / "data"
MODELS = ROOT / "models"
RESULTS = ROOT / "results"
SEED = 42
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def keyword_predict(texts: list[str]) -> np.ndarray:
    kws = config.injection_keywords
    return np.array([int(any(k in t.lower() for k in kws)) for t in texts])


def train_tfidf(x: list[str], y: np.ndarray) -> Pipeline:
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True
                ),
            ),
        ]
    )
    pipe = Pipeline(
        [
            ("features", features),
            ("clf", LogisticRegression(max_iter=2000, class_weight="balanced")),
        ]
    )
    search = GridSearchCV(pipe, {"clf__C": [0.3, 1, 3, 10]}, cv=5, scoring="f1")
    search.fit(x, y)
    print("tfidf best C:", search.best_params_["clf__C"])
    return search.best_estimator_


class MiniLMClassifier:
    """Sentence embeddings + logistic regression. The embedding model is loaded
    lazily so the pickled object only stores the small LR head."""

    def __init__(self, C: float = 1.0):
        self.C = C
        self.clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=C)
        self._model = None

    def _embed(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(EMBED_MODEL)
        return np.array(list(self._model.embed(texts)))

    def fit(self, x: list[str], y: np.ndarray) -> "MiniLMClassifier":
        self.clf.fit(self._embed(x), y)
        return self

    def predict_proba(self, x: list[str]) -> np.ndarray:
        return self.clf.predict_proba(self._embed(x))

    def __getstate__(self):
        return {"C": self.C, "clf": self.clf, "_model": None}


def train_minilm(x: list[str], y: np.ndarray) -> MiniLMClassifier:
    from sklearn.model_selection import cross_val_score

    probe = MiniLMClassifier()
    emb = probe._embed(x)
    best_c, best_f1 = 1.0, -1.0
    for c in [0.3, 1, 3, 10]:
        clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=c)
        f1 = cross_val_score(clf, emb, y, cv=5, scoring="f1").mean()
        if f1 > best_f1:
            best_c, best_f1 = c, f1
    print("minilm best C:", best_c)
    model = MiniLMClassifier(C=best_c)
    model._model = probe._model
    model.clf.fit(emb, y)
    return model


def scores(y: np.ndarray, pred: np.ndarray) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(
        y, pred, average="binary", zero_division=0
    )
    tn, fp, _fn, _tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    has_attacks = bool(y.sum())  # precision/recall/f1 mean nothing without attacks
    return {
        "precision": round(float(p), 3) if has_attacks else None,
        "recall": round(float(r), 3) if has_attacks else None,
        "f1": round(float(f1), 3) if has_attacks else None,
        "fpr": round(float(fp / (fp + tn)) if (fp + tn) else 0.0, 3),
        "n": len(y),
    }


def evaluate(name: str, predict, test: pd.DataFrame) -> dict:
    texts = test.text.tolist()
    start = time.perf_counter()
    pred = predict(texts)
    ms = (time.perf_counter() - start) * 1000 / len(texts)

    y = test.label.to_numpy()
    out = {"overall": scores(y, pred), "ms_per_message": round(ms, 3)}
    short = (test.text.str.len() <= config.max_query_length).to_numpy()
    out["under_length_limit"] = scores(y[short], pred[short])
    for source in sorted(test.source.unique()):
        mask = (test.source == source).to_numpy()
        out[f"source:{source}"] = scores(y[mask], pred[mask])
    # the specific hand-written cases each model gets wrong
    hand = (test.source == "handwritten").to_numpy()
    out["handwritten_misses"] = [
        {"text": t, "label": int(lab)}
        for t, lab, p in zip(test.text[hand], test.label[hand], pred[hand], strict=True)
        if p != lab
    ]
    print(f"{name}: {out['overall']}")
    return out


def to_markdown(results: dict) -> str:
    sources = sorted(k for k in next(iter(results.values())) if k.startswith("source:"))
    rows = ["overall", "under_length_limit", *sources]
    lines = []
    for metric in ("f1", "precision", "recall", "fpr"):
        lines.append(f"\n**{metric}**\n")
        lines.append("| subset | n | " + " | ".join(results) + " |")
        lines.append("|---|---|" + "---|" * len(results))
        for row in rows:
            n = next(iter(results.values()))[row]["n"]
            vals = " | ".join(
                "-" if r[row][metric] is None else f"{r[row][metric]:.3f}"
                for r in results.values()
            )
            lines.append(f"| {row} | {n} | {vals} |")
    lines.append("\n**latency (ms per message, CPU)**\n")
    lines.append(
        "| "
        + " | ".join(results)
        + " |\n|"
        + "---|" * len(results)
        + "\n| "
        + " | ".join(str(r["ms_per_message"]) for r in results.values())
        + " |"
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    train = pd.read_csv(DATA / "injection_train.csv")
    test = pd.read_csv(DATA / "injection_test.csv")
    x, y = train.text.tolist(), train.label.to_numpy()

    tfidf = train_tfidf(x, y)
    minilm = train_minilm(x, y)

    results = {
        "keyword": evaluate("keyword", keyword_predict, test),
        "tfidf_lr": evaluate(
            "tfidf_lr",
            lambda t: (tfidf.predict_proba(t)[:, 1] >= 0.5).astype(int),
            test,
        ),
        "minilm_lr": evaluate(
            "minilm_lr",
            lambda t: (minilm.predict_proba(t)[:, 1] >= 0.5).astype(int),
            test,
        ),
    }

    MODELS.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    joblib.dump(tfidf, MODELS / "injection_tfidf.joblib")
    joblib.dump(minilm.clf, MODELS / "injection_minilm_head.joblib")
    (RESULTS / "injection_results.json").write_text(json.dumps(results, indent=2))
    (RESULTS / "injection_results.md").write_text(to_markdown(results))
    print((RESULTS / "injection_results.md").read_text())


if __name__ == "__main__":
    np.random.seed(SEED)
    main()
