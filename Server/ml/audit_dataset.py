"""
Server/ml/audit_dataset.py
Audit de qualité d'un jeu de données d'intents (au-delà de la validation de format).

    cd Server
    python -m ml.audit_dataset ml/data/synthetic.jsonl
    python -m ml.audit_dataset ml/data/synthetic.jsonl --write-grouped ml/data/synthetic_grouped.jsonl

Ce que l'audit mesure :
  1. Fuite par gabarit : part des exemples `val`/`test` dont le gabarit de phrase existe aussi dans `train`.
     Un jeu synthétique découpé au hasard laisse passer les mêmes phrases à un mot près des deux côtés :
     le modèle les a « déjà vues » et les scores sont trop beaux.
  2. Diversité : nombre de gabarits et de médicaments distincts, déséquilibre entre intents.
  3. Français : élisions et accords oubliés ("de aspirine", "du bêtabloquants"), que les utilisateurs réels n'écrivent pas.
  4. Recouvrement avec les autres fichiers de ml/data/ (le même texte dans deux fichiers).

--write-grouped refait le découpage train/val PAR GABARIT (tous les exemples d'un gabarit vont du même côté).
Standard library uniquement.
"""

import argparse
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
VOWELS = "aeiouyàâäéèêëîïôöùûüh"


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.replace("’", "'").strip(" ?!.,;:").split())


