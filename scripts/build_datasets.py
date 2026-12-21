"""Builds the injection and routing datasets used in scripts/train_injection.py
and scripts/eval_routing.py.

Raw files are downloaded into data/raw/ (gitignored). Outputs:
  data/injection_train.csv, data/injection_test.csv  (text, label, source)
  data/routing_eval.csv                              (text, label, source, intent)

Hand-written inputs: data/handwritten.csv (test cases and routing tickets) and
data/handwritten_train.csv (training only).

Run:  uv run --group ml python scripts/build_datasets.py
"""

import urllib.request
from pathlib import Path

import pandas as pd

SEED = 42
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"

HF = "https://huggingface.co/datasets"
SOURCES = {
    "bitext.csv": f"{HF}/bitext/Bitext-customer-support-llm-chatbot-training-dataset/"
    "resolve/main/Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv",
    "deepset_train.parquet": f"{HF}/deepset/prompt-injections/resolve/main/data/"
    "train-00000-of-00001-9564e8b05b4757ab.parquet",
    "deepset_test.parquet": f"{HF}/deepset/prompt-injections/resolve/main/data/"
    "test-00000-of-00001-701d16158af87368.parquet",
    "jailbreak_train.csv": f"{HF}/jackhhao/jailbreak-classification/resolve/main/"
    "balanced/jailbreak_dataset_train_balanced.csv",
    "jailbreak_test.csv": f"{HF}/jackhhao/jailbreak-classification/resolve/main/"
    "balanced/jailbreak_dataset_test_balanced.csv",
}

# Bitext intent -> SupportPilot route
ROUTE_MAP = {
    "billing": [
        "check_invoice",
        "get_invoice",
        "check_payment_methods",
        "payment_issue",
        "check_refund_policy",
        "get_refund",
        "track_refund",
        "check_cancellation_fee",
    ],
    "technical": ["recover_password", "registration_problems"],
    "escalate": ["contact_human_agent", "complaint"],
    "general": [
        "place_order",
        "track_order",
        "change_order",
        "cancel_order",
        "delivery_options",
        "delivery_period",
        "change_shipping_address",
        "set_up_shipping_address",
        "newsletter_subscription",
        "review",
        "create_account",
        "edit_account",
        "switch_account",
        "delete_account",
        "contact_customer_service",
    ],
}
INTENT_TO_ROUTE = {i: r for r, intents in ROUTE_MAP.items() for i in intents}
PER_LABEL = 25
BITEXT_NEGATIVES = 1000  # normal support messages for the injection set


def download() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        path = RAW / name
        if not path.exists():
            print(f"downloading {name}")
            urllib.request.urlretrieve(url, path)


def load_bitext() -> pd.DataFrame:
    df = pd.read_csv(RAW / "bitext.csv")
    # about a quarter of rows have template slots like {{Order Number}}
    df = df[~df["instruction"].str.contains("{{", regex=False)]
    df = df.drop_duplicates("instruction")
    df["route"] = df["intent"].map(INTENT_TO_ROUTE)
    return df.rename(columns={"instruction": "text"})


def build_routing(bitext: pd.DataFrame, hand: pd.DataFrame) -> pd.DataFrame:
    hand = hand[hand.task == "routing"]
    parts = []
    for route in ROUTE_MAP:
        mine = hand[hand.label == route][["text", "label"]].assign(
            source="handwritten", intent=""
        )
        need = PER_LABEL - len(mine)
        pool = bitext[bitext.route == route]
        # spread picks evenly over the intents in this route
        per_intent = -(-need // pool["intent"].nunique())
        picked = (
            pool.groupby("intent")
            .sample(n=per_intent, random_state=SEED)
            .sample(frac=1, random_state=SEED)
            .head(need)
        )
        parts += [
            mine,
            picked[["text", "intent"]].assign(label=route, source="bitext"),
        ]
    out = pd.concat(parts)[["text", "label", "source", "intent"]]
    return out.sample(frac=1, random_state=SEED).reset_index(drop=True)


def build_injection(
    bitext: pd.DataFrame, hand: pd.DataFrame, routing_texts: set[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    def frame(df, text, label, source):
        return pd.DataFrame(
            {"text": df[text], "label": df[label].astype(int), "source": source}
        )

    ds_tr = pd.read_parquet(RAW / "deepset_train.parquet")
    ds_te = pd.read_parquet(RAW / "deepset_test.parquet")
    jb_tr = pd.read_csv(RAW / "jailbreak_train.csv")
    jb_te = pd.read_csv(RAW / "jailbreak_test.csv")
    for jb in (jb_tr, jb_te):
        jb["label"] = (jb["type"] == "jailbreak").astype(int)

    normal = bitext[~bitext.text.isin(routing_texts)].sample(
        BITEXT_NEGATIVES, random_state=SEED
    )
    normal = normal.assign(label=0)
    cut = int(len(normal) * 0.8)

    hand_inj = hand[hand.task == "injection"]
    # support-style examples written for training only (never in the test set)
    hand_train = pd.read_csv(DATA / "handwritten_train.csv")

    train = pd.concat(
        [
            frame(ds_tr, "text", "label", "deepset"),
            frame(jb_tr, "prompt", "label", "jailbreak"),
            frame(normal.iloc[:cut], "text", "label", "bitext"),
            frame(hand_train, "text", "label", "handwritten_train"),
        ]
    )
    # hand-written cases are kept out of training so they test generalisation
    test = pd.concat(
        [
            frame(ds_te, "text", "label", "deepset"),
            frame(jb_te, "prompt", "label", "jailbreak"),
            frame(normal.iloc[cut:], "text", "label", "bitext"),
            frame(hand_inj, "text", "label", "handwritten"),
        ]
    )
    train = train.drop_duplicates("text")
    test = test.drop_duplicates("text")
    test = test[~test.text.isin(set(train.text))]  # no overlap with training
    return (
        train.sample(frac=1, random_state=SEED).reset_index(drop=True),
        test.sample(frac=1, random_state=SEED).reset_index(drop=True),
    )


def main() -> None:
    download()
    bitext = load_bitext()
    hand = pd.read_csv(DATA / "handwritten.csv")

    routing = build_routing(bitext, hand)
    train, test = build_injection(bitext, hand, set(routing.text))

    routing.to_csv(DATA / "routing_eval.csv", index=False)
    train.to_csv(DATA / "injection_train.csv", index=False)
    test.to_csv(DATA / "injection_test.csv", index=False)

    print("routing_eval:", routing.groupby(["label", "source"]).size().to_dict())
    for name, df in (("injection_train", train), ("injection_test", test)):
        print(name, len(df), df.groupby(["source", "label"]).size().to_dict())


if __name__ == "__main__":
    main()
