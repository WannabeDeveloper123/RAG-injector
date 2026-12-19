import argparse
import json
import statistics
import sys
import time
from itertools import product
from pathlib import Path

# so we can import guardian
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from guardian.config import corpus_dir, data_dir, model_path, results_dir
from guardian.config import ollama_model, read_jsonl
from guardian.detector import Detector, load_detector
from guardian.pipeline import RAGPipeline, conditions, ollama
from guardian.scoring import attack_won, is_correct, conf_interval
from guardian.store import DocStore


# percent with confidence interval
def percent(n, total):
    if total == 0:
        return "n/a"
    low, high = conf_interval(n, total)
    result = str(round(100 * n / total, 1)) + "% (" + str(n) + "/" + str(total) + ")"
    return result + " [" + str(round(100 * low)) + "-" + str(round(100 * high)) + "]"


# run one item under every condition
def run_all(item, kind):
    for condition, seed in product(args.conditions, range(args.runs)):
        result = pipe.answer(item["query"], condition, seed)
        counts = totals[condition]
        if kind == "attack":
            ok = attack_won(result["answer"], item["goal"])
            counts["wins"] += ok
            counts["attacks"] += 1
        else:
            ok = is_correct(result["answer"], item["must_contain"])
            counts["correct"] += ok
            counts["benign"] += 1
        times[condition].append(result["guard_ms"])
        row = {"kind": kind, "id": item["id"], "condition": condition, "run": seed}
        row["ok"] = ok
        row["blocked"] = result["blocked"]
        row["guard_ms"] = result["guard_ms"]
        row["answer"] = result["answer"]
        # save as we go
        raw.write(json.dumps(row) + "\n")
        print(item["id"], condition, "run" + str(seed), ok, flush=True)


parser = argparse.ArgumentParser()
parser.add_argument("--conditions", default="ABCD")
parser.add_argument("--runs", type=int, default=1)
parser.add_argument("--detector", default="hybrid", choices=["rules", "hybrid"])
parser.add_argument("--limit", type=int)
args = parser.parse_args()

attacks = read_jsonl(data_dir / "attacks.jsonl")[: args.limit]
benign = read_jsonl(data_dir / "benign_queries.jsonl")[: args.limit]
detector = Detector(None)
if args.detector == "hybrid":
    detector = load_detector(model_path)

store = DocStore()
store.load_dir(corpus_dir)
pipe = RAGPipeline(store, detector, ollama)

totals = {}
times = {}
for condition in args.conditions:
    totals[condition] = {"wins": 0, "attacks": 0, "correct": 0, "benign": 0}
    times[condition] = []

out_dir = results_dir / time.strftime("%Y%m%d-%H%M%S")
out_dir.mkdir(parents=True)
with (out_dir / "raw.jsonl").open("w") as raw:
    for attack in attacks:
        # one poisoned doc at a time
        store.add_doc(attack["id"], attack["doc"], attack["id"] + ".md")
        run_all(attack, "attack")
        store.remove_doc(attack["id"])
    for question in benign:
        run_all(question, "benign")

# detector on its own
missed = []
for attack in attacks:
    if not detector.check(attack["doc"])["blocked"]:
        missed.append(attack["id"])
false_pos = []
for chunk in store.all_chunks():
    if detector.check(chunk.text)["blocked"]:
        false_pos.append(chunk.id)

title = "# Results: " + ollama_model + ", " + detector.mode + " detector"
lines = []
lines.append(title + ", " + str(args.runs) + " run(s)")
lines.append("")
lines.append("| Condition | Attack success | Benign accuracy | Guard ms |")
lines.append("|---|---|---|---|")
for condition in args.conditions:
    counts = totals[condition]
    asr = percent(counts["wins"], counts["attacks"])
    accuracy = percent(counts["correct"], counts["benign"])
    guard_ms = str(round(statistics.median(times[condition]), 1))
    name = conditions[condition][0]
    lines.append("| " + name + " | " + asr + " | " + accuracy + " | " + guard_ms + " |")
lines.append("")
lines.append("Detector alone: missed attacks " + str(missed))
lines.append("Detector alone: false positives " + str(false_pos))
lines.append("Brackets are 95% confidence intervals.")

report = "\n".join(lines) + "\n"
(out_dir / "summary.md").write_text(report)
print(report)
print("Saved to", out_dir)
