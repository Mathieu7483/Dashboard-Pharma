# Caducée: Chatbot Specification

Assistant built into Pharmacy Dashboard. Solo portfolio project by Mathieu Godalier, Holberton School.

**Document state:** 3 December 2026, branch `Mathieu` (commit `2ca3cbc`).
**Status labels:** ✅ implemented · 🔜 planned · 💭 under consideration

---

## 1. Purpose

Caducée lets pharmacy staff type a question instead of searching several screens: products, stock, prices, sales, clients, doctors, calendar, tickets and drug interactions.

It is a decision aid for professionals. It does not replace a pharmacist and is not meant for patients.

| Stage | Capability | Status |
| --- | --- | --- |
| 1 | Rule-based assistant with NLP, over the dashboard database | ✅ |
| 2 | Retrieval-augmented generation (RAG) over leaflets and pharmacy resources | 🔜 |
| 3 | Conversational model, possibly a local Gemma model | 💭 |

---

## 2. Portfolio and ML fit

### Portfolio requirements

| Requirement | How the project answers it | State |
| --- | --- | --- |
| MVP with a controlled scope | Stage 1 is the MVP; stages 2 and 3 are extensions | ✅ |
| Comprehensive README | `README.md` | Drafted |
| Demo | Fictional data | 🔜 |
| Presentation | Slides | 🔜 |
| Blog post | Challenges: interactions and full-question understanding | 🔜 |
| Pitch | Written proposal | Drafted |
| Data collected, managed, preprocessed | See section 5 | ✅ for stage 1 |
| User protection and privacy | See section 8 | Partial |
| Ethical implications | See section 9 | Partial |
| Tasks in a project management tool | Roadmap in section 11 | 🔜 |
| Mentor or alumni review | To be found | 🔜 |

### Machine learning content, stated precisely

| Component | Nature | Trained by this project? |
| --- | --- | --- |
| spaCy French and English models | Pretrained statistical NLP (tokens, part of speech, lemmas) | No |
| Intent detection | Hand-written keywords and priority scores | No |
| Drug lexicon | Dictionary built from the database | No |
| RapidFuzz | String similarity, not machine learning | No |
| Interaction check | Deterministic database lookup | No |

Stage 1 is **applied NLP with pretrained models and rules**. No model is trained and no quality metric is measured yet.

To strengthen the ML case:

- 🔜 Build a labelled set of test questions (intent and expected drugs).
- 🔜 Measure the current rules as a baseline.
- 🔜 Train a small intent classifier and compare it with that baseline.
- 🔜 Evaluate RAG retrieval and answers (section 6).

> The general portfolio rules do not list ML-specific criteria. Confirm with instructors what the ML track requires.

---

## 3. Current architecture ✅

```mermaid
flowchart TD
    U[Dashboard chat widget] -->|POST /chatbot/ with JWT| A[api/chatbot.py]
    A --> E[ChatBot_engine.py]
    E --> N[NLUProcessor.py]
    N --> L[drug_lexicon.py]
    E --> F[services/facade.py]
    E --> D[(SQLite)]
    F --> D
    L --> D
    E -->|intent and reply| U
```

| Item | Specification |
| --- | --- |
| Backend | Python 3.11, Flask, Flask-RESTX |
| NLP | spaCy 3.7.4, RapidFuzz |
| Models installed by `requirements.txt` | `fr_core_news_sm`, `en_core_web_sm` |
| French model preference | `fr_core_news_md` if present, otherwise `sm` |
| Storage | SQLite through SQLAlchemy |
| Front end | Vanilla JavaScript |
| Generative AI | None |

### API

`POST /chatbot/`, JWT required.

```json
{ "message": "Aspirine et Warfarine" }
```

The response has two fields: `intent` and `reply` (French text).

---

## 4. Language processing ✅

### Pipeline

1. Reject messages over 500 characters or with control characters.
2. Handle identity questions ("qui suis-je").
3. Detect language (French or English), greetings, help and calendar requests.
4. If at least two drugs, substances or classes are found and no competing intent exists, run an interaction check.
5. Otherwise extract entities (symbols, known products, spaCy tags) and score intents.
6. Route to a handler; fall back to a search across products, clients and doctors.

