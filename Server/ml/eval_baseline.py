"""
Server/ml/eval_baseline.py
Évalue un système de compréhension (NLU) sur le jeu de données : intents + entités.

    cd Server
    python -m ml.eval_baseline                          # NLU à règles actuel (lexique chargé depuis la base, LECTURE SEULE)
    python -m ml.eval_baseline --no-db                  # NLU à règles sans lexique (mots-clés + spaCy seulement)
    python -m ml.eval_baseline --split test             # autre découpage (défaut : val)
    python -m ml.eval_baseline --system mon_module:predict   # n'importe quel autre système (voir ci-dessous)

Un système est une fonction  predict(text: str) -> dict  qui renvoie au minimum
    {"intent": "<un intent de ml.labels.INTENTS>", "entity_list": ["aspirine", "warfarine"]}
Ainsi la baseline, spaCy entraîné et CamemBERT passeront par exactement le même script,
sur exactement les mêmes données : la comparaison est équitable.

Rapports écrits dans ml/reports/ : métriques (JSON) et liste des erreurs (JSONL).
Standard library uniquement.
"""

import argparse
import hashlib
import importlib
import json
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from ml.labels import INTENTS

ML_DIR = Path(__file__).parent
DATA_DIR = ML_DIR / "data"
REPORT_DIR = ML_DIR / "reports"


# --------------------------------------------------------------------------- utilitaires

def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.replace("’", "'").replace("-", " ").strip(" ?!.,;:").split())


