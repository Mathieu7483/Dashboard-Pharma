import csv
import json
import os
import random
import secrets
from datetime import datetime, timedelta, UTC
from database.data_manager import db
from models.user import UserModel
from models.product import ProductModel
from models.client import ClientModel
from models.doctor import DoctorModel
from models.interaction import InteractionModel
from models.interaction_ansm import InteractionAnsmModel
from models.specialite import SpecialiteModel
from models.composition import CompositionModel
from models.cip import CipModel
from models.classe_ansm import ClasseMembreModel
from utils.seed_sales import seed_product_sales
from utils.text_norm import normalize as _norm


def seed_all_initial_data():
    """
    Main entry point for seeding the database.
    Execution order ensures foreign key constraints are respected.
    The ANSM reference must be imported BEFORE the inventory, because the
    inventory rows are linked to it through their CIP13 code.
    """
    print("\n--- 🚀 Starting Global Seeding Process ---")

    admin = _seed_admin()
    if not admin:
        print("❌ Critical failure: Admin seeding failed. Aborting.")
        return

    _seed_json_data(admin.id)
    _seed_ansm_reference()
    _seed_csv_inventory(admin.id)
    _seed_medical_interactions()
    _seed_ansm_classes()
    seed_product_sales()

    print("--- ✅ Seeding Process Completed ---\n")


def _is_production():
    return os.environ.get('APP_ENV', 'development').lower() == 'production'


def _env_true(name):
    return os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on')


def _seed_admin():
    """
    Ensures a primary admin account exists.

    - Credentials come from ADMIN_USERNAME / ADMIN_EMAIL / ADMIN_PASSWORD.
    - An EXISTING account is never modified: its password is NOT reset at startup.
    - In production ADMIN_PASSWORD is mandatory. In development, if it is missing,
      a random password is generated and printed once.
    """
    username = os.environ.get('ADMIN_USERNAME', 'Mathieu')
    email = os.environ.get('ADMIN_EMAIL', 'mathieu.admin@pharma.com')

    admin = UserModel.query.filter_by(username=username).first()
    if admin:
        print(f"Admin account '{username}' already exists: left untouched.")
        return admin

    password = os.environ.get('ADMIN_PASSWORD')
    generated = False
    if not password:
        if _is_production():
            print("Abort: ADMIN_PASSWORD must be set to create the first admin in production.")
            return None
        password = secrets.token_urlsafe(16)
        generated = True

    print("Creating primary admin account...")
    admin = UserModel(username=username, email=email, password=password, is_admin=True)
    db.session.add(admin)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"Abort: Error during admin initialization: {e}")
        return None

    print(f"Success: Admin '{username}' created.")
    if generated:
        print(f"   Generated one-time password (store it now, it is not saved anywhere): {password}")
    return admin


def _seed_json_data(admin_id):
    """Imports users, clients, and doctors from JSON with randomized historical dates."""
    current_dir = os.path.dirname(__file__)
    json_path = os.path.join(current_dir, 'data_seed.json')

    if not os.path.exists(json_path):
        print(f"Warning: JSON seed file not found at {json_path}")
        return

    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Demo users are opt-in and never created in production: they all share one
        # password taken from the environment (no password is stored in data_seed.json).
        demo_password = os.environ.get('DEMO_USER_PASSWORD')
        if data.get('users'):
            if _env_true('SEED_DEMO_USERS') and demo_password and not _is_production():
                for u in data['users']:
                    if not UserModel.query.filter_by(username=u['username']).first():
                        db.session.add(UserModel(
                            username=u['username'],
                            email=u['email'],
                            password=demo_password,
                            first_name=u.get('first_name'),
                            last_name=u.get('last_name'),
                            is_admin=u.get('is_admin', False)
                        ))
            else:
                print("Info: demo users skipped (dev only: set SEED_DEMO_USERS=true and DEMO_USER_PASSWORD).")

        for c in data.get('clients', []):
            if not ClientModel.query.filter_by(email=c['email']).first():
                days_ago = random.randint(0, 365)
                created_date = datetime.now(UTC) - timedelta(days=days_ago)
                new_client = ClientModel(
                    first_name=c['first_name'],
                    last_name=c['last_name'],
                    email=c['email'],
                    address=c.get('address'),
                    phone=c.get('phone'),
                    user_id=admin_id
                )
                new_client.created_at = created_date
                new_client.updated_at = created_date
                db.session.add(new_client)

        for d in data.get('doctors', []):
            if not DoctorModel.query.filter_by(email=d['email']).first():
                days_ago = random.randint(0, 365)
                created_date = datetime.now(UTC) - timedelta(days=days_ago)
                new_doctor = DoctorModel(
                    first_name=d['first_name'],
                    last_name=d['last_name'],
                    email=d['email'],
                    specialty=d.get('specialty'),
                    phone=d.get('phone'),
                    address=d.get('address'),
                    user_id=admin_id
                )
                new_doctor.created_at = created_date
                new_doctor.updated_at = created_date
                db.session.add(new_doctor)

        db.session.commit()
        print("✅ Success: JSON entities (Users, Clients, Doctors) imported.")
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error during JSON seeding: {e}")