### Intents

| Intent | Role |
| --- | --- |
| `greeting`, `get_help` | Greeting and usage help |
| `check_interaction` | Drug interactions and duplicate substances |
| `check_stock`, `get_stock_alerts` | Quantities and low stock |
| `check_price`, `get_prescription_info` | Price and prescription status |
| `get_sales_summary` | Sales figures |
| `get_contact_info`, `get_client`, `get_doctor` | Contacts |
| `calendar` | Schedule and on-call shifts |
| `search_ticket` | Support tickets |
| `get_product`, `list_all` | General search |

### Drug recognition

- Lexicon of about 16,500 terms in the demo installation: inventory, ANSM specialities, substances and classes.
- Longest match first; common ambiguous words are excluded.
- Typo tolerance only for words of 6 characters or more (similarity cutoff 88/100).
- Class abbreviations such as AINS, IEC, IPP and AVK.

### Interaction check

- Resolves brand or product names to active substances.
- Detects the same substance on both sides (overdose risk).
- Searches by substance and by class in the ANSM thesaurus (September 2023) and an internal priority list.
- Shows severity, mechanism, recommended action and source. The three most serious entries per pair are detailed.

### Stock thresholds

Fewer than 20 units triggers an alert; fewer than 5 is critical. The analytics API uses a different threshold (10 or fewer).

---

## 5. Data ✅

Counts from a demo installation seeded on 3 December 2026:

| Data | Rows | Source |
| --- | ---: | --- |
| ANSM / BDPM specialities | 38,264 | Local reference files |
| Compositions | 73,986 | Local reference files |
| CIP presentations | 155,889 | Local reference files |
| ANSM interactions | 3,215 | ANSM thesaurus, preprocessed to CSV |
| Class membership links | 1,145 | ANSM drug classes |
| Priority interactions | 35 | Internal list |
| Products | 200 | Demo inventory |
| Clients / doctors | 10 / 10 | Demo data |
| Sales | 244 | Randomly generated |

Preprocessing: text normalisation (case, accents), import scripts in `Server/utils/`, and one-time import of drug classes.

The reference data is not updated automatically.

---

## 6. Stage 2: RAG over leaflets and resources 🔜

### Goal

Answer open questions from a controlled set of documents, with the source shown.

### Proposed layout

```text
Server/resources/
├── leaflets/        # official patient leaflets
├── herbal/          # medicinal plants, benefits and risks
├── homeopathy/
├── chinese_medicine/
└── sources.csv      # file, title, publisher, URL, licence, date, evidence level
```

### Proposed pipeline

```mermaid
flowchart TD
    D[Approved documents] --> C[Extract and split by section]
    C --> M[Embeddings]
    M --> V[(Local vector index)]
    Q[Question] --> R[Retrieve passages]
    V --> R
    R --> T{Relevant enough?}
    T -->|No| X[Say no source was found]
    T -->|Yes| A[Answer with quoted passages and sources]
```

The first version can show retrieved passages **without any generative model**. This is safer and testable before stage 3.

Technical choices still open: embedding model (must handle French), vector index (for example FAISS or Chroma) and chunk size.

### Rules for sources

- Every document has a publisher, licence, date and evidence level.
- BDPM downloadable data is under an open licence: cite the source and update date, and do not distort the content. The download list I checked does not include leaflet text, so confirm how leaflets may be collected and reused.
- For plants, start with the European Medicines Agency herbal monographs. They separate "well-established use" from "traditional use" and cover side effects and interactions. Check reuse terms.
- **Homeopathy:** in 2019 the French health authority (HAS) found no sufficient evidence of efficacy beyond placebo. Answers must say so.
- **Chinese medicine:** label as traditional use unless a reliable source shows otherwise, and show known risks.
- Never present a "benefit" without its precautions and interactions.

### Safety boundaries

- Interaction answers always come from the structured database, never from retrieved text or generated text.
- Resource documents never override an official leaflet.
- No answer without a source.

### Evaluation targets (proposed, not measured)