def prf(tp: int, fp: int, fn: int):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def load_rows(split: str):
    rows = []
    for path in sorted(DATA_DIR.glob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    if split == "all" or row.get("split") == split:
                        rows.append(row)
    return rows


def dataset_hash(rows) -> str:
    h = hashlib.sha256()
    for r in sorted(rows, key=lambda x: x["id"]):
        h.update(f"{r['id']}|{r['text']}|{r['intent']}".encode("utf-8"))
    return h.hexdigest()[:12]


# --------------------------------------------------------------------------- systèmes évalués

def build_rules_system(use_db: bool):
    """NLU à règles actuel. Avec use_db, le lexique est construit depuis la base en LECTURE SEULE."""
    from core.chatbot.NLUProcessor import NLUProcessor
    nlu = NLUProcessor()
    info = {"system": "rules", "lexicon_from_db": use_db}
    ctx = None
    if use_db:
        from app import create_app
        app = create_app()
        ctx = app.app_context()
        ctx.push()
        nlu.load_products_from_db()
        info["lexicon_terms"] = len(nlu.lexicon) if nlu.lexicon else 0
    else:
        nlu._lexicon_tried = True  # empêche le chargement paresseux depuis la base
    return nlu.analyze, info, ctx


def build_custom_system(spec: str):
    module_name, func_name = spec.split(":")
    module = importlib.import_module(module_name)
    return getattr(module, func_name), {"system": spec}, None


# --------------------------------------------------------------------------- évaluation

def evaluate(predict, rows):
    preds, latencies = [], []
    for row in rows:
        t0 = time.perf_counter()
        try:
            out = predict(row["text"]) or {}
        except Exception as exc:  # une exception compte comme une erreur, pas comme un arrêt
            out = {"intent": "__exception__", "entity_list": [], "error": repr(exc)}
        latencies.append((time.perf_counter() - t0) * 1000)
        preds.append(out)

    # Intents
    tp, fp, fn = Counter(), Counter(), Counter()
    confusion = Counter()
    correct = 0
    for row, out in zip(rows, preds):
        gold, pred = row["intent"], out.get("intent", "__missing__")
        confusion[(gold, pred)] += 1
        if gold == pred:
            tp[gold] += 1
            correct += 1
        else:
            fn[gold] += 1
            fp[pred] += 1

    per_intent = {}
    for intent in INTENTS:
        support = tp[intent] + fn[intent]
        if support == 0 and fp[intent] == 0:
            continue
        p, r, f = prf(tp[intent], fp[intent], fn[intent])
        per_intent[intent] = {"precision": p, "recall": r, "f1": f, "support": support}
    gold_intents = [i for i, v in per_intent.items() if v["support"] > 0]
    macro_f1 = sum(per_intent[i]["f1"] for i in gold_intents) / len(gold_intents) if gold_intents else 0.0

    # Entités : comparaison d'ensembles après normalisation.
    #   exacte  : "doliprane" == "doliprane"
    #   tolérante : l'entité attendue est contenue dans l'entité prédite ("Doliprane 1000 Mg" accepté)
    ex = {"tp": 0, "fp": 0, "fn": 0}
    rx = {"tp": 0, "fp": 0, "fn": 0}
    for row, out in zip(rows, preds):
        gold = {norm(e["text"]) for e in row["entities"]}
        pred = {norm(e) for e in out.get("entity_list", []) if e}
        ex["tp"] += len(gold & pred)
        ex["fp"] += len(pred - gold)
        ex["fn"] += len(gold - pred)
        matched_gold, matched_pred = set(), set()
        for g in gold:
            for p in pred:
                if g == p or g in p.split() or f" {g} " in f" {p} ":
                    matched_gold.add(g)
                    matched_pred.add(p)
        rx["tp"] += len(matched_gold)
        rx["fp"] += len(pred - matched_pred)
        rx["fn"] += len(gold - matched_gold)
    ent_exact = prf(**ex)
    ent_relaxed = prf(**rx)

    errors = []
    for row, out in zip(rows, preds):
        gold_e = sorted(norm(e["text"]) for e in row["entities"])
        pred_e = sorted(norm(e) for e in out.get("entity_list", []) if e)
        intent_ok = row["intent"] == out.get("intent")
        if not intent_ok or gold_e != pred_e:
            errors.append({
                "id": row["id"], "text": row["text"], "notes": row.get("notes", ""),
                "gold_intent": row["intent"], "pred_intent": out.get("intent"),
                "confidence": out.get("confidence"),
                "gold_entities": gold_e, "pred_entities": pred_e,
                "intent_ok": intent_ok,
            })

    lat = sorted(latencies)
    return {
        "n": len(rows),
        "intent_accuracy": correct / len(rows) if rows else 0.0,
        "intent_macro_f1": macro_f1,
        "per_intent": per_intent,
        "entities_exact": dict(zip(("precision", "recall", "f1"), ent_exact)),
        "entities_relaxed": dict(zip(("precision", "recall", "f1"), ent_relaxed)),
        "latency_ms": {"median": lat[len(lat) // 2] if lat else 0.0, "p95": lat[int(len(lat) * 0.95) - 1] if lat else 0.0},
    }, errors, confusion


def print_report(metrics, errors, confusion, meta):
    print(f"\n=== Évaluation : {meta['system']} | split={meta['split']} | {metrics['n']} exemples "
          f"| jeu de données {meta['dataset_hash']} ===")
    if "lexicon_terms" in meta:
        print(f"(lexique médicaments chargé : {meta['lexicon_terms']} termes)")
    print(f"\nIntents : exactitude {metrics['intent_accuracy']:.1%} | F1 macro {metrics['intent_macro_f1']:.3f}")
    print(f"\n{'intent':<24}{'préc.':>8}{'rappel':>8}{'F1':>8}{'n':>6}")
    for intent, v in metrics["per_intent"].items():
        print(f"{intent:<24}{v['precision']:>8.2f}{v['recall']:>8.2f}{v['f1']:>8.2f}{v['support']:>6}")
    e1, e2 = metrics["entities_exact"], metrics["entities_relaxed"]
    print(f"\nEntités (exacte)    : P {e1['precision']:.2f} | R {e1['recall']:.2f} | F1 {e1['f1']:.2f}")
    print(f"Entités (tolérante) : P {e2['precision']:.2f} | R {e2['recall']:.2f} | F1 {e2['f1']:.2f}")
    print(f"Latence : médiane {metrics['latency_ms']['median']:.1f} ms | p95 {metrics['latency_ms']['p95']:.1f} ms")

    confusions = [(g, p, c) for (g, p), c in confusion.items() if g != p]
    if confusions:
        print("\nPrincipales confusions (attendu -> prédit) :")
        for g, p, c in sorted(confusions, key=lambda x: -x[2])[:10]:
            print(f"  {g:<22} -> {p:<22} x{c}")
    bad = [e for e in errors if not e["intent_ok"]]
    print(f"\n{len(bad)} erreur(s) d'intent, {len(errors) - len(bad)} erreur(s) d'entités seulement.")
    for e in bad[:8]:
        print(f"  « {e['text']} » : attendu {e['gold_intent']}, prédit {e['pred_intent']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="val", choices=["train", "val", "test", "all"])
    ap.add_argument("--no-db", action="store_true", help="NLU à règles sans lexique issu de la base")
    ap.add_argument("--system", help="module:fonction d'un autre système à évaluer")
    ap.add_argument("--name", help="nom du rapport (défaut : déduit du système)")
    args = ap.parse_args()

    rows = load_rows(args.split)
    if not rows:
        print(f"Aucun exemple pour split={args.split} dans {DATA_DIR}")
        return 1

    ctx = None
    if args.system:
        predict, meta, ctx = build_custom_system(args.system)
    else:
        predict, meta, ctx = build_rules_system(use_db=not args.no_db)
    try:
        metrics, errors, confusion = evaluate(predict, rows)
    finally:
        if ctx is not None:
            ctx.pop()

    meta.update({"split": args.split, "dataset_hash": dataset_hash(rows)})
    print_report(metrics, errors, confusion, meta)

    REPORT_DIR.mkdir(exist_ok=True)
    name = args.name or (meta["system"].replace(":", "_") + ("_nodb" if args.no_db else ""))
    stamp = f"{name}_{args.split}"
    (REPORT_DIR / f"{stamp}_metrics.json").write_text(
        json.dumps({"meta": meta, "metrics": metrics}, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(REPORT_DIR / f"{stamp}_errors.jsonl", "w", encoding="utf-8") as f:
        for e in errors:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"\nRapports : ml/reports/{stamp}_metrics.json et ml/reports/{stamp}_errors.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())