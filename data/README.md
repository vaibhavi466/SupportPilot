# Data

Everything here is built by `scripts/build_datasets.py` (seed 42). Raw downloads go to `data/raw/`, which is not committed.

| File | Rows | What it is |
|---|---|---|
| `injection_train.csv` | 2,419 | Training data for the injection detector (`text, label, source`) |
| `injection_test.csv` | 598 | Held-out test data; no text overlaps with training |
| `routing_eval.csv` | 100 | 25 tickets per route for `scripts/eval_routing.py` (`text, label, source, intent`) |
| `handwritten.csv` | 57 | Hand-written test cases: injections, routing tickets, PII examples |
| `handwritten_train.csv` | 40 | Hand-written support-style injections and look-alikes, used **only** for training |

## Sources

| Source | Used for | License |
|---|---|---|
| [Bitext customer support dataset](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) | Normal support messages (injection label 0) and routing tickets | CDLA-Sharing-1.0 |
| [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) | Injection and normal prompts, English and German; official train/test split kept | Apache-2.0 |
| [jackhhao/jailbreak-classification](https://huggingface.co/datasets/jackhhao/jailbreak-classification) | Jailbreak prompts and benign role-play prompts; official balanced split kept | Apache-2.0 |
| Hand-written (this repo) | Support-bot attacks, tricky non-attacks, technical and escalation tickets, Indian PII formats | MIT |

Rows that come from Bitext keep its CDLA-Sharing-1.0 license; the code in this repo is MIT.

## How the sets are built

- **Injection set:** deepset and jailbreak keep their own train/test splits. 1,000 Bitext messages without `{{placeholders}}` are added as normal traffic (800 train / 200 test). Hand-written test cases go only into the test set, and `handwritten_train.csv` only into training.
- **Routing set:** Bitext intents are mapped to routes (see `ROUTE_MAP` in the script) and sampled evenly across intents. Bitext has few technical or escalation tickets, so those labels are topped up with hand-written tickets (15 technical, 10 escalate).
