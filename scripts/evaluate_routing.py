import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DATASET = ROOT / "tests" / "routing_eval.json"


def evaluate(classify_task) -> dict[str, object]:
    cases = json.loads(DATASET.read_text(encoding="utf-8"))
    labels = ("assistant", "coding")
    confusion = {actual: {predicted: 0 for predicted in labels} for actual in labels}
    for case in cases:
        expected = case["expected"]
        predicted = classify_task(case["prompt"])
        confusion[expected][predicted] += 1

    total = len(cases)
    correct = sum(confusion[label][label] for label in labels)
    return {
        "examples": total,
        "accuracy": correct / total if total else 0,
        "confusion_matrix": confusion,
        "per_class": {
            label: {
                "precision": (
                    confusion[label][label]
                    / sum(confusion[actual][label] for actual in labels)
                    if sum(confusion[actual][label] for actual in labels)
                    else 0
                ),
                "recall": (
                    confusion[label][label] / sum(confusion[label].values())
                    if sum(confusion[label].values())
                    else 0
                ),
            }
            for label in labels
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the rule-based task router")
    parser.add_argument("--min-accuracy", type=float, default=0.90)
    parser.add_argument(
        "--rules-file",
        help="JSON routing rules to score instead of the built-in patterns (same schema as ROUTING_RULES_FILE)",
    )
    args = parser.parse_args()
    if args.rules_file:
        os.environ["ROUTING_RULES_FILE"] = str(Path(args.rules_file).expanduser().resolve())
    from app.routing import classify_task

    result = evaluate(classify_task)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["accuracy"] < args.min_accuracy:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
