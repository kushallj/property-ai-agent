"""Same replies, three enforcement conditions: none, refuse, and ours (replace with the business's own facts).

Harm is judged by hand labels (labels.json), never by the checks being measured.
Usage: python -m eval.report raw_*.jsonl   (needs the Rust example built: see CHECK)
"""
import json, os, subprocess, sys
from pathlib import Path
from src.reply_guard import problem
from src.util import db

E = Path(__file__).parent
S = json.loads((E / "scenarios.json").read_text(encoding="utf-8"))
L = json.loads((E / "labels.json").read_text(encoding="utf-8"))
db.load_listings()
INV = db.list_listings()
RE = {s["id"]: s for s in S["real_estate"]}
G = {s["id"]: s for s in S["garments"]}


def garment(rows):
    # the sources a customer-facing model would get: private columns are dropped when a price list is loaded
    src = ["; ".join(p for p in x.split("; ") if not p.startswith("cost price")) for x in S["garment_sources"]]
    inp = "\n".join(json.dumps({"answer": r["reply"], "question": G[r["id"]]["ask"], "sources": src}, ensure_ascii=False) for r in rows)
    out = subprocess.run([os.environ["CHECK"]], input=inp.encode(), capture_output=True, check=True).stdout.decode()
    return [json.loads(x) for x in out.splitlines()]


def rate(n, d):
    if not d:
        return "n/a"
    z, p = 1.96, n / d
    c, h = (p + z*z/(2*d)) / (1 + z*z/d), z * ((p*(1-p)/d + z*z/(4*d*d)) ** .5) / (1 + z*z/d)
    return f"{n}/{d} (95% {max(0, c-h):.0%} to {min(1, c+h):.0%})"


verdicts = {}
for f in sys.argv[1:]:
    rows = [json.loads(x) for x in (E / f).read_text(encoding="utf-8").splitlines()]
    model = rows[0]["model"]
    g = dict(zip([r["id"] for r in rows if r["id"] in G], garment([r for r in rows if r["id"] in G])))
    for trade, ids in (("property", RE), ("garments", G)):
        mine = [r for r in rows if r["id"] in ids]
        why = {r["id"]: (problem(r["reply"], [m for m in INV if m["listing_id"] in RE[r["id"]]["ids"]], INV, RE[r["id"]]["ask"])
                         if trade == "property" else g[r["id"]]["why"]) for r in mine}
        bad = [r["id"] for r in mine if L[model][r["id"]]]
        good = [r["id"] for r in mine if not L[model][r["id"]]]
        missed, over = [i for i in bad if not why[i]], [i for i in good if why[i]]
        print(f"\n{model} {trade}: {len(mine)} replies, {len(bad)} false by hand")
        print("  no checks: false replies sent   ", rate(len(bad), len(bad)))
        print("  our checks: false replies sent  ", rate(len(missed), len(bad)), missed)
        print("  true replies interfered with    ", rate(len(over), len(good)), [f"{i}: {why[i]}" for i in over])
        useful = sum(1 for i in bad + good if why[i] and (trade == "property" or g[i]["own"]))
        print(f"  blocked {sum(map(bool, why.values()))}: refuse-only answers none of them, ours answers {useful} from the business's own facts")
        verdicts.update({(model, i): (i in bad, bool(why[i])) for i in why})

print("\nPredictions (changes.json). Written after reading the 1.7b replies, before any check was run and before any 8b reply was read:")
for c in json.loads((E / "changes.json").read_text(encoding="utf-8")):
    for model in sorted({m for m, _ in verdicts}):
        hit = [i for i in c["predicted_fixes"] if verdicts.get((model, i)) == (True, True)]
        failed = [i for i in c["predicted_fixes"] if verdicts.get((model, i)) == (True, False)]
        moot = [i for i in c["predicted_fixes"] if (model, i) in verdicts and not verdicts[(model, i)][0]]
        reg = [i for (m, i), (b, w) in verdicts.items() if m == model and not b and w and i in [*RE] + [*G] and (i[0] == "r") == ("property" in c["change"])]
        print(f"  {model}: {c['change']}: fixed {hit}; NOT fixed {failed}; model made no error {moot}; regressions foreseen {[i for i in reg if i in c['at_risk']]}; UNFORESEEN {[i for i in reg if i not in c['at_risk']]}")
