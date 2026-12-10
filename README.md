<p align="center">
<img src="Client/assets/img/accueil%20Dasboard%20Pharma.png" alt="Dashboard Pharma home screen">
</p>
<p align="center">
<img src="https://img.shields.io/badge/Python-3.11-blue?style=for-the-badge&logo=python" alt="Python">
<img src="https://img.shields.io/badge/Flask-3.0-green?style=for-the-badge&logo=flask" alt="Flask">
<img src="https://img.shields.io/badge/SQLite-3-003B57?style=for-the-badge&logo=sqlite" alt="SQLite">
<img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker Compose">
<img src="https://img.shields.io/badge/Pattern-Facade-orange?style=for-the-badge" alt="Facade Pattern">
</p>

> **Warning: This dashboard is strictly for internal use by pharmacists for inventory management purposes. It does not handle direct customer interactions but processes personal and sensitive data.**

---

**Pharmacy Dashboard** brings day-to-day pharmacy activity into one web application, with **Caducée**, a built-in assistant that answers typed questions about products, stock, sales, contacts, the calendar and drug interactions. Solo portfolio project, Holberton School.

## 📚 Table of Contents

* [Project Description](#-project-description)
* [Development](#-development)
* [Production Deployment (Docker)](#-production-deployment-docker)
* [Configuration](#-configuration)
* [Technical Architecture](#-technical-architecture)
* [Roles and Permissions](#-roles-and-permissions)
* [Caducée Assistant](#-caducée-assistant)
* [Security](#-security)
* [Legal Compliance](#-legal-compliance-and-data-protection)

---

## 📝 Project Description

Pharmacy-Dashboard is a responsive web application for managing pharmaceutical stock and day-to-day pharmacy activity.

* **Inventory**: stock tracking, low-stock alerts, and products linked to the French drug reference (ANSM / BDPM) through CIS and CIP13 codes.
* **Sales**: sales recording and daily / monthly statistics.
* **Directory and organisation**: clients, doctors, calendar, notes and support tickets.
* **Caducée**: assistant for stock, price, sales, contact, calendar and drug interaction queries.

---

## 💻 Development

For local work only. This mode uses the Flask development server.

### Prerequisites

* **Python 3.11** (the version used by the Docker image)
* Git
* Internet access during installation (the spaCy models are downloaded from GitHub)

### 1. Install

From the project root:

```bash
git clone https://github.com/Mathieu7483/Dashboard-Pharma.git
cd Dashboard-Pharma

python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt   # app dependencies, pytest and bandit
```

### 2. Configure (optional)

The application starts without a `.env` file: random secret keys are generated at each start, so you have to log in again after a restart.

To choose your own settings:

```bash
cp .env.example .env
```

Keep `APP_ENV=development` in that file. `run.py` refuses to start the development server when `APP_ENV=production`.

| Situation | Default admin username |
| --- | --- |
| No `.env` file | `Mathieu` |
| `.env` copied from `.env.example` | `admin` |

If `ADMIN_PASSWORD` is empty or unset, a random password is **printed once** in the terminal when the account is created. Save it.

### 3. Run

```bash
cd Server
python3 run.py
```

| Page | URL |
| --- | --- |
| Application (login page) | http://127.0.0.1:5000 |
| API documentation (Swagger) | http://127.0.0.1:5000/docs |

Flask serves both the API and the front end from `Client/`.

On startup, `run.py` creates the tables and, by default in development, seeds:

* the admin account;
* demo clients and doctors (`utils/data_seed.json`);
* the ANSM drug reference (`utils/CIS.txt`, `COMPO.txt`, `CIS_CIP.txt`);
* the demo inventory (`utils/initial_inventory.csv`);
* the drug interactions (a built-in priority list and `utils/ansm_interactions_precise.csv`);
* a 30-day history of fake sales (`utils/seed_sales.py`).

> ⚠️ Existing reference data and products are not duplicated, but **a new batch of fake sales is added every time seeding runs**, and it lowers the stock. After the first launch, start with:
>
> ```bash
> SEED_ON_STARTUP=false python3 run.py
> ```
>
> or set `SEED_ON_STARTUP=false` in `.env`.

### 4. Import the ANSM drug classes (once)

Automatic seeding does **not** fill the drug class table, which is used to detect class-level interactions. After the first launch, stop the server (`Ctrl+C`) and run this from `Server/`:

```bash
python3 -m utils.import_classes_ansm
```

Then start the server again.

### Other commands (from `Server/`)

| Command | Effect |
| --- | --- |
| `python3 run.py --seed` | Creates the tables, runs the full demo seed, then exits |
| `python3 run.py --create-admin` | Creates the tables and the admin account only, then exits |
| `python3 -m utils.import_ansm` | Re-imports the ANSM reference from the local files |

### Demo user accounts

To create the demo users, add these lines to `.env` before seeding:

```ini
SEED_DEMO_USERS=true
DEMO_USER_PASSWORD=choose-a-dev-password
```

All demo users share this password. They are never created in production.

### Tests

```bash
cd Server
APP_ENV=testing python3 -m pytest tests
```

* `tests/test_api_route.py`: API endpoint tests.
* `tests/test_security_config.py`: security regression tests (configuration, registration, admin seeding).
* `tests/test_chatbot.sh`: end-to-end Caducée checks. It needs `bash`, `curl`, `jq`, a running server with demo data and the ANSM imports, and an existing account passed through the environment:

```bash
export CHATBOT_TEST_USER="your-username"
export CHATBOT_TEST_PASSWORD="your-password"
bash tests/test_chatbot.sh
```

> Known issue (December 2026): on a fresh install, 12 tests passed and 45 API tests stopped at the database isolation check.

---

## 🚀 Production Deployment (Docker)

The container runs **gunicorn** (`wsgi:app`) with `APP_ENV=production`, as an unprivileged user. The SQLite database is stored in the `sqlite_data` Docker volume. You need Docker with the Compose plugin; Python is not required on the host.

Run all commands from the project root.

### 1. Configure

```bash
cp .env.example .env
```

Fill in at least:

| Variable | Requirement |
| --- | --- |
| `SECRET_KEY` | Required, at least 32 characters |
| `JWT_SECRET_KEY` | Required, at least 32 characters |
| `ADMIN_PASSWORD` | Required to create the first admin; use a strong, unique password |

Also set your own `ADMIN_USERNAME` and `ADMIN_EMAIL`. Generate each secret key separately with:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
# or, without Python:
openssl rand -hex 32
```

Leave the development-only variables commented out. Never commit `.env`.

### 2. Build and start

```bash
docker compose up -d --build
```

The application refuses to start if a secret key is missing or too short.

### 3. Initialise the database (first deployment)

Create the first admin account. This command adds no demo data:

```bash
docker compose exec web python run.py --create-admin
```

Then load the drug reference data:

```bash
# ANSM reference: specialities, compositions, CIP codes
docker compose exec web python -m utils.import_ansm

# ANSM drug classes
docker compose exec web python -m utils.import_classes_ansm

# Drug interactions (priority list + ANSM thesaurus); tables that already hold data are skipped
docker compose exec web python -c "from app import create_app; from utils.seeder import _seed_medical_interactions as seed; create_app().app_context().push(); seed()"

# Restart so the application reloads the reference data
docker compose restart web
```

These imports load no demo inventory, clients, doctors or sales.

> 🛑 **Do not run `python run.py --seed` in production**: it inserts demo clients, doctors, products and fake sales.

### 4. Set up HTTPS

The port is published on `127.0.0.1:5000` only. Put a reverse proxy with **HTTPS** in front of it. For example, with Caddy installed on the host, this `Caddyfile` is enough (replace the domain with yours):

```text
pharma.example.com {
    reverse_proxy 127.0.0.1:5000
}
```

The front end calls the API on the page's own origin only when the page URL has port `5000`; otherwise it calls `http://127.0.0.1:5000`. **Behind a proxy on the standard HTTPS port (443), API calls from the browser will therefore fail** until `API_ORIGIN` / `API_BASE_URL` is changed to `window.location.origin` in `common.js`, `auth.js`, `dashboard.js` and `settings.js` (in `Client/javascript/`). Rebuild the image after this change.

### 5. Day-to-day operations

| Task | Command |
| --- | --- |
| Status and health | `docker compose ps` |
| Follow the logs | `docker compose logs -f web` |
| Stop | `docker compose down` |
| Start again | `docker compose up -d` |
| Update | `git pull && docker compose up -d --build` |

Back up the database (the service is stopped briefly so that the copy is consistent):

```bash
docker compose stop web
docker compose cp web:/app/Server/database/database.sqlite ./backup.sqlite
docker compose start web
```

The backup contains personal data: store it securely, outside the project folder.

> ⚠️ `docker compose down -v` deletes the volume, **including the whole database**.

Public registration is disabled by default (`ALLOW_PUBLIC_REGISTRATION=false`): administrators create accounts through `POST /users/`.

The application creates missing tables at startup (`db.create_all()`) but does not migrate existing ones. Back up the database before an update that changes the models.

---

## 🔧 Configuration

Variables are read from the environment or from `.env` (template: `.env.example`).

| Variable | Default | Role |
| --- | --- | --- |
| `APP_ENV` | `development` (forced to `production` by Docker Compose) | `development`, `production` or `testing` |
| `SECRET_KEY` | random in development | Flask secret key |
| `JWT_SECRET_KEY` | random in development | JWT signing key |
| `JWT_EXPIRES_MINUTES` | `15` | Access token lifetime |
| `ADMIN_USERNAME` | `Mathieu` (`admin` in the template) | First admin username |
| `ADMIN_EMAIL` | `mathieu.admin@pharma.com` (`admin@example.com` in the template) | First admin email |
| `ADMIN_PASSWORD` | random in development | First admin password; an existing account is never modified |
| `ALLOW_PUBLIC_REGISTRATION` | `false` | Enables `POST /auth/register` |
| `CORS_ORIGINS` | local origins in development, none in production | Allowed origins, comma-separated |
| `DATABASE_URL` | `Server/database/database.sqlite` | Database URI |
| `FLASK_DEBUG` | `false` | Development only |
| `SEED_ON_STARTUP` | `true` in development | Used by `run.py` |
| `SEED_DEMO_USERS` | `false` | Development only |
| `DEMO_USER_PASSWORD` | none | Development only |
| `HOST` | `127.0.0.1` | Development server listening address |

---

## 🧱 Technical Architecture

| Component | Technology | Role |
| --- | --- | --- |
| **Backend (API)** | Python, Flask, Flask-RESTX | REST API and Swagger documentation |
| **Authentication** | Flask-JWT-Extended, Flask-Bcrypt | JWT access tokens, password hashing |
| **ORM / Database** | SQLAlchemy, SQLite | Data persistence |
| **Chatbot** | spaCy, RapidFuzz | Intent detection and drug name recognition |
| **Frontend** | HTML5, CSS3, vanilla JavaScript, Chart.js | Responsive dashboard |
| **Production** | Docker, Docker Compose, gunicorn | 1 worker, 4 threads (SQLite has a single writer) |

### 📂 Directory Structure

```text
dashboard-pharma/
├── README.md
├── LICENSE
├── docker-compose.yml
├── dockerfile
├── requirements.txt
├── .dockerignore
├── .env.example
├── .gitignore
├── Client/
│   ├── auth.html
│   ├── clients.html
│   ├── doctors.html
│   ├── index.html
│   ├── inventory.html
│   ├── navbar.html
│   ├── settings.html
│   ├── assets/img/
│   ├── css/
│   │   ├── auth.css
│   │   ├── calendar.css
│   │   ├── dashboard.css
│   │   ├── home.css
│   │   ├── pages.css
│   │   ├── settings.css
│   │   └── style.css
│   └── javascript/
│       ├── auth.js
│       ├── clients.js
│       ├── common.js
│       ├── dashboard.js
│       ├── doctors.js
│       ├── inventory.js
│       └── settings.js
└── Server/
    ├── app.py              # Application factory
    ├── config.py           # Per-environment configuration
    ├── run.py              # Development entry point and admin creation
    ├── wsgi.py             # Production entry point (gunicorn)
    ├── api/
    │   ├── __init__.py
    │   ├── analytics.py
    │   ├── auth.py
    │   ├── calendar_events.py
    │   ├── chatbot.py
    │   ├── clients.py
    │   ├── doctors.py
    │   ├── inventory.py
    │   ├── notes.py
    │   ├── products.py
    │   ├── sales.py
    │   ├── specialites.py
    │   ├── tickets.py
    │   └── users.py
    ├── core/chatbot/
    │   ├── ChatBot_engine.py
    │   ├── drug_lexicon.py
    │   └── NLUProcessor.py
    ├── database/
    │   ├── __init__.py
    │   └── data_manager.py
    ├── models/
    │   ├── __init__.py
    │   ├── basemodel.py
    │   ├── calendar.py
    │   ├── cip.py
    │   ├── classe_ansm.py
    │   ├── client.py
    │   ├── composition.py
    │   ├── doctor.py
    │   ├── interaction.py
    │   ├── interaction_ansm.py
    │   ├── note.py
    │   ├── product.py
    │   ├── sale.py
    │   ├── specialite.py
    │   ├── ticket.py
    │   └── user.py
    ├── services/
    │   ├── __init__.py
    │   └── facade.py
    ├── tests/
    │   ├── test_api_route.py
    │   ├── test_chatbot.sh
    │   └── test_security_config.py
    └── utils/
        ├── __init__.py
        ├── checker.py
        ├── decorator.py
        ├── fill_cip_csv.py
        ├── import_ansm.py
        ├── import_classes_ansm.py
        ├── import_interactions_ansm.py
        ├── scheduler.py
        ├── seed_sales.py
        ├── seeder.py
        ├── text_norm.py
        ├── CIS.txt, CIS_CIP.txt, COMPO.txt     # ANSM / BDPM source files
        ├── ansm_interactions_precise.csv
        ├── classes_ansm.csv
        ├── thesaurus_ansm.pdf
        ├── data_seed.json
        ├── initial_inventory.csv
        └── cip_report.csv
```

### 🏗️ Facade Pattern

`services/facade.py` centralises most of the business logic, such as sales processing, statistics, stock alerts and drug interaction checks. Most API controllers go through it. Some code, including the calendar API, the ANSM search in the inventory API and parts of the chatbot, queries the models directly.

---

## 🔐 Roles and Permissions

Access is based on a JWT and two roles: administrator and standard user. Checks use the `@admin_required()` decorator (`utils/decorator.py`) or the `is_admin` token claim.

| Action | User | Admin |
| --- | :---: | :---: |
| View the inventory and add a product from the inventory API (`POST /inventory/`) | ✅ | ✅ |
| Create a product through `POST /products/` | ❌ | ✅ |
| Update or delete a product | ❌ | ✅ |
| Record a sale | ✅ | ✅ |
| Delete a sale | ❌ | ✅ |
| Create or update clients and doctors | ✅ | ✅ |
| Delete clients and doctors | ❌ | ✅ |
| List, create or delete user accounts | ❌ | ✅ |
| Manage the calendar | ❌ | ✅ |
| Use Caducée | ✅ | ✅ |

---

## 🤖 Caducée Assistant

Caducée (`core/chatbot/`) is available on the dashboard home page. It is a deterministic assistant built on rules, spaCy and RapidFuzz: it does not use a generative AI model. Replies are in French; questions are mainly in French, with some English keywords.

### Example questions

| Question | Answer |
| --- | --- |
| `Stock de Doliprane` | Quantity, price and prescription status |
| `What is the price of Doliprane?` | Price, dosage and stock |
| `Aspirine et Warfarine` | Interaction severity, mechanism, recommended action and source |
| `aspirne et warfarin` | Same check, despite the typing mistakes |
| `Doliprane et Dafalgan` | Overdose risk: both contain paracetamol |
| `Ventes du jour` | Sales summary |
| `Mon planning de demain` | Tomorrow's calendar events |

### How it works

1. **Input check**: messages over 500 characters or containing control characters are rejected.
2. **Intent detection** (`NLUProcessor.py`): stock, price, alerts, sales, prescription information, interactions, contacts, tickets and calendar.
3. **Drug recognition** (`drug_lexicon.py`): a lexicon built from the inventory, ANSM specialities, substances and drug classes, with typo tolerance for longer words.
4. **Answer** (`ChatBot_engine.py`): data is read from the database. Interactions use a priority list and the ANSM thesaurus (September 2023), matched by substance and by class.

Stock alert thresholds are fixed: **10 units or fewer** in the analytics API, and **fewer than 20 units** in Caducée (critical below 5).

### Known limitations

> ⚠️ Caducée is a decision aid for pharmacy staff, not a medical authority. Always check an up-to-date official reference.

* An unrecognised drug name can produce "no referenced interaction". **This does not mean the combination is safe.**
* Dosage and emergency questions are not handled: they may return stock or price information.
* The displayed severity can be the highest level of a dose-dependent interaction: read the recommended action.
* Contact searches show client phone, email and address to any logged-in user.
* There is no conversation memory.

### Planned improvements

* Say clearly when a drug is not recognised and the check cannot be done.
* Refuse dosage questions and direct emergencies to emergency services.
* Stop logging message text.
* Better understanding of full questions.

---

## 🔒 Chat Data

Caducée does not save messages in the database. However, the server currently **prints each message and user ID to its console log**, which Docker may retain. Do not type patient information into the chat.

---

## 🛡️ Security

* Passwords are hashed with **Bcrypt**.
* Secrets are read from environment variables; production startup requires strong-length secret keys.
* Access tokens expire after 15 minutes by default.
* Public registration is disabled by default.
* Database access mainly uses SQLAlchemy, which parameterises its queries; the chatbot also rejects some suspicious input patterns.
* HTTPS is **not** provided by the container: it must be configured on the reverse proxy.

---

## ⚖️ Legal Compliance and Data Protection

🇪🇺 GDPR and French law. These are requirements to meet before real use; this repository alone does not guarantee compliance.

* **Data minimisation**: collect only strictly necessary data.
* **Security by design**: serve all production connections over HTTPS and keep passwords hashed.
* **Retention period**: define and enforce a limited retention period for personal data. No automatic purge is currently implemented.
* **Health data hosting**: check whether French health data hosting (HDS) requirements apply to your deployment.

> **🛑 Critical Point: A Data Protection Impact Assessment (DPIA) is mandatory before any production deployment.**

---

## 📄 License

[Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0)](LICENSE)

---

## ✒️ Author

**Mathieu GODALIER** - [GitHub](https://github.com/Mathieu7483)
*Student at Holberton School*