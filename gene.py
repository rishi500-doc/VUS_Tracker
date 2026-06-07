from flask import Flask, render_template, request, redirect, jsonify, flash
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import pandas as pd
from werkzeug.utils import secure_filename
from flask import session
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from sqlalchemy.exc import IntegrityError
from flask import abort
from sqlalchemy.orm import joinedload
import os
from dotenv import load_dotenv
import logging
import threading
import re

load_dotenv()
logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")




def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated





def role_required(*roles):
    def wrapper(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if "role" not in session or session["role"] not in roles:
                # Instead of abort(403), we flash a message and redirect
                flash("You don't have access to this resource", "error")
                return redirect("/dashboard") 
            return f(*args, **kwargs)
        return decorated
    return wrapper


def safe_str(value):
    if pd.isna(value):
        return None
    value = str(value).strip()
    if value.lower() in ["nan", "none", ""]:
        return None
    return value




def normalize_gene(value):
    if not value:
        return None
    # Remove strand suffixes like '(+)' or ' (-)'
    clean = str(value).split(' ')[0].split('(')[0].strip()
    return clean.upper()

def normalize_classification(value):
    """
    Smart normalization of variant classification.
    Handles typos, casing, and partial matches.
    """
    if not value:
        return "VUS"
        
    val = str(value).strip().lower()
    
    # Pathogenic
    if any(x in val for x in ["pathogen", "pothogenic", "patho"]):
        if "likely" in val or "probable" in val:
            return "Likely Pathogenic"
        return "Pathogenic"

    # Benign
    if any(x in val for x in ["benign", "bening", "brnign", "begnin"]):
        if "likely" in val or "probable" in val:
            return "Likely Benign"
        return "Benign"

    # VUS
    if any(x in val for x in ["vus", "uncertain", "significance", "uknown"]):
        return "VUS"
    
    # Fallback: Capitalize first letters (e.g. "Likely Pathogenic")
    return value.title()


def extract_cdna_from_protein(protein_change):
    """
    Extract cDNA (c.) notation from combined HGVS string
    Example:
    'c.37G>T (p.Ala13Ser)' → 'c.37G>T'
    """
    if not protein_change:
        return None

    match = re.search(r"(c\.[^ ]+)", protein_change)
    return match.group(1) if match else None







# -----------------------------
# DATABASE CONNECTION
# -----------------------------
DB_USERNAME = os.getenv("DB_USERNAME", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "rishi")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "vus_tracker")

