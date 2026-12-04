"""
Server/tests/test_chatbot_golden.py

Tests "golden" du chatbot : des phrases qui DOIVENT toujours donner le même résultat.
À rejouer après chaque modification du NLU, du lexique, du Facade ou des handlers.

Base ISOLÉE : l'application est créée avec TestingConfig (SQLite en mémoire) et remplie
d'un petit jeu de données fixe (produits, interactions ANSM, classes). Ces tests ne
touchent jamais à ta base de développement, et ne dépendent pas de son contenu.
Un garde-fou arrête tout si la base n'est pas en mémoire.

Lancer depuis Server/ :  python -m pytest tests/test_chatbot_golden.py -v
"""
import pytest

from app import create_app
from config import TestingConfig
from database.data_manager import db
from utils.text_norm import normalize


def _is_memory_db() -> bool:
    """Vrai uniquement pour une base SQLite en mémoire. On inspecte l'URL (backend + nom de base)
    et non sa représentation texte, qui change selon la version de SQLAlchemy
    (ex: 'sqlite:///%3Amemory%3A')."""
    url = db.engine.url
    return url.get_backend_name() == "sqlite" and url.database in (None, "", ":memory:")


def _n(text: str) -> str:
    return normalize(text or "").lower().strip()


# ------------------------------------------------------------------------------
# Jeu de données fixe
# ------------------------------------------------------------------------------

# (nom, principe actif tel qu'il est en base, dosage, stock, prix, sur ordonnance)
PRODUCTS = [
    ("Aspirine", "acide acetylsalicylique", "500mg", 100, 2.99, False),
    ("Kardegic", "acétylsalicylate de dl-lysine", "75mg", 50, 3.50, False),
    ("Doliprane", "paracétamol", "1000mg", 200, 2.18, False),
    ("Dafalgan", "paracétamol", "500mg", 150, 2.50, False),
    ("Androtardyl", "énantate de testostérone", "250mg", 10, 9.90, True),
    ("Androgel", "testostérone", "50mg", 10, 12.00, True),
    ("Ibuprofene", "ibuprofene", "400mg", 80, 3.10, False),
    ("Ketoprofene", "ketoprofene", "100mg", 40, 4.20, False),
    ("Coumadine", "warfarine", "5mg", 30, 4.00, True),
]

# (classe_norm, membre_norm) — extrait de classes_ansm.csv
CLASSES = [
    ("anticoagulants oraux", "warfarine"),
    ("anticoagulants oraux", "acenocoumarol"),
    ("anti-inflammatoires non steroidiens", "ibuprofene"),
    ("anti-inflammatoires non steroidiens", "ketoprofene"),
]

# Lignes reprises du thésaurus ANSM (septembre 2023)
INTERACTIONS_ANSM = [
    dict(
        substance_a="ACIDE ACETYLSALICYLIQUE", substance_b="ANTICOAGULANTS ORAUX",
        substance_a_norm="acide acetylsalicylique", substance_b_norm="anticoagulants oraux",
        severity="critical", ansm_codes="CI;ASDEC;APEC",
        mechanism="Majoration du risque hémorragique, notamment en cas d’antécédent d’ulcère gastro-duodénal.",
        conduct="Contre-indication avec : - des doses anti-inflammatoires d'acide acétylsalicylique. "
                "A prendre en compte avec : - des doses antiagrégantes (de 50 mg à 375 mg par jour)",
        source_page=4,
    ),
    dict(
        substance_a="ACIDE ACETYLSALICYLIQUE", substance_b="ANTI-INFLAMMATOIRES NON STÉROÏDIENS",
        substance_a_norm="acide acetylsalicylique", substance_b_norm="anti-inflammatoires non steroidiens",
        severity="high", ansm_codes="ASDEC;APEC",
        mechanism="Majoration du risque ulcérogène et hémorragique digestif.",
        conduct="Association déconseillée avec : - des doses anti-inflammatoires d'acide acétylsalicylique",
        source_page=4,
    ),
    dict(
        substance_a="ACIDE ACETYLSALICYLIQUE", substance_b="DEFERASIROX",
        substance_a_norm="acide acetylsalicylique", substance_b_norm="deferasirox",
        severity="low", ansm_codes="APEC",
        mechanism="Majoration du risque ulcérogène et hémorragique digestif.",
        conduct="A prendre en compte", source_page=4,
    ),
    dict(
        substance_a="ANTI-INFLAMMATOIRES NON STÉROÏDIENS", substance_b="AUTRES ANTI-INFLAMMATOIRES NON STÉROÏDIENS",
        substance_a_norm="anti-inflammatoires non steroidiens",
        substance_b_norm="autres anti-inflammatoires non steroidiens",
        severity="high", ansm_codes="ASDEC",
        mechanism="Majoration du risque ulcérogène et hémorragique digestif.",
        conduct="", source_page=5,
    ),
]


