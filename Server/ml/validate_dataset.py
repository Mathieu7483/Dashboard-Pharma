"""
Server/ml/validate_dataset.py
Vérifie la qualité du jeu de données avant tout entraînement ou évaluation.

    cd Server && python -m ml.validate_dataset                 # tous les .jsonl de ml/data/
    python -m ml.validate_dataset ml/data/mon_fichier.jsonl

Code retour : 0 si aucune erreur (les avertissements ne bloquent pas), 1 sinon.
"""

import json
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from ml.labels import ENTITY_LABELS, INTENTS, LANGS, SOURCES, SPLITS

DATA_DIR = Path(__file__).parent / "data"
MIN_TRAIN_PER_INTENT = 30      # en dessous : avertissement
MIN_TEST_PER_INTENT = 10       # en dessous : avertissement


def norm(text: str) -> str:
    """Minuscules, sans accents, espaces et ponctuation finale normalisés (détection des doublons)."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.replace("’", "'").strip(" ?!.,;:").split())


def load_rows(paths):
    rows, errors = [], []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as e:
                    errors.append(f"{path.name}:{n}: JSON invalide ({e})")
                    continue
                row["_where"] = f"{path.name}:{n}"
                rows.append(row)
    return rows, errors


def check_row(row, errors):
    where = row["_where"]
    for key in ("id", "text", "lang", "intent", "entities", "split", "source"):
        if key not in row:
            errors.append(f"{where}: champ manquant « {key} »")
            return
    if not isinstance(row["text"], str) or not row["text"].strip():
        errors.append(f"{where}: texte vide")
        return
    if row["intent"] not in INTENTS:
        errors.append(f"{where}: intent inconnu « {row['intent']} »")
    if row["lang"] not in LANGS:
        errors.append(f"{where}: langue inconnue « {row['lang']} »")
    if row["split"] not in SPLITS:
        errors.append(f"{where}: split inconnu « {row['split']} »")
    if row["source"] not in SOURCES:
        errors.append(f"{where}: source inconnue « {row['source']} »")
    if row["source"] in ("template", "synthetic") and row["split"] == "test":
        errors.append(f"{where}: un exemple généré par gabarit ne doit pas être dans le jeu de test (il doit être écrit à la main)")
    # Chaque entité doit apparaître dans le texte (sinon l'annotation est fausse)
    low = row["text"].lower()
    for ent in row["entities"]:
        if not isinstance(ent, dict) or "text" not in ent or "label" not in ent:
            errors.append(f"{where}: entité mal formée {ent!r}")
            continue
        if ent["label"] not in ENTITY_LABELS:
            errors.append(f"{where}: type d'entité inconnu « {ent['label']} »")
        if ent["text"].lower() not in low:
            errors.append(f"{where}: l'entité « {ent['text']} » n'apparaît pas dans le texte")


def main(argv):
    paths = [Path(p) for p in argv] if argv else sorted(DATA_DIR.glob("*.jsonl"))
    if not paths:
        print("Aucun fichier .jsonl trouvé.")
        return 1

    rows, errors = load_rows(paths)
    warnings = []
    for row in rows:
        check_row(row, errors)

    # Identifiants uniques
    ids = Counter(r.get("id") for r in rows)
    for rid, c in ids.items():
        if c > 1:
            errors.append(f"identifiant dupliqué : {rid} ({c} fois)")

    # Doublons de texte : dans un même split = avertissement ; entre splits = ERREUR (fuite de données)
    seen = defaultdict(set)
    for r in rows:
        if isinstance(r.get("text"), str) and "split" in r:
            seen[norm(r["text"])].add(r["split"])
    for t, splits in seen.items():
        if len(splits) > 1:
            errors.append(f"fuite de données : « {t} » présent dans {sorted(splits)}")
    dup_inside = Counter(norm(r["text"]) for r in rows if isinstance(r.get("text"), str))
    n_dup = sum(1 for c in dup_inside.values() if c > 1)
    if n_dup:
        warnings.append(f"{n_dup} texte(s) en doublon (après normalisation)")

    # Statistiques
    table = defaultdict(Counter)
    for r in rows:
        if r.get("intent") in INTENTS and r.get("split") in SPLITS:
            table[r["intent"]][r["split"]] += 1

    print(f"\n{len(rows)} exemples lus dans {len(paths)} fichier(s)\n")
    print(f"{'intent':<24}" + "".join(f"{s:>7}" for s in SPLITS))
    for intent in INTENTS:
        c = table[intent]
        print(f"{intent:<24}" + "".join(f"{c[s]:>7}" for s in SPLITS))
        if 0 < c["train"] < MIN_TRAIN_PER_INTENT and c["train"] + c["dev"] + c["test"] > 0:
            warnings.append(f"{intent}: seulement {c['train']} exemples d'entraînement (visé ≥ {MIN_TRAIN_PER_INTENT})")
        if 0 < c["test"] < MIN_TEST_PER_INTENT:
            warnings.append(f"{intent}: seulement {c['test']} exemples de test (visé ≥ {MIN_TEST_PER_INTENT})")

    test_sources = Counter(r["source"] for r in rows if r.get("split") == "test" and "source" in r)
    if test_sources:
        print(f"\norigine du jeu de test : {dict(test_sources)}")
        if test_sources.get("peer", 0) == 0:
            warnings.append("aucun exemple de test écrit par une autre personne (source=peer) : risque d'évaluation biaisée")

    if warnings:
        print("\nAvertissements :")
        for w in warnings:
            print(f"  - {w}")
    if errors:
        print(f"\n{len(errors)} erreur(s) :")
        for e in errors[:50]:
            print(f"  - {e}")
        if len(errors) > 50:
            print(f"  ... et {len(errors) - 50} autres")
        return 1
    print("\nJeu de données valide.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))