DATABASE_URL = (
    f"postgresql://{DB_USERNAME}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)

# -----------------------------
# IMPORT MODELS
# -----------------------------
from database.models import (
    Patient,
    Role,
    User,
    Variant,
    PopulationFrequency,
    EvidenceHistory,
    Alert,
    ACMGRule,
    Base
)

# -----------------------------
# IMPORT SCHEDULER & FETCHERS
# -----------------------------
from scheduler.scheduler import start_scheduler, FETCH_STATUS
from fetchers.variant_mapper import parse_genomic_string

# -----------------------------
# FLASK APP
# -----------------------------
app = Flask(__name__)
app.secret_key = "vus-secret-key"


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("home.html")
    
    username = request.form["username"]
    password = request.form["password"]

    db = SessionLocal()
    try:
        user = db.query(User).filter_by(username=username).first()

        if user and check_password_hash(user.password_hash, password):
            session["user_id"] = user.user_id
            session["role"] = str(user.role.name)   # Explicitly stringify role
            print(f"✅ [AUTH] User {username} logged in with role {user.role.name}", flush=True)
            return redirect("/dashboard")

        flash("Invalid credentials", "error")
        return redirect("/")
    except Exception as e:
        logging.error(f"Login error: {e}")
        flash("Login failed", "error")
        return redirect("/")
    finally:
        db.close()




@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/admin/create-user", methods=["GET", "POST"])
@login_required
@role_required("admin")
def create_user():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        role_id = request.form["role_id"]

        db = SessionLocal()
        user = User(
            username=username,
            password_hash=generate_password_hash(password),
            role_id=role_id
        )
        db.add(user)
        db.commit()
        db.close()

        flash("User created successfully", "success")
        return redirect("/dashboard")

    db = SessionLocal()
    roles = db.query(Role).all()
    db.close()

    return render_template("create_user.html", roles=roles)
# In app.py


@app.route("/admin/users")
@login_required
@role_required("admin")
def user_management():
    db = SessionLocal()
    # Use joinedload to fetch roles in the same query as users
    users = db.query(User).options(joinedload(User.role)).all()
    roles = db.query(Role).all()
    db.close()
    return render_template("user_management.html", users=users, roles=roles)

@app.route("/admin/edit-user/<int:user_id>", methods=["POST"])
@login_required
@role_required("admin")
def edit_user_action(user_id):
    db = SessionLocal()
    user = db.query(User).get(user_id)
    
    if not user:
        db.close()
        flash("User not found", "error")
        return redirect("/admin/users")

    username = request.form["username"]
    password = request.form.get("password")
    role_id = request.form["role_id"]

    try:
        user.username = username
        user.role_id = role_id
        if password and password.strip():
            user.password_hash = generate_password_hash(password)
        
        db.commit()
        flash(f"User {username} updated successfully", "success")
    except Exception as e:
        db.rollback()
        flash(f"Error updating user: {str(e)}", "error")
    finally:
        db.close()

    return redirect("/admin/users")


@app.route("/admin/delete-user/<int:user_id>")
@login_required
@role_required("admin")
def delete_user_action(user_id):
    # Prevent self-deletion
    if user_id == session.get("user_id"):
        flash("You cannot delete your own account", "error")
        return redirect("/admin/users")

    db = SessionLocal()
    user = db.query(User).get(user_id)
    
    if user:
        username = user.username
        db.delete(user)
        db.commit()
        flash(f"User {username} has been removed", "success")
    else:
        flash("User not found", "error")
    
    db.close()
    return redirect("/admin/users")

@app.context_processor
def inject_roles():
    db = SessionLocal()
    roles = db.query(Role).all()
    db.close()
    return dict(roles=roles)

def create_admin():
    db = SessionLocal()
    try:
        # Roles
        roles = ["admin", "hod", "geneticist", "lab_technician", "bioinformatician"]
        for r in roles:
            if not db.query(Role).filter_by(name=r).first():
                db.add(Role(name=r))
        db.commit()

        admin_role = db.query(Role).filter_by(name="admin").first()

        # Admin user
        if not db.query(User).filter_by(username="admin").first():
            admin = User(
                username="admin",
                password_hash=generate_password_hash("Admin@123"),
                role_id=admin_role.role_id
            )
            db.add(admin)
            db.commit()
            print("✅ Default admin created")

    except IntegrityError:
        db.rollback()
    finally:
        db.close()

# ==================================================
# DASHBOARD
# ==================================================
@app.route("/dashboard")
@login_required
def dashboard():
    db = SessionLocal()

    # Eager-load ACMG rules to avoid DetachedInstanceError when rendering template
    variants = db.query(Variant).options(joinedload(Variant.acmg_rules)).order_by(Variant.variant_id).all()
    alerts = db.query(Alert).options(joinedload(Alert.variant)).order_by(Alert.created_at.desc()).all()

    # Calculate stats in Python (more robust than Jinja2 selectattr)
    # Calculate stats in Python (Robust Normalization)
    stats = {
        'total': len(variants),
        'vus': 0,
        'pathogenic': 0,
        'likely_pathogenic': 0,
        'benign': 0,
        'likely_benign': 0,
    }

    for v in variants:
        # Normalize status string for counting
        raw_status = str(v.current_classification).lower() if v.current_classification else ""
        
        if "conflicting" in raw_status:
            stats['vus'] += 1
        elif "benign" in raw_status:
            if "likely" in raw_status:
                stats['likely_benign'] += 1
            else:
                stats['benign'] += 1
        elif "pathogenic" in raw_status:
            if "likely" in raw_status:
                stats['likely_pathogenic'] += 1
            else:
                stats['pathogenic'] += 1
        else:
            # Default to VUS (includes 'uncertain', 'not provided', empty, VUS, etc)
            stats['vus'] += 1

    roles = []
    if session.get("role") == "admin":
        roles = db.query(Role).all()

    db.close()

    return render_template(
        "dashboard.html",
        variants=variants,
        alerts=alerts,
        roles=roles,
        stats=stats
    )

@app.route("/variant/edit/<int:variant_id>", methods=["GET", "POST"])
@login_required
@role_required("admin", "hod", "geneticist")
def edit_variant(variant_id):
    db = SessionLocal()
    variant = db.query(Variant).get(variant_id)

    if request.method == "POST":
        variant.gene = request.form["gene"]
        variant.transcript_id = request.form["transcript_id"]
        variant.cdna_change = request.form["cdna_change"]
        variant.protein_change = request.form["protein_change"]
        variant.variant_type = request.form["variant_type"]
        variant.inheritance_pattern = request.form["inheritance_pattern"]
        variant.zygosity = request.form["zygosity"]
        variant.clinvar_id = request.form["clinvar_id"]
        variant.current_classification = normalize_classification(request.form["classification"])
        
        gene_name = variant.gene # Cache before close
        db.commit()
        db.close()
        flash(f"Variant {gene_name} updated successfully", "success")
        return redirect("/dashboard")

    db.close()
    return redirect("/dashboard") # Fallback since we use modal now

@app.route("/variant/delete/<int:variant_id>")
@login_required
@role_required("admin", "hod")
def delete_variant(variant_id):
    db = SessionLocal()
    variant = db.query(Variant).get(variant_id)

    db.delete(variant)
    db.commit()
    db.close()

    flash("Variant deleted", "success")
    return redirect("/dashboard")


# ==================================================
# UPLOAD PATIENT + VARIANT (PHASE 1)
# ==================================================
@app.route("/upload", methods=["GET", "POST"])
@login_required
@role_required("admin","geneticist", "lab_technician")
def upload_variant():
    db = SessionLocal()

    if request.method == "POST":
        # -----------------------------
        # PATIENT
        # -----------------------------
        uhid = request.form["uhid"]
        patient_name = request.form["patient_name"]

        patient = db.query(Patient).filter_by(uhid=uhid).first()

        if not patient:
            patient = Patient(
                uhid=uhid,
                patient_name=patient_name
            )
            db.add(patient)
            db.commit()
            db.refresh(patient)

        # -----------------------------
        # VARIANT
        # -----------------------------
        variant = Variant(
            patient_id=patient.patient_id,
            gene=normalize_gene(request.form["gene"]),
            transcript_id=request.form["transcript_id"],
            cdna_change=request.form["cdna_change"],
            protein_change=request.form["protein_change"],
            variant_type=request.form["variant_type"],
            inheritance_pattern=request.form["inheritance"],
            zygosity=request.form["zygosity"],
            clinvar_id=request.form["clinvar_id"],
            current_classification=normalize_classification(request.form["classification"]),
            
            # ✅ NEW: Coordinates from Form
            chromosome=request.form.get("chromosome"),
            position=int(request.form["position"]) if request.form.get("position") else None,
            ref=request.form.get("ref").upper() if request.form.get("ref") else None,
            alt=request.form.get("alt").upper() if request.form.get("alt") else None
        )

        db.add(variant)
        db.commit()
        
        # Cache gene name before closing session to avoid DetachedInstanceError
        gene_name = variant.gene
        
        db.close()

        flash(f"Variant {gene_name} registered successfully", "success")
        return redirect("/dashboard")

    return render_template("upload.html")


@app.route("/bulk-upload", methods=["GET", "POST"])
@login_required
@role_required("admin", "geneticist", "lab_technician")
def bulk_upload():
    if request.method == "GET":
        return render_template("bulk_upload.html")

    file = request.files.get("file")
    if not file:
        flash("No file uploaded", "error")
        return redirect("/")

    # -----------------------------
    # READ FILE
    # -----------------------------
    if file.filename.endswith(".csv"):
        df = pd.read_csv(file)
    else:
        df = pd.read_excel(file)

    # -----------------------------
    # BLOCK PRE-FILLED ACMG CRITERIA
    # -----------------------------
    acmg_columns = ["acmg_criteria", "acmg_rules", "criteria", "acmg", "pvs1", "ps1", "pm2", "ba1", "bs1"]
    if any(col in df.columns for col in acmg_columns):
        flash("Unauthorized: ACMG criteria must be DERIVED from raw evidence. Pre-filled criteria columns are blocked.", "error")
        return redirect("/bulk-upload")

    # -----------------------------
    # NORMALIZE COLUMN NAMES
    # -----------------------------
    df.columns = (
        df.columns
        .astype(str)
        .str.strip()
        .str.lower()
        .str.replace(r"[^\w\s]", "", regex=True)
        .str.replace(" ", "_")
    )

    # -----------------------------
    # COLUMN MAP
    # -----------------------------
    column_map = {
        "uhid": "uhid",
        "patient_name": "patient_name",
        "patientname": "patient_name",

        "gene": "gene",

        "transcript_id": "transcript_id",
        "transcriptid": "transcript_id",

        "cdna": "cdna_change",
        "cdna_change": "cdna_change",
        "cdnachange": "cdna_change",

        "protein": "protein_change",
        "protein_change": "protein_change",
        "proteinchange": "protein_change",

        "variant_type": "variant_type",
        "varianttype": "variant_type",
        "type_of_variant": "variant_type",

        "inheritance": "inheritance_pattern",
        "inheritance_pattern": "inheritance_pattern",

        "zygosity": "zygosity",

        "clinvar": "clinvar_id",
        "clinvar_id": "clinvar_id",

        "classification": "current_classification",
        "current_classification": "current_classification",
        "original_classification": "current_classification",

        # ✅ NEW: Genomic Coordinates
        "chromosome": "chromosome",
        "chr": "chromosome",
        
        "position": "position",
        "pos": "position",

        "ref": "ref",
        "reference": "ref",

        "alt": "alt",
        "alternative": "alt",

        "acmg_criteria": "uploaded_acmg_criteria",
        "ACMG Criteria": "uploaded_acmg_criteria",
        "acmg_rules": "uploaded_acmg_criteria",
        "criteria": "uploaded_acmg_criteria",

        "chromosome_positions": "genomic_string",
    }

    db = SessionLocal()
    inserted = 0
    skipped = 0

    last_uhid = None
    last_patient_name = None

    for _, row in df.iterrows():
        data = {}

        # ✅ SAFE MAPPING (NO OVERWRITE WITH NONE)
        for excel_col, model_col in column_map.items():
            if excel_col in df.columns:
                value = safe_str(row[excel_col])
                if value is not None:
                    data[model_col] = value

        # 🔄 SMART FILL: Use previous patient if current row is empty
        uhid = data.get("uhid") or last_uhid
        patient_name = data.get("patient_name") or last_patient_name

        if not uhid or not patient_name:
            skipped += 1
            continue
            
        last_uhid = uhid
        last_patient_name = patient_name

        # -----------------------------
        # PATIENT
        # -----------------------------
        patient = db.query(Patient).filter_by(uhid=uhid).first()
        if not patient:
            patient = Patient(uhid=uhid, patient_name=patient_name)
            db.add(patient)
            db.commit()
            db.refresh(patient)

        # Auto-fill cDNA from protein_change if missing
        cdna_value = data.get("cdna_change")
        protein_value = data.get("protein_change")

        if not cdna_value:
            cdna_value = extract_cdna_from_protein(protein_value)

        # ✅ CLEAN COORDINATES: Ensure position is a clean integer
        pos_val = data.get("position")
        if pos_val:
            try:
                # Handle cases where Excel adds .0 to numbers (e.g. "123.0" -> 123)
                pos_val = int(float(str(pos_val).strip()))
            except (ValueError, TypeError):
                pos_val = None

        # ✅ DUPLICATE CHECK: Avoid re-inserting same variant for same patient
        gene_name = normalize_gene(data.get("gene"))
        existing_v = db.query(Variant).filter_by(
            patient_id=patient.patient_id,
            gene=gene_name,
            cdna_change=cdna_value
        ).first()

        if existing_v:
            # ✅ UPDATE existing instead of skip (so re-upload fixes data)
            existing_v.gene = gene_name
            existing_v.transcript_id = data.get("transcript_id") or existing_v.transcript_id
            existing_v.protein_change = protein_value or existing_v.protein_change
            existing_v.variant_type = data.get("variant_type") or existing_v.variant_type
            existing_v.inheritance_pattern = data.get("inheritance_pattern") or existing_v.inheritance_pattern
            existing_v.zygosity = data.get("zygosity") or existing_v.zygosity
            existing_v.clinvar_id = data.get("clinvar_id") or existing_v.clinvar_id
            
            # Values that might be newly added in re-upload
            existing_v.chromosome = str(data.get("chromosome")).strip() if data.get("chromosome") else existing_v.chromosome
            existing_v.position = pos_val or existing_v.position
            existing_v.ref = str(data.get("ref")).strip() if data.get("ref") else existing_v.ref
            existing_v.alt = str(data.get("alt")).strip() if data.get("alt") else existing_v.alt
            
            existing_v.uploaded_acmg_criteria = data.get("uploaded_acmg_criteria") or existing_v.uploaded_acmg_criteria
            
            skipped += 1 # Still counting as "Skipped new insertion" but actually updated
            continue

        variant = Variant(
            patient_id=patient.patient_id,
            gene=gene_name,
            transcript_id=data.get("transcript_id"),
            cdna_change=cdna_value,
            protein_change=protein_value,
            variant_type=data.get("variant_type"),
            inheritance_pattern=data.get("inheritance_pattern"),
            zygosity=data.get("zygosity"),
            clinvar_id=data.get("clinvar_id"),
            current_classification=normalize_classification(data.get("current_classification", "VUS")),
            
            chromosome=str(data.get("chromosome")).strip() if data.get("chromosome") else None,
            position=pos_val,
            ref=str(data.get("ref")).strip() if data.get("ref") else None,
            alt=str(data.get("alt")).strip() if data.get("alt") else None,

            uploaded_acmg_criteria=data.get("uploaded_acmg_criteria")
        )

        db.add(variant)
        inserted += 1

    db.commit()
    db.close()

    flash(f"Bulk upload complete | Inserted: {inserted}, Skipped: {skipped}", "success")
    return redirect("/dashboard")







# ==================================================
# VARIANTS API (USED LATER FOR CHARTS)
# ==================================================
@app.route("/api/variants")
def api_variants():
    db = SessionLocal()
    variants = db.query(Variant).all()

    data = []
    for v in variants:
        data.append({
            "variant_id": v.variant_id,
            "gene": v.gene,
            "cdna": v.cdna_change,
            "protein": v.protein_change,
            "classification": v.current_classification
        })

    db.close()
    return jsonify(data)

# ==================================================
# EVIDENCE TIMELINE API (PHASE 3 READY)
# ==================================================
@app.route("/api/timeline/<int:variant_id>")
def api_timeline(variant_id):
    db = SessionLocal()

    evidence = (
        db.query(EvidenceHistory)
        .filter(EvidenceHistory.variant_id == variant_id)
        .order_by(EvidenceHistory.date_checked)
        .all()
    )

    timeline = []
    for e in evidence:
        timeline.append({
            "source": e.source,
            "type": e.evidence_type,
            "old": e.old_value,
            "new": e.new_value,
            "date": str(e.date_checked)
        })

    db.close()
    return jsonify(timeline)

# ==================================================
# ALERTS API
# ==================================================
@app.route("/api/alerts")
def api_alerts():
    db = SessionLocal()
    alerts = db.query(Alert).order_by(Alert.created_at.desc()).all()

    data = []
    for a in alerts:
        data.append({
            "variant_id": a.variant_id,
            "type": a.alert_type,
            "message": a.message,
            "status": a.status,
            "created_at": str(a.created_at)
        })

    db.close()
    return jsonify(data)

# ==================================================
# MANUAL TRIGGER (FOR TESTING AUTOMATION)
# ==================================================
@app.route("/run-evidence-fetcher")
@login_required
@role_required("admin", "bioinformatician")
def run_fetcher_now():
    try:
        from scheduler.scheduler import run_evidence_fetchers
        import threading
        
        # Check if already running
        for t in threading.enumerate():
            if t.name == "GlobalFetcher":
                flash("Evidence fetcher is already running in background.", "warning")
                return redirect("/dashboard")

        # Run in background thread so page responds immediately
        print("\n⚡ [DASHBOARD] User triggered GLOBAL evidence fetcher!", flush=True)
        logging.info("Starting global evidence fetcher in background")
        thread = threading.Thread(target=run_evidence_fetchers, name="GlobalFetcher", daemon=True)
        thread.start()
        flash("Evidence fetcher started (running in background)", "success")
        return redirect("/dashboard")
    except Exception as e:
        print(f"❌ [DASHBOARD] Global fetcher failed to start: {e}", flush=True)
        logging.error(f"Evidence fetcher error: {e}")
        flash(f"Fetcher error: {str(e)}", "error")
        return redirect("/dashboard")

@app.route("/api/fetcher-status")
def fetcher_status():
    """Poll for background fetcher status."""
    return jsonify(FETCH_STATUS)

@app.route("/api/scheduler-status")
@login_required
def api_scheduler_status():
    """Get current scheduler status and job information."""
    from scheduler.job_config import get_scheduler_status
    return jsonify(get_scheduler_status())

# ✅ NEW: Run fetcher for SPECIFIC variant
@app.route("/run-fetcher/<int:variant_id>")
@login_required
@role_required("admin", "bioinformatician", "geneticist")
def run_fetcher_single(variant_id):
    try:
        from scheduler.scheduler import run_evidence_fetchers
        # Run in background thread for specific ID
        print(f"\n⚡ [DASHBOARD] User triggered SINGLE variant re-analysis (ID: {variant_id})", flush=True)
        logging.info(f"Triggering single variant fetcher for ID {variant_id}")
        thread = threading.Thread(target=run_evidence_fetchers, args=(variant_id,), name=f"Fetcher-{variant_id}", daemon=True)
        thread.start()
        flash(f"Re-analysis started for Variant ID {variant_id}", "success")
        return redirect("/dashboard")
    except Exception as e:
        print(f"❌ [DASHBOARD] Single fetcher failed: {e}", flush=True)
        logging.error(f"Single fetcher error: {e}")
        flash(f"Error starting analysis: {str(e)}", "error")
        return redirect("/dashboard")

@app.route("/timeline/<int:variant_id>")
def timeline_view(variant_id):
    return render_template("timeline.html", variant_id=variant_id)


# 🧠 AI EXPLAINER FRONTEND
@app.route("/ai-explain/<int:variant_id>")
@login_required
def ai_explain_page(variant_id):
    """Render AI explanation UI for a variant."""
    db = SessionLocal()
    variant = db.query(Variant).filter(Variant.variant_id == variant_id).first()
    db.close()
    
    if not variant:
        flash("Variant not found", "error")
        return redirect("/dashboard")
    
    return render_template("ai_explain.html", variant_id=variant_id, variant=variant)


# 🧠 AI EXPLAINER API (Safe RAG Layer)
@app.route("/api/ai-explain/<int:variant_id>")
@login_required
def api_ai_explain(variant_id):
    from ai.cost_control import llm_tracker, rate_limit_llm
    from flask import session
    
    # Rate limit check
    user_id = session.get("user_id")
    allowed, reason = llm_tracker.can_query(user_id)
    if not allowed:
        return jsonify({"error": reason}), 429  # 429 Too Many Requests
    
    query = request.args.get("query", "Summarize findings for this variant and explain applied ACMG rules.")
    
    db = SessionLocal()
    variant = db.query(Variant).filter(Variant.variant_id == variant_id).first()
    
    if not variant:
        db.close()
        return jsonify({"error": "Variant not found"}), 404
        
    gene = variant.gene.split(' ')[0].split('(')[0].strip() # Normalized gene
    
    try:
        from ai.explainer import ai_explainer
        explanation = ai_explainer.get_explanation(query, variant_id, gene, user_id=user_id)
        db.close()
        return jsonify(explanation)
    except Exception as e:
        db.close()
        logging.error(f"AI Explanation Error: {e}")
        return jsonify({"error": str(e)}), 500



# ==================================================
# DATABASE CONNECTION TEST
# ==================================================
@app.route("/db-test")
def db_test():
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        return "✅ Database connected successfully"
    except Exception as e:
        return f"❌ DB connection failed: {e}"

# ==================================================
# MAIN
# ==================================================
if __name__ == "__main__":
    with app.app_context():
        Base.metadata.create_all(bind=engine)
        create_admin()
    
    # Start automated scheduler with all background jobs
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        from scheduler.job_config import start_scheduler
        print("✅ Starting background scheduler with all jobs...", flush=True)
        start_scheduler(run_immediately=False)

    # Start Flask app
    app.run(debug=True)