@pytest.fixture(scope="module")
def engine():
    from core.chatbot.ChatBot_engine import ChatBotEngine
    from models.classe_ansm import ClasseMembreModel
    from models.interaction_ansm import InteractionAnsmModel
    from services.facade import FacadeService

    app = create_app(TestingConfig)
    ctx = app.app_context()
    ctx.push()
    try:
        # GARDE-FOU : on ne continue jamais sur autre chose qu'une base en mémoire.
        if not _is_memory_db():
            pytest.exit(f"Base non isolée ({db.engine.url}) : tests arrêtés par sécurité.", returncode=2)

        db.create_all()
        facade = FacadeService()
        admin = facade.create_user("qa_admin", "qa@test.fr", "P123!", is_admin=True)
        for name, ingredient, dosage, stock, price, rx in PRODUCTS:
            assert facade.create_product(name, ingredient, dosage, stock, price, rx, str(admin.id))
        db.session.add_all(ClasseMembreModel(classe_norm=c, membre_norm=m) for c, m in CLASSES)
        db.session.add_all(InteractionAnsmModel(**row) for row in INTERACTIONS_ANSM)
        db.session.commit()
        facade.reload_class_cache()          # le cache de classes est global au processus

        yield ChatBotEngine()
    finally:
        db.session.remove()
        if _is_memory_db():
            db.drop_all()
        db.engine.dispose()
        ctx.pop()


@pytest.fixture(scope="module")
def facade(engine):
    return engine.facade


def test_database_is_isolated(engine):
    assert _is_memory_db()


# ==============================================================================
# 1. NLU : une phrase doit donner la bonne intention et les bons médicaments
# ==============================================================================

INTERACTION_PHRASES = [
    ("Aspirine et Warfarine", {"aspirine", "warfarine"}),
    ("Quelle est la dangerosité entre Aspirine et Warfarine", {"aspirine", "warfarine"}),
    ("quelle est la dangerosité entre la warfarine et l'aspirine", {"aspirine", "warfarine"}),
    ("Est-ce que je peux prendre de l'aspirine avec de la warfarine ?", {"aspirine", "warfarine"}),
    ("Y a-t-il une interaction entre l'aspirine et la warfarine", {"aspirine", "warfarine"}),
    ("aspirne et warfarin", {"aspirine", "warfarine"}),            # fautes de frappe
    ("Doliprane et Dafalgan", {"doliprane", "dafalgan"}),
    ("Quels sont les risques si je mélange aspirine, warfarine et doliprane ?",
     {"aspirine", "warfarine", "doliprane"}),                      # liste à virgules
]


@pytest.mark.parametrize("phrase, expected", INTERACTION_PHRASES)
def test_interaction_phrases_are_understood(engine, phrase, expected):
    analysis = engine.nlu.analyze(phrase)
    found = {_n(e) for e in analysis["entity_list"]}
    assert analysis["intent"] == "check_interaction", analysis
    assert expected <= found, f"entités attendues {expected}, obtenues {found}"


@pytest.mark.parametrize("phrase, expected_intent", [
    ("prix de l'aspirine et de la warfarine", "check_price"),
    ("stock de doliprane et dafalgan", "check_stock"),
    ("ordonnance pour doliprane et dafalgan", "get_prescription_info"),
])
def test_business_intents_are_not_hijacked_by_interaction(engine, phrase, expected_intent):
    """Deux médicaments cités ne veulent pas toujours dire 'interaction'."""
    assert engine.nlu.analyze(phrase)["intent"] == expected_intent


# ==============================================================================
# 2. Facade : le verdict d'interaction
# ==============================================================================

def test_aspirine_warfarine_uses_ansm_thesaurus(facade):
    res = facade.check_drug_interaction("aspirine", "warfarine")
    assert res["has_interaction"] is True
    assert str(res["severity"]).lower() == "critical"
    codes = " ".join(str(i.get("ansm_codes") or "") for i in res["interactions"])
    assert "CI" in codes, "la contre-indication ANSM doit remonter"
    assert any("anticoagulants oraux" in str(i.get("via") or "") for i in res["interactions"])