def _seed_ansm_reference():
    """
    Importe le référentiel ANSM (CIS.txt, COMPO.txt, CIS_CIP.txt) utilisé par
    l'autocomplétion de l'inventaire (/inventory/search-ansm) et pour lier
    les produits du CSV à leur spécialité via le CIP13.

    L'import est lancé si au moins une des trois tables est vide, afin de
    pouvoir reprendre un import qui aurait échoué à mi-chemin. Les étapes
    compositions et CIP vident leur table avant de réinsérer : relancer est
    donc sans danger.
    """
    if (SpecialiteModel.query.first()
            and CompositionModel.query.first()
            and CipModel.query.first()):
        print("ANSM reference data already exists. Skipping...")
        return

    # Import local pour éviter tout import circulaire au chargement du module
    from utils.import_ansm import run_full_sync

    try:
        run_full_sync()
    except FileNotFoundError as e:
        db.session.rollback()
        print(f"⚠️ Import ANSM ignoré (fichier manquant) : {e}")
    except Exception as e:
        db.session.rollback()
        print(f"❌ Erreur lors de l'import ANSM : {e}")


def _seed_csv_inventory(admin_id):
    """
    Imports products from initial_inventory.csv.

    La colonne 'cip13' est optionnelle : quand elle est renseignée, le produit
    est lié à la spécialité ANSM correspondante (cis déduit du CIP13).
    Les produits déjà en base sans CIP sont complétés au passage.
    """
    current_dir = os.path.dirname(__file__)
    csv_path = os.path.join(current_dir, 'initial_inventory.csv')

    if not os.path.exists(csv_path):
        print(f"❌ Warning: CSV not found at {csv_path}")
        return

    try:
        with open(csv_path, mode='r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            product_count, updated_count, skipped_count, unknown_cip = 0, 0, 0, 0

            for row in reader:
                cip13 = (row.get('cip13') or '').strip() or None
                cis = None

                if cip13:
                    cip = CipModel.query.filter_by(cip13=cip13).first()
                    if cip and db.session.get(SpecialiteModel, cip.cis):
                        cis = cip.cis
                    else:
                        unknown_cip += 1
                        print(f"⚠️ CIP13 {cip13} introuvable dans l'ANSM ({row['name']}).")

                existing = ProductModel.query.filter_by(name=row['name']).first()
                if existing:
                    # Rattrapage : on complète les produits déjà en base sans CIP
                    if cip13 and not existing.cip13:
                        existing.cip13 = cip13
                        existing.cis = cis
                        updated_count += 1
                    else:
                        skipped_count += 1
                    continue

                db.session.add(ProductModel(
                    name=row['name'],
                    active_ingredient=row['active_ingredient'],
                    dosage=row['dosage'],
                    stock=int(row['stock']),
                    price=float(row['price']),
                    is_prescription_only=row['is_prescription_only'].strip().lower() == 'true',
                    user_id=admin_id,
                    cis=cis,
                    cip13=cip13
                ))
                product_count += 1

            db.session.commit()
            print(f"✅ Inventaire : {product_count} créés, {updated_count} complétés avec un CIP, "
                  f"{skipped_count} inchangés, {unknown_cip} CIP13 inconnus.")

    except Exception as e:
        db.session.rollback()
        print(f"❌ Error during CSV seeding: {e}")


def _seed_medical_interactions():
    """
    1. Populates InteractionModel with curated/fallback rules.
    2. Populates InteractionAnsmModel using ansm_interactions_precise.csv (Thésaurus ANSM complet).
    """
    # -------------------------------------------------------------------
    # PARTIE 1 : Table prioritaire (InteractionModel)
    # -------------------------------------------------------------------
    if not InteractionModel.query.first():
        current_dir = os.path.dirname(__file__)
        csv_path = os.path.join(current_dir, 'ansm_interactions.csv')
        conflicts = []

        if os.path.exists(csv_path):
            print(f"📖 Chargement des interactions prioritaires depuis : {csv_path}")
            try:
                with open(csv_path, mode='r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        conflicts.append({
                            "a": row['ingredient_a'],
                            "b": row['ingredient_b'],
                            "sev": row['severity'],
                            "desc": row['description']
                        })
            except Exception as e:
                print(f"⚠️ Erreur CSV prioritaire ({e}), bascule sur le jeu par défaut.")
                conflicts = []

        if not conflicts:
            print("ℹ️ Utilisation du jeu d'interactions prioritaires par défaut.")
            conflicts = [
                # CARDIO / ANTICOAGULANTS
                {"a": "Warfarine", "b": "Acide Acetylsalicylique", "sev": "Critical", "desc": "Risque majeur d'hemorragie interne (cumul anticoagulant + antiagregeant)."},
                {"a": "Warfarine", "b": "Rivaroxaban", "sev": "Critical", "desc": "Doublon anticoagulant : risque vital d'hemorragie."},
                {"a": "Warfarine", "b": "Ibuprofene", "sev": "Critical", "desc": "Risque hemorragique severe (lesion gastrique par l'AINS)."},
                {"a": "Warfarine", "b": "Diclofenac", "sev": "Critical", "desc": "Risque hemorragique severe."},
                {"a": "Warfarine", "b": "Clopidogrel", "sev": "High", "desc": "Risque hemorragique augmente (cumul anticoagulant + antiagregeant)."},
                {"a": "Rivaroxaban", "b": "Acide Acetylsalicylique", "sev": "Critical", "desc": "Association dangereuse : risque de saignement incontrole."},
                {"a": "Clopidogrel", "b": "Acide Acetylsalicylique", "sev": "High", "desc": "Risque de saignement augmente (necessite surveillance medicale)."},
                {"a": "Clopidogrel", "b": "Omeprazole", "sev": "Moderate", "desc": "Reduction de l'efficacite protectrice du Clopidogrel (risque d'infarctus)."},
                {"a": "Clopidogrel", "b": "Esomeprazole", "sev": "Moderate", "desc": "Diminution de l'effet antiagregeant."},
                # AINS & CORTICOIDES
                {"a": "Ibuprofene", "b": "Acide Acetylsalicylique", "sev": "High", "desc": "Risque d'ulcere gastrique et perte d'effet protecteur cardiaque de l'aspirine."},
                {"a": "Ibuprofene", "b": "Naproxene", "sev": "High", "desc": "Doublon d'AINS : toxicite renale et digestive accrue."},
                {"a": "Ibuprofene", "b": "Ketoprofene", "sev": "High", "desc": "Toxicite digestive severe."},
                {"a": "Ibuprofene", "b": "Prednisone", "sev": "High", "desc": "Risque massif d'ulcere et d'hemorragie digestive."},
                {"a": "Diclofenac", "b": "Prednisone", "sev": "High", "desc": "Association gastro-lesive severe."},
                {"a": "Furosemide", "b": "Ibuprofene", "sev": "High", "desc": "Insuffisance renale aigue par reduction du flux sanguin renal."},
                {"a": "Furosemide", "b": "Naproxene", "sev": "High", "desc": "Risque d'insuffisance renale."},
                {"a": "Captopril", "b": "Ibuprofene", "sev": "High", "desc": "L'AINS bloque l'effet antihypertenseur et menace les reins."},
                {"a": "Enalapril", "b": "Ibuprofene", "sev": "High", "desc": "Risque d'insuffisance renale (Triple Whammy avec diuretiques)."},
                # DIABETE
                {"a": "Metformine", "b": "Prednisone", "sev": "Moderate", "desc": "Le corticoide augmente la glycemie, s'opposant a l'antidiabetique."},
                {"a": "Insuline Lispro", "b": "Alcool", "sev": "High", "desc": "Risque d'hypoglycemie severe et imprevisible."},
                {"a": "Gliclazide", "b": "Alcool", "sev": "High", "desc": "Effet antabuse et risque d'hypoglycemie."},
                {"a": "Sitagliptine", "b": "Insuline Lispro", "sev": "Moderate", "desc": "Surveillance accrue de la glycemie (risque d'hypoglycemie)."},
                # PSYCHOTROPES & ANALGESIQUES
                {"a": "Tramadol", "b": "Alprazolam", "sev": "Critical", "desc": "Risque de depression respiratoire, sedation profonde et coma."},
                {"a": "Tramadol", "b": "Bromazepam", "sev": "Critical", "desc": "Association sedative dangereuse."},
                {"a": "Tramadol", "b": "Escitalopram", "sev": "High", "desc": "Risque de syndrome serotoninergique (agitation, fievre, confusion)."},
                {"a": "Zolpidem", "b": "Alprazolam", "sev": "Critical", "desc": "Somnolence extreme, risque d'accident et d'arret respiratoire."},
                {"a": "Zopiclone", "b": "Diazepam", "sev": "Critical", "desc": "Potentialisation reciproque de la sedation."},
                {"a": "Cyamemazine", "b": "Tramadol", "sev": "High", "desc": "Risque de convulsions augmente."},
                # ANTIBIOTIQUES
                {"a": "Amoxicilline", "b": "Methotrexate", "sev": "High", "desc": "L'antibiotique reduit l'elimination du methotrexate (toxicite)."},
                {"a": "Ciprofloxacine", "b": "Theophylline", "sev": "High", "desc": "Surdosage de theophylline (tremblements, palpitations)."},
                {"a": "Clarithromycine", "b": "Simvastatine", "sev": "Critical", "desc": "Risque de rhabdomyolyse (destruction des muscles)."},
                {"a": "Azithromycine", "b": "Amiodarone", "sev": "Critical", "desc": "Troubles du rythme cardiaque graves."},
                # AUTRES
                {"a": "Spironolactone", "b": "Captopril", "sev": "High", "desc": "Risque d'hyperkaliemie mortelle (exces de potassium)."},
                {"a": "Spironolactone", "b": "Valsartan", "sev": "High", "desc": "Risque cardiaque par exces de potassium."},
                {"a": "Amiodarone", "b": "Levofloxacine", "sev": "Critical", "desc": "Risque majeur de torsades de pointe (coeur)."},
            ]

        for c in conflicts:
            db.session.add(InteractionModel(
                ingredient_a=_norm(c["a"]).lower().strip(),
                ingredient_b=_norm(c["b"]).lower().strip(),
                severity=c["sev"].lower().strip(),
                description=c["desc"].strip()
            ))

        try:
            db.session.commit()
            print(f"✅ Success: {len(conflicts)} interactions prioritaires seedées.")
        except Exception as e:
            db.session.rollback()
            print(f"❌ Erreur lors du seeding des interactions prioritaires: {e}")
    else:
        print("Interaction (prioritaires) data already exists. Skipping...")

    # -------------------------------------------------------------------
    # PARTIE 2 : Référentiel complet ANSM (InteractionAnsmModel)
    # -------------------------------------------------------------------
    if not InteractionAnsmModel.query.first():
        current_dir = os.path.dirname(__file__)
        ansm_precise_path = os.path.join(current_dir, 'ansm_interactions_precise.csv')

        if not os.path.exists(ansm_precise_path):
            print(f"⚠️ Fichier introuvable pour le Thésaurus ANSM : {ansm_precise_path}")
            return

        print(f"📖 Chargement du Thésaurus ANSM complet depuis : {ansm_precise_path}")
        ansm_count = 0
        try:
            with open(ansm_precise_path, mode='r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    sub_a = row.get('substance_a', row.get('ingredient_a', '')).strip()
                    sub_b = row.get('substance_b', row.get('ingredient_b', '')).strip()

                    if not sub_a or not sub_b:
                        continue

                    norm_a = _norm(sub_a).lower().strip()
                    norm_b = _norm(sub_b).lower().strip()

                    db.session.add(InteractionAnsmModel(
                        substance_a=sub_a,
                        substance_b=sub_b,
                        substance_a_norm=norm_a,
                        substance_b_norm=norm_b,
                        severity=row.get('severity', 'high').lower().strip(),
                        ansm_codes=row.get('ansm_codes', ''),
                        mechanism=row.get('mechanism', row.get('description', '')),
                        conduct=row.get('conduct', ''),
                        source_page=int(row['source_page']) if row.get('source_page') and row['source_page'].isdigit() else None
                    ))
                    ansm_count += 1

            db.session.commit()
            print(f"✅ Success: {ansm_count} interactions ANSM complètes seedées.")
        except Exception as e:
            db.session.rollback()
            print(f"❌ Erreur lors du seeding du Thésaurus ANSM: {e}")
    else:
        print("InteractionAnsm data already exists. Skipping...")


def _seed_ansm_classes():
    """
    Importe utils/classes_ansm.csv (classes thérapeutiques du thésaurus ANSM -> substances
    membres) dans la table classes_ansm.

    Sans elle, le chatbot ne rattache pas une substance à sa classe (ex: warfarine ->
    anticoagulants oraux) et rate les interactions de classe, SANS afficher d'erreur.
    Ignoré si la table contient déjà des données ; fichier généré par utils/parse_ansm_classes.py.
    """
    if ClasseMembreModel.query.first():
        print("ANSM classes data already exists. Skipping...")
        return

    csv_path = os.path.join(os.path.dirname(__file__), 'classes_ansm.csv')
    if not os.path.exists(csv_path):
        print(f"⚠️ Fichier introuvable pour les classes ANSM : {csv_path}")
        return

    try:
        with open(csv_path, mode='r', encoding='utf-8', newline='') as f:
            pairs = {
                (row['classe_norm'].strip(), row['membre_norm'].strip())
                for row in csv.DictReader(f)
                if row.get('classe_norm') and row.get('membre_norm')
            }
        db.session.add_all(ClasseMembreModel(classe_norm=c, membre_norm=m) for c, m in sorted(pairs))
        db.session.commit()
        print(f"✅ Success: {len(pairs)} liens classe/membre ANSM seedés.")
    except Exception as e:
        db.session.rollback()
        print(f"❌ Erreur lors du seeding des classes ANSM: {e}")