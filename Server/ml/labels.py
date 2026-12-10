"""
Server/ml/labels.py
Source de vérité des étiquettes du projet ML (intents, types d'entités, découpages).
Les intents reprennent ceux de NLUProcessor, plus `out_of_scope` : le NLU à règles ne sait
jamais dire « je n'ai pas compris » (il retombe sur get_product), un modèle entraîné le doit.
"""

INTENTS = [
    "greeting",
    "get_help",
    "calendar",
    "check_interaction",
    "get_stock_alerts",
    "get_sales_summary",
    "get_prescription_info",
    "get_contact_info",
    "get_doctor",
    "get_client",
    "check_stock",
    "check_price",
    "search_ticket",
    "list_all",
    "get_product",
    "out_of_scope",
]

# Types d'entités annotés. DRUG = médicament, substance active ou classe (AINS, anticoagulants...).
ENTITY_LABELS = ["DRUG"]

SPLITS = ["train", "val", "test"]
LANGS = ["fr", "en"]

# Origine de chaque exemple : indispensable pour savoir si le jeu de test est propre.
#   seed     : exemples de départ fournis avec le projet (format et premiers essais)
#   hand     : écrit à la main par toi
#   peer     : écrit par quelqu'un d'autre (idéal pour le jeu de test)
#   template, synthetic : générés par gabarits ou par un modèle (autorisés dans train et val, JAMAIS dans test)
#   log      : phrase réelle issue des journaux du chatbot, anonymisée
SOURCES = ["seed", "hand", "peer", "template", "synthetic", "log"]