| Measure | Target |
| --- | --- |
| Correct passage in the top 3 results | At least 85% |
| Answers showing a source | 100% |
| Out-of-scope questions correctly refused | At least 95% |
| Critical interaction test cases detected | 100% |

---

## 7. Stage 3: conversational model 💭

No decision has been made.

### Option: local Gemma 4

| Model | Approximate memory for weights, 4-bit | Comment |
| --- | ---: | --- |
| E2B | 2.9 GB | Lightest |
| E4B | 4.5 GB | Reasonable first test |
| 12B | 6.7 GB | Needs a stronger machine |

Memory for context and runtime comes on top. Gemma 4 supports function calling and its documentation links an Apache 2.0 licence; check the current terms before use. French quality, speed and accuracy on pharmacy questions must be tested on the target machine.

| Option | For | Against |
| --- | --- | --- |
| Keep rules | Predictable, light, testable | Limited understanding |
| Rules plus intent classifier | Measurable ML, light | Needs labelled data |
| Local LLM | Natural questions, data stays on site | Hardware, errors and invented content |
| Hosted LLM API | Easy to start | Data leaves the application, cost |

### Intended design if a model is added

- The model understands the question and selects a function (stock, price, interaction, search).
- Existing code produces the facts.
- The model may only rephrase or cite retrieved content. Safety-critical results are displayed unchanged.
- Fall back to the rule-based engine if the model is unavailable.
- Conversation memory, if added, is limited to the session and documented.

---

## 8. Security and privacy

| Topic | State |
| --- | --- |
| Authentication by JWT | ✅ |
| Password hashing with Bcrypt | ✅ |
| Parameterised database queries (mainly) | ✅ |
| Chat messages saved in the database | No |
| Conversation memory | None |
| **Message text and user ID printed to server logs** | ⚠️ To remove 🔜 |
| Contact details visible to any logged-in user | ⚠️ Access rules needed 🔜 |
| Data retention and impact assessment (DPIA) | 🔜 Before any real use |

---

## 9. Ethics and known limitations

| Limitation | Risk | Planned fix 🔜 |
| --- | --- | --- |
| An unrecognised drug can give "no referenced interaction" | False reassurance | State that the check is impossible |
| Dosage questions return stock or price | Misleading answer | Explicit refusal |
| Statements such as taking too many tablets are not detected | Missed emergency | Direct to 15 or 112 and a poison centre |
| Highest severity shown for dose-dependent interactions | Misread severity | Show the dose condition first |
| French answers and keyword rules | Unequal access | Test varied phrasings |
| English welcome message, French replies | Confusing | Harmonise |

---

## 10. Testing

| Item | State |
| --- | --- |
| `tests/test_chatbot.sh`: end-to-end intent and content checks | Exists; not run for this document |
| API and security tests | 12 passed, 45 stopped at the database isolation check on a fresh install |
| Isolated chatbot tests | 🔜 |
| Labelled evaluation set and metrics | 🔜 |

---

## 11. Roadmap

| Order | Task | Depends on |
| ---: | --- | --- |
| 1 | Fix safety limitations and logging | Stage 1 |
| 2 | Fix tests and build the labelled question set | 1 |
| 3 | Select resources and record licences | None |
| 4 | RAG retrieval with quoted sources, one folder first | 2, 3 |
| 5 | Deploy, demo and documentation | 4 |
| 6 | Compare conversational options | 2, 4 |

**Scope for the portfolio deadline:** tasks 1 to 5, with RAG limited to a small set of documents. If time is short, drop RAG before dropping the safety fixes. Task 6 is future work.

---

## 12. Sources

- [BDPM download page and reuse conditions](https://base-donnees-publique.medicaments.gouv.fr/telechargement)
- [European Union herbal monographs, EMA](https://www.ema.europa.eu/human-regulatory/herbal-products/european-union-monographs-list-entries)
- [HAS conclusion on homeopathy, reported by Vidal](https://www.vidal.fr/actualites/23549/deremboursement_des_specialites_homeopathiques_en_2021/)
- [Gemma 4 model overview](https://ai.google.dev/gemma/docs/core)