def test_class_expansion_finds_aspirin_nsaid_interaction(facade):
    res = facade.check_drug_interaction("aspirine", "ibuprofene")
    assert res["has_interaction"] is True
    assert any("anti-inflammatoires non steroidiens" in str(i.get("via") or "") for i in res["interactions"])


def test_intra_class_interaction_is_found(facade):
    """Deux AINS entre eux : ligne 'AUTRES ANTI-INFLAMMATOIRES NON STÉROÏDIENS' du thésaurus."""
    res = facade.check_drug_interaction("ibuprofene", "ketoprofene")
    assert res["has_interaction"] is True
    assert any("intra-classe" in str(i.get("via") or "") for i in res["interactions"])


@pytest.mark.parametrize("a, b", [
    ("doliprane", "dafalgan"),       # deux marques de paracétamol
    ("aspirine", "kardegic"),        # alias acétylsalicylate de lysine
    ("androtardyl", "androgel"),     # ester (énantate de testostérone) vs substance
])
def test_same_active_substance_triggers_overdose_alert(facade, a, b):
    res = facade.check_drug_interaction(a, b)
    assert res["has_interaction"] is True
    assert res["via"] == "surdosage"
    assert str(res["severity"]).lower() == "critical"


def test_brand_with_aspirin_salt_inherits_aspirin_interactions(facade):
    res = facade.check_drug_interaction("kardegic", "warfarine")
    assert res["has_interaction"] is True
    assert any("anticoagulants oraux" in str(i.get("via") or "") for i in res["interactions"])


def test_unknown_products_give_no_interaction(facade):
    assert facade.check_drug_interaction("zzzxxqq", "qqxxzzz")["has_interaction"] is False


def test_substring_names_do_not_match_other_substances(facade):
    """Régression : 'fer' ne doit plus correspondre à 'deferasirox' (ancien ilike '%x%')."""
    assert facade.get_interactions("acide acetylsalicylique", "deferasirox")      # nom exact : trouvé
    assert facade.get_interactions("acide acetylsalicylique", "fer") == []        # sous-chaîne : non


@pytest.mark.parametrize("a, b", [
    ("aspirine", "warfarine"),
    ("kardegic", "warfarine"),
    ("aspirine", "ibuprofene"),
    ("doliprane", "dafalgan"),
])
def test_every_interaction_has_an_ansm_source_or_is_overdose(facade, a, b):
    """Invariant de sécurité : aucune interaction affichée sans origine ANSM
    (sauf l'alerte de surdosage, qui est une règle à part)."""
    for it in facade.check_drug_interaction(a, b)["interactions"]:
        assert it.get("ansm_codes") or it.get("via") == "surdosage", it


# ==============================================================================
# 3. Réponse finale du chatbot (texte envoyé à l'utilisateur)
# ==============================================================================

def test_apostrophe_is_not_rejected_and_answer_is_complete(engine):
    out = engine.process_query("quelle est la dangerosité entre la warfarine et l'aspirine")
    reply = out["reply"]
    assert out["intent"] == "check_interaction"
    assert "Requête non valide" not in reply
    assert "Contre-indication" in reply            # niveau ANSM en toutes lettres
    assert "Conduite à tenir" in reply
    assert "thésaurus ANSM" in reply               # source citée
    assert "avis médical" in reply.lower()         # avertissement présent
    assert "RCP" in reply


def test_reply_does_not_mention_internal_database(engine):
    """Le chatbot ne doit plus citer la 'base interne' comme source."""
    for phrase in ["Aspirine et Warfarine", "Doliprane et Dafalgan", "Ibuprofene et Ketoprofene"]:
        assert "base interne" not in engine.process_query(phrase)["reply"], phrase


def test_overlong_or_control_characters_are_rejected(engine):
    assert engine.process_query("a" * 600)["reply"] == "Requête non valide."
    assert engine.process_query("aspirine\x00 et warfarine")["reply"] == "Requête non valide."


def test_who_am_i_trigger_is_reachable(engine):
    """Avant la correction, l'apostrophe de "c'est qui" était bloquée par le filtre."""
    assert engine.process_query("c'est qui")["intent"] == "auth_check"

def test_no_interaction_reply_cites_only_ansm(engine):
    """Deux produits sans ligne dans le thésaurus : le message ne cite que l'ANSM et renvoie au RCP."""
    reply = engine.process_query("Ibuprofene et Doliprane")["reply"]
    assert "Aucune interaction référencée" in reply
    assert "base interne" not in reply
    assert "RCP" in reply