def template_of(row) -> str:
    """Gabarit exact si le générateur l'a fourni (champ « template »), sinon estimation par le texte :
    entités remplacées par X (articles compris), nombres par N, noms de personnes par P."""
    if row.get("template"):
        return row["template"]
    t = row["text"]
    for ent in sorted(row["entities"], key=lambda e: -len(e["text"])):
        t = re.sub(re.escape(ent["text"]), "X", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:de la|du|des|de|d'|le|la|les|l')\s*X", "X", t, flags=re.IGNORECASE)
    t = re.sub(r"\d+", "N", t)
    t = re.sub(r"\b(Dr|Docteur|Mme|M\.|Mr)\s+\w+", "P", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(Dupont|Martin|Leroy|Thomas|Garcia|Simon|Michel|Laurent|Moreau|Lef[eè]vre|Roux|Durand)\b", "P", t)
    return norm(t)


def french_issues(row):
    """Élisions et accords oubliés devant une entité (heuristique, pour repérer les gabarits fautifs)."""
    issues = []
    text = row["text"]
    for ent in row["entities"]:
        e = re.escape(ent["text"])
        first = norm(ent["text"])[:1]
        if re.search(rf"\b(de|du|le|la|que|ne)\s+{e}", text, flags=re.IGNORECASE) and first in VOWELS:
            issues.append(f"élision manquante devant « {ent['text']} »")
        if re.search(rf"\b(du|le)\s+{e}", text, flags=re.IGNORECASE) and ent["text"].lower().endswith("s") \
                and not ent["text"].lower().endswith(("ss", "us", "is")):
            issues.append(f"article singulier devant le pluriel « {ent['text']} »")
    return issues


def load(path: Path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def audit(rows, path: Path):
    splits = Counter(r["split"] for r in rows)
    print(f"\n=== Audit de {path.name} : {len(rows)} exemples, découpage {dict(splits)} ===")

    # 1. Fuite par gabarit
    train_templates = {template_of(r) for r in rows if r["split"] == "train"}
    print("\n1. Fuite par gabarit (part des exemples dont le gabarit est aussi dans train)")
    for split in ("val", "dev", "test"):
        part = [r for r in rows if r["split"] == split]
        if part:
            leaked = sum(1 for r in part if template_of(r) in train_templates)
            print(f"   {split:<5}: {leaked}/{len(part)} = {leaked / len(part):.0%}"
                  f"   {'<- scores optimistes' if leaked / len(part) > 0.3 else ''}")

    # 2. Diversité et équilibre
    templates = Counter(template_of(r) for r in rows)
    drugs = Counter(e["text"].lower() for r in rows for e in r["entities"])
    print(f"\n2. Diversité : {len(templates)} gabarits pour {len(rows)} exemples "
          f"(≈ {len(rows) / max(len(templates), 1):.1f} exemples/gabarit), {len(drugs)} médicaments distincts")
    by_intent = defaultdict(Counter)
    tpl_by_intent = defaultdict(set)
    for r in rows:
        by_intent[r["intent"]][r["split"]] += 1
        tpl_by_intent[r["intent"]].add(template_of(r))
    print(f"   {'intent':<24}{'exemples':>9}{'gabarits':>10}{'val':>6}")
    for intent, c in sorted(by_intent.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(c.values())
        flag = "  <- peu de données" if total < 30 else ("  <- aucun exemple val" if c["val"] + c["dev"] == 0 else "")
        print(f"   {intent:<24}{total:>9}{len(tpl_by_intent[intent]):>10}{c['val'] + c['dev']:>6}{flag}")
    oos = [r for r in rows if r["intent"] == "out_of_scope"]
    if oos:
        dosing = sum(1 for r in oos if "posologie" in r.get("notes", "") or re.search(r"\b(dose|posologie|comprim)", r["text"], re.I))
        print(f"   out_of_scope : {dosing}/{len(oos)} sont des demandes de posologie "
              f"-> le modèle risque d'apprendre « dose = refus » sans savoir refuser le reste")

    # 3. Français
    flagged = [(r, french_issues(r)) for r in rows]
    flagged = [(r, i) for r, i in flagged if i]
    print(f"\n3. Français douteux : {len(flagged)} exemples")
    for r, issues in flagged[:6]:
        print(f"   « {r['text']} »  ({issues[0]})")

    # 4. Recouvrement avec les autres fichiers
    mine = {norm(r["text"]): r["split"] for r in rows}
    for other in sorted(DATA_DIR.glob("*.jsonl")):
        if other.resolve() == path.resolve():
            continue
        orows = load(other)
        shared = [r for r in orows if norm(r["text"]) in mine]
        if shared:
            print(f"\n4. Recouvrement avec {other.name} : {len(shared)}/{len(orows)} textes identiques")
            print("   -> retire-les d'un des deux fichiers avant d'évaluer (sinon fuite de données)")


def write_grouped(rows, out: Path, val_ratio: float = 0.15, seed: int = 42):
    """Refait le découpage train/val par gabarit : un gabarit entier va dans val OU dans train."""
    rng = random.Random(seed)
    by_intent = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by_intent[r["intent"]][template_of(r)].append(r)
    new_rows, report = [], []
    for intent, groups in by_intent.items():
        total = sum(len(g) for g in groups.values())
        target = max(1, round(total * val_ratio))
        keys = sorted(groups)
        rng.shuffle(keys)
        val_count = 0
        val_keys = set()
        if len(keys) >= 2:
            for k in keys[:-1]:                      # on garde toujours au moins un gabarit dans train
                if val_count >= target:
                    break
                val_keys.add(k)
                val_count += len(groups[k])
        for k, items in groups.items():
            for r in items:
                r = dict(r)
                r["split"] = "val" if k in val_keys else "train"
                new_rows.append(r)
        report.append((intent, total, val_count, len(keys)))
    new_rows.sort(key=lambda r: r["id"])
    with open(out, "w", encoding="utf-8") as f:
        for r in new_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nDécoupage par gabarit écrit dans {out} (graine {seed}, ≈{val_ratio:.0%} en val)")
    for intent, total, v, n in sorted(report):
        note = "  <- un seul gabarit : impossible à séparer" if n < 2 else ""
        print(f"   {intent:<24} val {v:>3}/{total:<4} ({n} gabarits){note}")
    leaked = {template_of(r) for r in new_rows if r["split"] == "train"} & {template_of(r) for r in new_rows if r["split"] == "val"}
    print(f"Gabarits communs train/val après découpage : {len(leaked)} (objectif : 0)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--write-grouped", type=Path, help="écrit une copie redécoupée par gabarit")
    args = ap.parse_args()
    rows = load(args.file)
    audit(rows, args.file)
    if args.write_grouped:
        write_grouped(rows, args.write_grouped)
    return 0


if __name__ == "__main__":
    sys.exit(main())