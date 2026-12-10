"""
Server/ml/import_peer_sheet.py
Convertit les feuilles CSV remplies par des camarades en jeu de TEST (jsonl).

    cd Server
    python -m ml.import_peer_sheet feuille_alice.csv feuille_bob.csv --out ml/data/test.jsonl

Format du CSV (UTF-8, avec ligne d'en-tête) : author,intent,phrase   (colonne facultative : lang, défaut fr)
Les médicaments sont entourés de [[ ]] dans la phrase : « Peut-on associer [[Doliprane]] et [[Dafalgan]] ? »

Contrôles : intent valide, phrase non vide, crochets bien appariés, pas de doublon (même après normalisation),
et aucune phrase déjà présente dans un autre fichier de ml/data/ (sinon fuite de données).
Écrit un fichier complet à chaque exécution (rejouable). Standard library uniquement.
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

from ml.labels import INTENTS, LANGS

DATA_DIR = Path(__file__).parent / "data"
BRACKETS = re.compile(r"\[\[(.+?)\]\]")


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.replace("’", "'").strip(" ?!.,;:").split())


def existing_texts(exclude: Path):
    found = {}
    for path in DATA_DIR.glob("*.jsonl"):
        if path.resolve() == exclude.resolve():
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    found[norm(json.loads(line)["text"])] = path.name
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv_files", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=DATA_DIR / "test.jsonl")
    ap.add_argument("--source", choices=["peer", "hand"], default="peer",
                    help="peer = écrit par quelqu'un d'autre ; hand = écrit par toi")
    args = ap.parse_args()

    others = existing_texts(args.out)
    rows, errors, seen = [], [], {}
    for path in args.csv_files:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for n, rec in enumerate(csv.DictReader(f), 2):
                where = f"{path.name}:{n}"
                intent = (rec.get("intent") or "").strip()
                raw = (rec.get("phrase") or "").strip()
                lang = (rec.get("lang") or "fr").strip() or "fr"
                author = (rec.get("author") or "").strip()
                if not raw and not intent:
                    continue  # ligne vide
                if intent not in INTENTS:
                    errors.append(f"{where}: intent inconnu « {intent} »")
                    continue
                if not raw:
                    errors.append(f"{where}: phrase vide")
                    continue
                if lang not in LANGS:
                    errors.append(f"{where}: langue inconnue « {lang} »")
                    continue
                if raw.count("[[") != raw.count("]]"):
                    errors.append(f"{where}: crochets [[ ]] mal appariés dans « {raw} »")
                    continue
                entities = [m.group(1).strip() for m in BRACKETS.finditer(raw)]
                text = BRACKETS.sub(lambda m: m.group(1).strip(), raw)
                if "[[" in text or "]]" in text:
                    errors.append(f"{where}: crochets imbriqués dans « {raw} »")
                    continue
                key = norm(text)
                if key in seen:
                    errors.append(f"{where}: doublon de {seen[key]} : « {text} »")
                    continue
                if key in others:
                    errors.append(f"{where}: déjà présent dans {others[key]} (fuite de données) : « {text} »")
                    continue
                seen[key] = where
                rows.append({
                    "text": text, "lang": lang, "intent": intent,
                    "entities": [{"text": e, "label": "DRUG"} for e in entities],
                    "split": "test", "source": args.source, "notes": f"auteur : {author}" if author else "",
                })

    for i, r in enumerate(rows, 1):
        r["id"] = f"{args.source}{i:04d}"
    ordered = [{k: r[k] for k in ("id", "text", "lang", "intent", "entities", "split", "source", "notes")} for r in rows]

    if errors:
        print(f"{len(errors)} ligne(s) ignorée(s) :")
        for e in errors:
            print(f"  - {e}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for r in ordered:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    per_intent = {i: sum(1 for r in ordered if r["intent"] == i) for i in INTENTS}
    print(f"\n{len(ordered)} phrases écrites dans {args.out}")
    for intent, c in per_intent.items():
        flag = "  <- il en faut au moins 10" if c < 10 else ""
        print(f"  {intent:<24}{c:>4}{flag}")
    return 0 if not errors else 2


if __name__ == "__main__":
    sys.exit(main())