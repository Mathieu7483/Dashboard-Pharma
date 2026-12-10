#!/bin/bash
# Tests de bout en bout du chatbot, contre un serveur QUI TOURNE (lecture seule côté chatbot).
#
# Identifiants : jamais dans le fichier. Exporte-les avant de lancer :
#     export CHATBOT_TEST_USER="..."
#     export CHATBOT_TEST_PASSWORD="..."
#     ./tests/test_chatbot.sh              (serveur lancé sur http://127.0.0.1:5000)
# Autre adresse : API_BASE_URL=http://hote:5000 ./tests/test_chatbot.sh
#
# Ces tests dépendent des données de la base du serveur (Doliprane, Dafalgan, Aspirine,
# Warfarine, thésaurus ANSM importé). Les tests isolés sont dans test_chatbot_golden.py.
# Code retour : 0 si tout passe, 1 sinon.

API_BASE_URL="${API_BASE_URL:-http://127.0.0.1:5000}"
LOGIN_URL="$API_BASE_URL/auth/login"
API_URL="$API_BASE_URL/chatbot/"

GREEN='\033[0;32m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

command -v jq >/dev/null || { echo "jq est requis."; exit 1; }
if [ -z "$CHATBOT_TEST_USER" ] || [ -z "$CHATBOT_TEST_PASSWORD" ]; then
    echo -e "${RED}Définis CHATBOT_TEST_USER et CHATBOT_TEST_PASSWORD avant de lancer ce script.${NC}"
    exit 1
fi

echo -e "${BLUE}=== Initialisation des tests Chatbot ($API_BASE_URL) ===${NC}"

login() {
    local payload response
    payload=$(jq -n --arg u "$CHATBOT_TEST_USER" --arg p "$CHATBOT_TEST_PASSWORD" '{username:$u, password:$p}')
    response=$(curl -s --max-time 20 -X POST "$LOGIN_URL" -H "Content-Type: application/json" -d "$payload")
    echo "$response" | jq -r '.access_token // empty'
}

TOKEN=$(login)
if [ -z "$TOKEN" ]; then
    echo -e "${RED}Erreur d'authentification !${NC}"
    exit 1
fi
echo -e "${GREEN}Connecté avec succès.${NC}\n"

FAILURES=0
TOTAL=0

# Usage: run_test "Nom" "Message" "Intention attendue" ["Texte attendu dans la réponse"] ["Texte interdit"]
run_test() {
    local desc=$1 msg=$2 expected_intent=$3 must_contain=$4 must_not_contain=$5
    local payload raw intent reply ok=1
    TOTAL=$((TOTAL + 1))

    echo -ne "${BLUE}[TEST] $desc : ${NC}"

    # jq construit le JSON : les guillemets et apostrophes du message ne cassent rien
    payload=$(jq -n --arg m "$msg" '{message:$m}')
    raw=$(curl -s --max-time 30 -X POST "$API_URL" \
         -H "Authorization: Bearer $TOKEN" \
         -H "Content-Type: application/json" \
         -d "$payload")

    intent=$(echo "$raw" | jq -r '.intent // "(aucune)"')
    reply=$(echo "$raw" | jq -r '.reply // "(aucune)"')

    [ "$intent" == "$expected_intent" ] || ok=0
    if [ -n "$must_contain" ] && [[ "$reply" != *"$must_contain"* ]]; then ok=0; fi
    if [ -n "$must_not_contain" ] && [[ "$reply" == *"$must_not_contain"* ]]; then ok=0; fi

    if [ $ok -eq 1 ]; then
        echo -e "${GREEN}PASS${NC} (Intent: $intent)"
    else
        FAILURES=$((FAILURES + 1))
        echo -e "${RED}FAIL${NC}"
        echo "   Attendu: $expected_intent${must_contain:+ + contient « $must_contain »}${must_not_contain:+ + sans « $must_not_contain »}"
        echo "   Reçu:    $intent"
        echo "   Réponse: $reply"
    fi
}

# --- Politesse et aide ---
run_test "Salutations" "Bonjour" "greeting"
run_test "Aide" "Aide moi" "get_help"

# --- Stock ---
run_test "Stock produit" "Stock de Doliprane" "check_stock"
run_test "Stock de deux produits (pas une interaction)" "stock de doliprane et dafalgan" "check_stock"
run_test "Prix de deux produits (pas une interaction)" "prix de l'aspirine et de la warfarine" "check_price"

# --- Interactions : mots seuls, phrases, apostrophes ---
run_test "Interaction (mots)" "Aspirine avec Ibuprofène" "check_interaction"
run_test "Interaction (deux mots)" "Aspirine et Warfarine" "check_interaction" "Contre-indication"
run_test "Interaction (phrase longue)" "Quelle est la dangerosité entre Aspirine et Warfarine" "check_interaction" "Contre-indication"
run_test "Interaction (apostrophe)" "quelle est la dangerosité entre la warfarine et l'aspirine" "check_interaction" "Conduite à tenir" "Requête non valide"
run_test "Interaction (fautes de frappe)" "aspirne et warfarin" "check_interaction" "Contre-indication"
run_test "Surdosage (même substance)" "Doliprane et Dafalgan" "check_interaction" "surdosage"
run_test "Source ANSM citée, pas de base interne" "Aspirine et Warfarine" "check_interaction" "thésaurus ANSM" "base interne"
run_test "Avertissement présent" "Aspirine et Warfarine" "check_interaction" "avis médical"

# --- Dashboard ---
run_test "Ventes" "Ventes du jour" "get_sales_summary"
run_test "Agenda" "Mon planning de demain" "calendar"

# --- Robustesse ---
run_test "Chaîne vide" "" "unknown"
run_test "Message trop long" "$(printf 'a%.0s' $(seq 1 600))" "unknown" "Requête non valide"

# L'injection SQL n'est plus bloquée par un filtre de caractères : elle est neutralisée par les
# requêtes paramétrées. On vérifie que la réponse n'est PAS une erreur serveur, puis que les
# données sont intactes (le login fonctionne encore, donc la table users existe toujours).
echo -ne "${BLUE}[TEST] Injection SQL : ${NC}"
TOTAL=$((TOTAL + 1))
payload=$(jq -n --arg m "1; DROP TABLE users; --" '{message:$m}')
raw=$(curl -s --max-time 30 -X POST "$API_URL" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "$payload")
intent=$(echo "$raw" | jq -r '.intent // "(aucune)"')
AFTER=$(login)
if [ "$intent" != "error" ] && [ "$intent" != "(aucune)" ] && [ -n "$AFTER" ]; then
    echo -e "${GREEN}PASS${NC} (Intent: $intent, base intacte)"
else
    FAILURES=$((FAILURES + 1))
    echo -e "${RED}FAIL${NC} (intent: $intent, login après: ${AFTER:+ok}${AFTER:-ÉCHEC})"
fi

echo
if [ $FAILURES -eq 0 ]; then
    echo -e "${GREEN}=== $TOTAL tests réussis ===${NC}"
    exit 0
fi
echo -e "${RED}=== $FAILURES échec(s) sur $TOTAL tests ===${NC}"
exit 1