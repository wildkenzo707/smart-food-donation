"""
app.py
------
Main Flask application for the Smart Food Waste Reduction & Food Donation Platform.

Run locally with:
    python app.py

Then open:
    http://127.0.0.1:5000
"""

import os
import json
import secrets
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
    abort,
)
from werkzeug.security import generate_password_hash, check_password_hash

from database import get_db, init_db
from recommendation import recommend_ngos, get_engine_info
from food_risk import evaluate_food_risk
from gps_tracker import interpolate_route, validate_esp32_payload, ESP32_SAMPLE_SKETCH

app = Flask(__name__)

# Load secret key from environment variables (recommended for production).
# Falls back to a local-only random key when unset so no secret is hardcoded.
_env_secret = os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY")
if _env_secret:
    app.secret_key = _env_secret
else:
    if os.environ.get("RENDER") or os.environ.get("FLASK_ENV") == "production":
        app.logger.warning(
            "SECRET_KEY environment variable is not set. Set SECRET_KEY in your host dashboard for persistent sessions."
        )
    app.secret_key = secrets.token_hex(32)

# Secure session cookie defaults
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("RENDER", "").lower() == "true"
    or os.environ.get("SESSION_COOKIE_SECURE", "").lower() == "true"
)

# Ensure SQLite schema and clearly labelled demo records exist on startup
init_db()

# Sample neighbourhood coordinates (Bengaluru demo lookup) so donations get map points
# even when a student enters a neighbourhood name instead of manual lat/lng.
CITY_AREA_COORDS = {
    "indiranagar": (12.9719, 77.6412),
    "mg road": (12.9756, 77.6066),
    "koramangala": (12.9352, 77.6245),
    "jayanagar": (12.9308, 77.5838),
    "ulsoor": (12.9817, 77.6285),
    "whitefield": (12.9698, 77.7499),
    "marathahalli": (12.9591, 77.6974),
    "bellandur": (12.9259, 77.6762),
    "btm": (12.9166, 77.6101),
    "hebbal": (13.0358, 77.5970),
    "shivajinagar": (12.9857, 77.6057),
    "electronic city": (12.8452, 77.6602),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
}

ALLOWED_STATUS_FLOW = ["Pending", "Accepted", "Collected", "Delivered", "Rejected"]


def estimate_coordinates(location_text, city_text):
    """Return approximate demo coordinates if the location matches a known area."""
    combined = f"{location_text or ''} {city_text or ''}".lower()
    for area, coords in CITY_AREA_COORDS.items():
        if area in combined:
            return coords
    # Default Bengaluru centre for demonstration map display
    return (12.9716, 77.5946)


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def generate_donation_code(module_type):
    prefix = "FD" if module_type == "food_waste" else "CR"
    year = datetime.now().year
    rand_part = secrets.token_hex(2).upper()
    return f"{prefix}-{year}-{rand_part}"


def current_user():
    """Return the logged-in user row (plus donor or ngo profile info) or None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        conn.close()
        session.clear()
        return None

    user_dict = dict(user)
    if user["role"] == "donor":
        donor = conn.execute("SELECT * FROM donors WHERE user_id = ?", (user_id,)).fetchone()
        user_dict["donor"] = dict(donor) if donor else None
    else:
        ngo = conn.execute("SELECT * FROM ngos WHERE user_id = ?", (user_id,)).fetchone()
        user_dict["ngo"] = dict(ngo) if ngo else None
    conn.close()
    return user_dict


def login_required(role=None):
    """Decorator to protect dashboard and workflow routes by login and optional role."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please sign in to access this page.", "warning")
                return redirect(url_for("login", next=request.path))
            if role and user["role"] != role:
                flash(f"This page requires a {role.upper()} account.", "danger")
                target = "donor_dashboard" if user["role"] == "donor" else "ngo_dashboard"
                return redirect(url_for(target))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


@app.context_processor
def inject_globals():
    """Make current user and current year available to every template."""
    return {
        "active_user": current_user(),
        "current_year": datetime.now().year,
    }


def _fetch_all_ngos(conn):
    return conn.execute(
        """
        SELECT n.*, u.email, u.phone
        FROM ngos n
        JOIN users u ON u.id = n.user_id
        ORDER BY n.id ASC
        """
    ).fetchall()


def _fetch_donation_detail(conn, donation_id=None, donation_code=None):
    query = """
        SELECT d.*,
               c.name AS category_name,
               c.perishability_level,
               dn.donor_type,
               dn.organization_name AS donor_org_name,
               du.name AS donor_user_name,
               du.email AS donor_email,
               n.organization_name AS ngo_name,
               n.service_area AS ngo_service_area,
               n.city AS ngo_city,
               n.contact_person AS ngo_contact,
               n.latitude AS ngo_lat,
               n.longitude AS ngo_lng
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        JOIN donors dn ON dn.id = d.donor_id
        JOIN users du ON du.id = dn.user_id
        LEFT JOIN ngos n ON n.id = d.assigned_ngo_id
    """
    if donation_id is not None:
        return conn.execute(query + " WHERE d.id = ?", (donation_id,)).fetchone()
    return conn.execute(query + " WHERE UPPER(d.donation_code) = UPPER(?)", (donation_code,)).fetchone()


def _attach_recommendations_for_donation(conn, donation_row):
    ngos = _fetch_all_ngos(conn)
    payload = {
        "module_type": donation_row["module_type"],
        "category_name": donation_row["category_name"],
        "item_name": donation_row["item_name"],
        "description": donation_row["description"],
        "quantity": donation_row["quantity"],
        "pickup_location": donation_row["pickup_location"],
        "city": donation_row["city"],
        "latitude": donation_row["latitude"],
        "longitude": donation_row["longitude"],
    }
    return recommend_ngos(payload, ngos, top_k=4)


# ---------------------------------------------------------------------------
# PUBLIC PAGES
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    conn = get_db()
    # Aggregate counts strictly from actual SQLite records (labelled as demo data in UI)
    stats = {
        "total_donations": conn.execute("SELECT COUNT(*) FROM donations").fetchone()[0],
        "delivered_count": conn.execute("SELECT COUNT(*) FROM donations WHERE current_status = 'Delivered'").fetchone()[0],
        "food_waste_count": conn.execute("SELECT COUNT(*) FROM donations WHERE module_type = 'food_waste'").fetchone()[0],
        "relief_count": conn.execute("SELECT COUNT(*) FROM donations WHERE module_type = 'calamity_relief'").fetchone()[0],
        "ngo_count": conn.execute("SELECT COUNT(*) FROM ngos").fetchone()[0],
        "total_meals_est": int(
            conn.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM donations WHERE module_type = 'food_waste'"
            ).fetchone()[0]
        ),
        "total_relief_units": int(
            conn.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM donations WHERE module_type = 'calamity_relief'"
            ).fetchone()[0]
        ),
    }
    featured_ngos = _fetch_all_ngos(conn)[:4]
    recent_donations = conn.execute(
        """
        SELECT d.donation_code, d.item_name, d.module_type, d.quantity, d.unit,
               d.current_status, d.city, d.priority_level, c.name AS category_name
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        ORDER BY d.id DESC
        LIMIT 4
        """
    ).fetchall()
    conn.close()
    return render_template(
        "index.html",
        stats=stats,
        featured_ngos=featured_ngos,
        recent_donations=recent_donations,
    )


@app.route("/about")
def about():
    conn = get_db()
    engine = get_engine_info()
    category_counts = conn.execute(
        "SELECT module_type, COUNT(*) AS cnt FROM donation_categories GROUP BY module_type"
    ).fetchall()
    conn.close()
    return render_template("about.html", engine=engine, category_counts=category_counts)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        if not all([name, email, subject, message]):
            flash("Please fill in all fields before submitting your message.", "danger")
        elif "@" not in email:
            flash("Please enter a valid email address.", "danger")
        else:
            conn = get_db()
            conn.execute(
                """
                INSERT INTO contact_messages (name, email, subject, message, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, email, subject, message, now_str()),
            )
            conn.commit()
            conn.close()
            flash("Thank you! Your message has been saved to our SQLite database.", "success")
            return redirect(url_for("contact"))
    return render_template("contact.html")


# ---------------------------------------------------------------------------
# AUTHENTICATION: LOGIN, REGISTER, LOGOUT
# ---------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template("auth.html", mode="login")

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        conn.close()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password. Please check your credentials and try again.", "danger")
            return render_template("auth.html", mode="login")

        session["user_id"] = user["id"]
        session["user_role"] = user["role"]
        flash(f"Welcome back, {user['name']}!", "success")

        next_url = request.args.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        if user["role"] == "ngo":
            return redirect(url_for("ngo_dashboard"))
        return redirect(url_for("donor_dashboard"))

    return render_template("auth.html", mode="login")


@app.route("/register", methods=["GET", "POST"])
def register():
    preset_type = request.args.get("type", "restaurant")
    if request.method == "POST":
        role = request.form.get("role", "donor").strip()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        city = request.form.get("city", "").strip()
        address = request.form.get("address", "").strip()

        if not all([name, email, password, phone, city]):
            flash("Please complete all required registration fields.", "danger")
            return render_template("auth.html", mode="register", preset_type=preset_type)
        if "@" not in email:
            flash("Please enter a valid email address.", "danger")
            return render_template("auth.html", mode="register", preset_type=preset_type)
        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth.html", mode="register", preset_type=preset_type)

        conn = get_db()
        existing = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if existing:
            conn.close()
            flash("An account with this email already exists. Please sign in instead.", "warning")
            return redirect(url_for("login"))

        pw_hash = generate_password_hash(password)
        lat, lng = estimate_coordinates(address, city)
        try:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash, role, phone, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, email, pw_hash, role if role in ("donor", "ngo") else "donor", phone, now_str()),
            )
            user_id = cur.lastrowid

            if role == "ngo":
                org_name = request.form.get("org_name", "").strip() or name
                service_area = request.form.get("service_area", "").strip() or city
                accepted_modules = request.form.get("accepted_modules", "both").strip()
                selected_cats = request.form.getlist("accepted_categories")
                accepted_categories = (
                    ",".join(selected_cats)
                    if selected_cats
                    else "Cooked Meals,Rice,Wheat,Pulses,Other essential groceries"
                )
                try:
                    capacity_kg = max(10.0, float(request.form.get("capacity_kg", 150)))
                except ValueError:
                    capacity_kg = 150.0
                description = request.form.get("description", "").strip() or (
                    f"Registered NGO operating across {service_area}, {city}."
                )
                cur.execute(
                    """
                    INSERT INTO ngos (
                        user_id, organization_name, service_area, city, address,
                        accepted_modules, accepted_categories, capacity_kg,
                        contact_person, description, is_demo, latitude, longitude
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        user_id,
                        org_name,
                        service_area,
                        city,
                        address,
                        accepted_modules,
                        accepted_categories,
                        capacity_kg,
                        name,
                        description,
                        lat,
                        lng,
                    ),
                )
            else:
                donor_type = request.form.get("donor_type", "restaurant").strip()
                if donor_type not in ("restaurant", "individual"):
                    donor_type = "restaurant"
                org_name = request.form.get("donor_org_name", "").strip()
                if donor_type == "individual" and not org_name:
                    org_name = "Individual Citizen Donor"
                pincode = request.form.get("pincode", "").strip()
                cur.execute(
                    """
                    INSERT INTO donors (user_id, donor_type, organization_name, address, city, pincode, latitude, longitude)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, donor_type, org_name, address, city, pincode, lat, lng),
                )

            conn.commit()
        finally:
            conn.close()

        session["user_id"] = user_id
        session["user_role"] = role if role in ("donor", "ngo") else "donor"
        flash("Account created successfully! Welcome to HarvestBridge.", "success")
        return redirect(url_for("ngo_dashboard" if role == "ngo" else "donor_dashboard"))

    conn = get_db()
    categories = conn.execute("SELECT * FROM donation_categories ORDER BY module_type, id").fetchall()
    conn.close()
    return render_template("auth.html", mode="register", preset_type=preset_type, categories=categories)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# MODULE 1: FOOD WASTE MANAGEMENT (Restaurants & Food Businesses)
# ---------------------------------------------------------------------------

@app.route("/food-waste", methods=["GET", "POST"])
def food_waste():
    conn = get_db()
    categories = conn.execute(
        "SELECT * FROM donation_categories WHERE module_type = 'food_waste' ORDER BY id ASC"
    ).fetchall()
    user = current_user()
    latest_recommendations = None
    latest_risk = None
    created_donation = None

    if request.method == "POST":
        if not user or user["role"] != "donor":
            conn.close()
            flash("Please sign in as a Donor (Restaurant / Food Business) to submit a food donation.", "warning")
            return redirect(url_for("login", next=url_for("food_waste")))

        category_id = request.form.get("category_id", "").strip()
        item_name = request.form.get("item_name", "").strip()
        description = request.form.get("description", "").strip()
        quantity_raw = request.form.get("quantity", "").strip()
        unit = request.form.get("unit", "meals").strip() or "meals"
        prepared_at = request.form.get("prepared_at", "").strip() or now_str()
        avail_hours_raw = request.form.get("availability_hours", "4").strip()
        storage_type = request.form.get("storage_type", "Hot / Insulated").strip()
        pickup_location = request.form.get("pickup_location", "").strip()
        city = request.form.get("city", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()

        try:
            quantity = float(quantity_raw)
            if quantity <= 0:
                raise ValueError
        except ValueError:
            quantity = 0

        try:
            availability_hours = max(0.5, float(avail_hours_raw))
        except ValueError:
            availability_hours = 4.0

        cat_row = conn.execute(
            "SELECT * FROM donation_categories WHERE id = ? AND module_type = 'food_waste'",
            (category_id,),
        ).fetchone()

        if not cat_row or not item_name or quantity <= 0 or not pickup_location or not city or not contact_phone:
            flash("Please fill in all required fields with a valid positive quantity.", "danger")
        else:
            lat, lng = estimate_coordinates(pickup_location, city)
            risk_info = evaluate_food_risk(
                module_type="food_waste",
                category_name=cat_row["name"],
                perishability_level=cat_row["perishability_level"],
                availability_hours=availability_hours,
                storage_type=storage_type,
                quantity=quantity,
            )
            code = generate_donation_code("food_waste")
            ts = now_str()

            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO donations (
                    donation_code, donor_id, module_type, category_id, item_name, description,
                    quantity, unit, prepared_at, availability_hours, storage_type,
                    pickup_location, city, contact_phone, latitude, longitude,
                    priority_level, risk_score, risk_notes, current_status, created_at, updated_at
                ) VALUES (?, ?, 'food_waste', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?)
                """,
                (
                    code,
                    user["donor"]["id"],
                    cat_row["id"],
                    item_name,
                    description,
                    quantity,
                    unit,
                    prepared_at,
                    availability_hours,
                    storage_type,
                    pickup_location,
                    city,
                    contact_phone,
                    lat,
                    lng,
                    risk_info["priority_level"],
                    risk_info["score"],
                    risk_info["explanation"],
                    ts,
                    ts,
                ),
            )
            donation_id = cur.lastrowid
            cur.execute(
                """
                INSERT INTO collection_status (donation_id, status, updated_by_user_id, notes, updated_at)
                VALUES (?, 'Pending', ?, ?, ?)
                """,
                (donation_id, user["id"], "Submitted via Food Waste Management module.", ts),
            )
            conn.commit()

            created_donation = _fetch_donation_detail(conn, donation_id=donation_id)
            latest_recommendations = _attach_recommendations_for_donation(conn, created_donation)
            latest_risk = risk_info
            flash(
                f"Surplus food donation {code} saved! Review the recommended NGOs and risk priority below.",
                "success",
            )

    recent_food_donations = conn.execute(
        """
        SELECT d.donation_code, d.item_name, d.quantity, d.unit, d.city,
               d.priority_level, d.current_status, d.created_at, c.name AS category_name
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        WHERE d.module_type = 'food_waste'
        ORDER BY d.id DESC
        LIMIT 5
        """
    ).fetchall()
    conn.close()
    return render_template(
        "food_waste.html",
        categories=categories,
        created_donation=created_donation,
        recommendations=latest_recommendations,
        risk=latest_risk,
        recent_donations=recent_food_donations,
    )


# ---------------------------------------------------------------------------
# MODULE 2: NATURAL CALAMITY RELIEF MANAGEMENT (Individual Grocery Donors)
# ---------------------------------------------------------------------------

@app.route("/calamity-relief", methods=["GET", "POST"])
def calamity_relief():
    conn = get_db()
    categories = conn.execute(
        "SELECT * FROM donation_categories WHERE module_type = 'calamity_relief' ORDER BY id ASC"
    ).fetchall()
    user = current_user()
    latest_recommendations = None
    latest_risk = None
    created_donation = None

    if request.method == "POST":
        if not user or user["role"] != "donor":
            conn.close()
            flash("Please sign in as a Donor (Individual / Citizen) to submit relief groceries.", "warning")
            return redirect(url_for("login", next=url_for("calamity_relief")))

        category_id = request.form.get("category_id", "").strip()
        item_name = request.form.get("item_name", "").strip()
        description = request.form.get("description", "").strip()
        quantity_raw = request.form.get("quantity", "").strip()
        unit = request.form.get("unit", "kg").strip() or "kg"
        storage_type = request.form.get("storage_type", "Dry / Sealed").strip()
        pickup_location = request.form.get("pickup_location", "").strip()
        city = request.form.get("city", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()

        try:
            quantity = float(quantity_raw)
            if quantity <= 0:
                raise ValueError
        except ValueError:
            quantity = 0

        cat_row = conn.execute(
            "SELECT * FROM donation_categories WHERE id = ? AND module_type = 'calamity_relief'",
            (category_id,),
        ).fetchone()

        if not cat_row or not item_name or quantity <= 0 or not pickup_location or not city or not contact_phone:
            flash("Please complete all required grocery donation fields with a valid quantity.", "danger")
        else:
            lat, lng = estimate_coordinates(pickup_location, city)
            risk_info = evaluate_food_risk(
                module_type="calamity_relief",
                category_name=cat_row["name"],
                perishability_level=cat_row["perishability_level"],
                availability_hours=720.0,
                storage_type=storage_type,
                quantity=quantity,
            )
            code = generate_donation_code("calamity_relief")
            ts = now_str()

            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO donations (
                    donation_code, donor_id, module_type, category_id, item_name, description,
                    quantity, unit, prepared_at, availability_hours, storage_type,
                    pickup_location, city, contact_phone, latitude, longitude,
                    priority_level, risk_score, risk_notes, current_status, created_at, updated_at
                ) VALUES (?, ?, 'calamity_relief', ?, ?, ?, ?, ?, NULL, 720.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?)
                """,
                (
                    code,
                    user["donor"]["id"],
                    cat_row["id"],
                    item_name,
                    description,
                    quantity,
                    unit,
                    storage_type,
                    pickup_location,
                    city,
                    contact_phone,
                    lat,
                    lng,
                    risk_info["priority_level"],
                    risk_info["score"],
                    risk_info["explanation"],
                    ts,
                    ts,
                ),
            )
            donation_id = cur.lastrowid
            cur.execute(
                """
                INSERT INTO collection_status (donation_id, status, updated_by_user_id, notes, updated_at)
                VALUES (?, 'Pending', ?, ?, ?)
                """,
                (donation_id, user["id"], "Submitted via Natural Calamity Relief module.", ts),
            )
            conn.commit()

            created_donation = _fetch_donation_detail(conn, donation_id=donation_id)
            latest_recommendations = _attach_recommendations_for_donation(conn, created_donation)
            latest_risk = risk_info
            flash(
                f"Relief grocery donation {code} saved! Relief NGOs can now review and coordinate pickup.",
                "success",
            )

    recent_relief_donations = conn.execute(
        """
        SELECT d.donation_code, d.item_name, d.quantity, d.unit, d.city,
               d.priority_level, d.current_status, d.created_at, c.name AS category_name
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        WHERE d.module_type = 'calamity_relief'
        ORDER BY d.id DESC
        LIMIT 5
        """
    ).fetchall()
    conn.close()
    return render_template(
        "calamity_relief.html",
        categories=categories,
        created_donation=created_donation,
        recommendations=latest_recommendations,
        risk=latest_risk,
        recent_donations=recent_relief_donations,
    )


# ---------------------------------------------------------------------------
# DONOR DASHBOARD & EDIT DONATION
# ---------------------------------------------------------------------------

@app.route("/donor/dashboard")
@login_required(role="donor")
def donor_dashboard():
    user = current_user()
    donor_id = user["donor"]["id"]
    conn = get_db()

    donations = conn.execute(
        """
        SELECT d.*, c.name AS category_name, n.organization_name AS ngo_name
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        LEFT JOIN ngos n ON n.id = d.assigned_ngo_id
        WHERE d.donor_id = ?
        ORDER BY d.id DESC
        """,
        (donor_id,),
    ).fetchall()

    counts = {
        "total": len(donations),
        "pending": sum(1 for d in donations if d["current_status"] == "Pending"),
        "accepted": sum(1 for d in donations if d["current_status"] in ("Accepted", "Collected")),
        "completed": sum(1 for d in donations if d["current_status"] == "Delivered"),
        "rejected": sum(1 for d in donations if d["current_status"] == "Rejected"),
        "food_waste": sum(1 for d in donations if d["module_type"] == "food_waste"),
        "calamity_relief": sum(1 for d in donations if d["module_type"] == "calamity_relief"),
    }

    chart_data = {
        "status_labels": ["Pending", "Accepted / Transit", "Delivered", "Rejected"],
        "status_values": [counts["pending"], counts["accepted"], counts["completed"], counts["rejected"]],
        "module_labels": ["Food Waste", "Calamity Relief"],
        "module_values": [counts["food_waste"], counts["calamity_relief"]],
    }

    # Build quick recommendations for the donor's most recent pending donation
    top_recs = []
    pending_target = next((d for d in donations if d["current_status"] == "Pending"), None)
    if pending_target:
        full_row = _fetch_donation_detail(conn, donation_id=pending_target["id"])
        top_recs = _attach_recommendations_for_donation(conn, full_row)[:3]

    conn.close()
    return render_template(
        "donor_dashboard.html",
        donations=donations,
        counts=counts,
        chart_data=json.dumps(chart_data),
        pending_target=pending_target,
        top_recs=top_recs,
    )


@app.route("/donations/<int:donation_id>/edit", methods=["GET", "POST"])
@login_required(role="donor")
def edit_donation(donation_id):
    user = current_user()
    conn = get_db()
    donation = conn.execute(
        """
        SELECT d.*, c.name AS category_name, c.perishability_level
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        WHERE d.id = ? AND d.donor_id = ?
        """,
        (donation_id, user["donor"]["id"]),
    ).fetchone()

    if not donation:
        conn.close()
        abort(404)

    if donation["current_status"] not in ("Pending", "Accepted"):
        conn.close()
        flash("Donations that are already Collected, Delivered, or Rejected can no longer be edited.", "warning")
        return redirect(url_for("donor_dashboard"))

    categories = conn.execute(
        "SELECT * FROM donation_categories WHERE module_type = ? ORDER BY id ASC",
        (donation["module_type"],),
    ).fetchall()

    if request.method == "POST":
        item_name = request.form.get("item_name", "").strip()
        description = request.form.get("description", "").strip()
        pickup_location = request.form.get("pickup_location", "").strip()
        city = request.form.get("city", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()
        storage_type = request.form.get("storage_type", donation["storage_type"]).strip()
        unit = request.form.get("unit", donation["unit"]).strip()
        try:
            quantity = float(request.form.get("quantity", donation["quantity"]))
            if quantity <= 0:
                raise ValueError
        except ValueError:
            quantity = 0
        try:
            availability_hours = float(request.form.get("availability_hours", donation["availability_hours"] or 24))
        except ValueError:
            availability_hours = donation["availability_hours"] or 24.0

        if not item_name or quantity <= 0 or not pickup_location or not city or not contact_phone:
            flash("Please provide valid values for all required fields.", "danger")
        else:
            lat, lng = estimate_coordinates(pickup_location, city)
            risk_info = evaluate_food_risk(
                module_type=donation["module_type"],
                category_name=donation["category_name"],
                perishability_level=donation["perishability_level"],
                availability_hours=availability_hours,
                storage_type=storage_type,
                quantity=quantity,
            )
            ts = now_str()
            conn.execute(
                """
                UPDATE donations
                SET item_name = ?, description = ?, quantity = ?, unit = ?,
                    availability_hours = ?, storage_type = ?, pickup_location = ?,
                    city = ?, contact_phone = ?, latitude = ?, longitude = ?,
                    priority_level = ?, risk_score = ?, risk_notes = ?, updated_at = ?
                WHERE id = ? AND donor_id = ?
                """,
                (
                    item_name,
                    description,
                    quantity,
                    unit,
                    availability_hours,
                    storage_type,
                    pickup_location,
                    city,
                    contact_phone,
                    lat,
                    lng,
                    risk_info["priority_level"],
                    risk_info["score"],
                    risk_info["explanation"],
                    ts,
                    donation_id,
                    user["donor"]["id"],
                ),
            )
            conn.execute(
                """
                INSERT INTO collection_status (donation_id, status, updated_by_user_id, notes, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (donation_id, donation["current_status"], user["id"], "Donor updated donation details.", ts),
            )
            conn.commit()
            conn.close()
            flash(f"Donation {donation['donation_code']} updated successfully.", "success")
            return redirect(url_for("donor_dashboard"))

    conn.close()
    return render_template("edit_donation.html", donation=donation, categories=categories)


# ---------------------------------------------------------------------------
# NGO DASHBOARD & STATUS MANAGEMENT
# ---------------------------------------------------------------------------

@app.route("/ngo/dashboard")
@login_required(role="ngo")
def ngo_dashboard():
    user = current_user()
    ngo = user["ngo"]
    conn = get_db()

    module_filter = request.args.get("module", "all")

    base_query = """
        SELECT d.*,
               c.name AS category_name,
               dn.donor_type,
               dn.organization_name AS donor_org_name,
               du.name AS donor_user_name,
               n.organization_name AS ngo_name
        FROM donations d
        JOIN donation_categories c ON c.id = d.category_id
        JOIN donors dn ON dn.id = d.donor_id
        JOIN users du ON du.id = dn.user_id
        LEFT JOIN ngos n ON n.id = d.assigned_ngo_id
    """

    if module_filter in ("food_waste", "calamity_relief"):
        all_donations = conn.execute(
            base_query + " WHERE d.module_type = ? ORDER BY d.risk_score DESC, d.id DESC",
            (module_filter,),
        ).fetchall()
    else:
        all_donations = conn.execute(
            base_query + " ORDER BY d.risk_score DESC, d.id DESC"
        ).fetchall()

    incoming = [d for d in all_donations if d["current_status"] == "Pending"]
    assigned_active = [
        d for d in all_donations
        if d["assigned_ngo_id"] == ngo["id"] and d["current_status"] in ("Accepted", "Collected")
    ]
    food_available = [d for d in incoming if d["module_type"] == "food_waste"]
    relief_available = [d for d in incoming if d["module_type"] == "calamity_relief"]
    history = [
        d for d in all_donations
        if d["assigned_ngo_id"] == ngo["id"] and d["current_status"] in ("Delivered", "Rejected")
    ]

    counts = {
        "incoming": len(incoming),
        "active": len(assigned_active),
        "food_available": len(food_available),
        "relief_available": len(relief_available),
        "delivered": sum(1 for d in all_donations if d["assigned_ngo_id"] == ngo["id"] and d["current_status"] == "Delivered"),
        "high_priority": sum(1 for d in incoming if d["priority_level"] == "High"),
    }

    chart_data = {
        "labels": ["Food Surplus", "Relief Groceries"],
        "values": [
            sum(1 for d in all_donations if d["module_type"] == "food_waste"),
            sum(1 for d in all_donations if d["module_type"] == "calamity_relief"),
        ],
    }

    conn.close()
    return render_template(
        "ngo_dashboard.html",
        ngo=ngo,
        module_filter=module_filter,
        incoming=incoming,
        assigned_active=assigned_active,
        food_available=food_available,
        relief_available=relief_available,
        history=history,
        counts=counts,
        chart_data=json.dumps(chart_data),
    )


@app.route("/ngo/donations/<int:donation_id>/status", methods=["POST"])
@login_required(role="ngo")
def update_donation_status(donation_id):
    user = current_user()
    ngo = user["ngo"]
    new_status = request.form.get("status", "").strip()
    notes = request.form.get("notes", "").strip()

    if new_status not in ALLOWED_STATUS_FLOW:
        flash("Invalid status transition requested.", "danger")
        return redirect(url_for("ngo_dashboard"))

    conn = get_db()
    donation = _fetch_donation_detail(conn, donation_id=donation_id)
    if not donation:
        conn.close()
        abort(404)

    ts = now_str()
    valid_transitions = {
        "Pending": {"Accepted", "Rejected"},
        "Accepted": {"Collected", "Rejected"},
        "Collected": {"Delivered"},
        "Delivered": set(),
        "Rejected": set(),
    }

    current_st = donation["current_status"]
    if new_status not in valid_transitions.get(current_st, set()):
        conn.close()
        flash(f"Cannot move donation from '{current_st}' to '{new_status}'.", "warning")
        return redirect(url_for("ngo_dashboard"))

    # Assign this NGO when accepting or rejecting
    assigned_ngo_id = ngo["id"] if new_status in ("Accepted", "Collected", "Delivered", "Rejected") else donation["assigned_ngo_id"]

    conn.execute(
        """
        UPDATE donations
        SET current_status = ?, assigned_ngo_id = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, assigned_ngo_id, ts, donation_id),
    )

    log_note = notes or f"Status updated to {new_status} by {ngo['organization_name']}."
    conn.execute(
        """
        INSERT INTO collection_status (donation_id, status, updated_by_user_id, notes, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (donation_id, new_status, user["id"], log_note, ts),
    )

    # Create or update delivery tracking record so the vehicle map reflects the workflow
    existing_delivery = conn.execute(
        "SELECT id FROM delivery_records WHERE donation_id = ?", (donation_id,)
    ).fetchone()

    start_lat = donation["latitude"] or 12.9716
    start_lng = donation["longitude"] or 77.5946
    dest_lat = ngo["latitude"] or 12.9817
    dest_lng = ngo["longitude"] or 77.6285

    if new_status == "Accepted" and not existing_delivery:
        conn.execute(
            """
            INSERT INTO delivery_records (
                donation_id, ngo_id, vehicle_label, driver_name, tracking_mode,
                current_lat, current_lng, destination_lat, destination_lng,
                gps_status, last_ping_at
            ) VALUES (?, ?, ?, ?, 'simulated', ?, ?, ?, ?, 'Simulated Dispatch Ready', ?)
            """,
            (
                donation_id,
                ngo["id"],
                f"Rescue Vehicle ({ngo['city']})",
                ngo["contact_person"] or "Assigned Volunteer",
                start_lat,
                start_lng,
                dest_lat,
                dest_lng,
                ts,
            ),
        )
    elif new_status == "Collected":
        mid_lat = round((start_lat + dest_lat) / 2, 6)
        mid_lng = round((start_lng + dest_lng) / 2, 6)
        if existing_delivery:
            conn.execute(
                """
                UPDATE delivery_records
                SET current_lat = ?, current_lng = ?, gps_status = 'Simulated In-Transit',
                    pickup_time = ?, last_ping_at = ?
                WHERE donation_id = ?
                """,
                (mid_lat, mid_lng, ts, ts, donation_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO delivery_records (
                    donation_id, ngo_id, vehicle_label, driver_name, tracking_mode,
                    current_lat, current_lng, destination_lat, destination_lng,
                    gps_status, pickup_time, last_ping_at
                ) VALUES (?, ?, ?, ?, 'simulated', ?, ?, ?, ?, 'Simulated In-Transit', ?, ?)
                """,
                (
                    donation_id,
                    ngo["id"],
                    f"Rescue Vehicle ({ngo['city']})",
                    ngo["contact_person"] or "Assigned Volunteer",
                    mid_lat,
                    mid_lng,
                    dest_lat,
                    dest_lng,
                    ts,
                    ts,
                ),
            )
    elif new_status == "Delivered" and existing_delivery:
        conn.execute(
            """
            UPDATE delivery_records
            SET current_lat = ?, current_lng = ?, gps_status = 'Simulated Completed',
                delivered_time = ?, last_ping_at = ?
            WHERE donation_id = ?
            """,
            (dest_lat, dest_lng, ts, ts, donation_id),
        )

    conn.commit()
    conn.close()
    flash(f"Donation {donation['donation_code']} moved to '{new_status}'.", "success")
    return redirect(url_for("ngo_dashboard"))


# ---------------------------------------------------------------------------
# DONATION TRACKING PAGE
# ---------------------------------------------------------------------------

@app.route("/tracking")
def tracking():
    code = request.args.get("code", "").strip()
    module_filter = request.args.get("module", "all")
    conn = get_db()

    if module_filter in ("food_waste", "calamity_relief"):
        donations = conn.execute(
            """
            SELECT d.*, c.name AS category_name, n.organization_name AS ngo_name
            FROM donations d
            JOIN donation_categories c ON c.id = d.category_id
            LEFT JOIN ngos n ON n.id = d.assigned_ngo_id
            WHERE d.module_type = ?
            ORDER BY d.updated_at DESC
            """,
            (module_filter,),
        ).fetchall()
    else:
        donations = conn.execute(
            """
            SELECT d.*, c.name AS category_name, n.organization_name AS ngo_name
            FROM donations d
            JOIN donation_categories c ON c.id = d.category_id
            LEFT JOIN ngos n ON n.id = d.assigned_ngo_id
            ORDER BY d.updated_at DESC
            """
        ).fetchall()

    selected = None
    timeline = []
    if code:
        selected = _fetch_donation_detail(conn, donation_code=code)
    elif donations:
        selected = _fetch_donation_detail(conn, donation_id=donations[0]["id"])

    if selected:
        timeline = conn.execute(
            """
            SELECT cs.*, u.name AS updated_by_name, u.role AS updated_by_role
            FROM collection_status cs
            LEFT JOIN users u ON u.id = cs.updated_by_user_id
            WHERE cs.donation_id = ?
            ORDER BY cs.id ASC
            """,
            (selected["id"],),
        ).fetchall()

    conn.close()
    return render_template(
        "tracking.html",
        donations=donations,
        selected=selected,
        timeline=timeline,
        search_code=code,
        module_filter=module_filter,
    )


# ---------------------------------------------------------------------------
# GPS & VEHICLE TRACKING (Leaflet.js + OpenStreetMap + ESP32/NEO-6M Ready)
# ---------------------------------------------------------------------------

@app.route("/vehicle-tracking")
def vehicle_tracking():
    conn = get_db()
    deliveries = conn.execute(
        """
        SELECT dr.*,
               d.donation_code, d.item_name, d.module_type, d.quantity, d.unit,
               d.pickup_location, d.city, d.current_status,
               d.latitude AS pickup_lat, d.longitude AS pickup_lng,
               n.organization_name AS ngo_name, n.address AS ngo_address
        FROM delivery_records dr
        JOIN donations d ON d.id = dr.donation_id
        JOIN ngos n ON n.id = dr.ngo_id
        ORDER BY dr.id DESC
        """
    ).fetchall()

    selected_code = request.args.get("code", "").strip()
    active_delivery = None
    if selected_code:
        active_delivery = next(
            (r for r in deliveries if r["donation_code"].lower() == selected_code.lower()),
            None,
        )
    if not active_delivery and deliveries:
        active_delivery = deliveries[0]

    route_points = []
    if active_delivery:
        route_points = interpolate_route(
            active_delivery["pickup_lat"] or 12.9719,
            active_delivery["pickup_lng"] or 77.6412,
            active_delivery["destination_lat"] or 12.9817,
            active_delivery["destination_lng"] or 77.6285,
            steps=8,
        )

    all_deliveries_json = []
    for row in deliveries:
        pts = interpolate_route(
            row["pickup_lat"] or 12.9719,
            row["pickup_lng"] or 77.6412,
            row["destination_lat"] or 12.9817,
            row["destination_lng"] or 77.6285,
            steps=8,
        )
        all_deliveries_json.append({
            "donation_code": row["donation_code"],
            "item_name": row["item_name"],
            "module_type": row["module_type"],
            "vehicle_label": row["vehicle_label"],
            "driver_name": row["driver_name"],
            "ngo_name": row["ngo_name"],
            "pickup_location": row["pickup_location"],
            "current_status": row["current_status"],
            "tracking_mode": row["tracking_mode"],
            "gps_status": row["gps_status"],
            "current_lat": row["current_lat"],
            "current_lng": row["current_lng"],
            "destination_lat": row["destination_lat"],
            "destination_lng": row["destination_lng"],
            "pickup_lat": row["pickup_lat"],
            "pickup_lng": row["pickup_lng"],
            "last_ping_at": row["last_ping_at"],
            "route_points": pts,
        })

    conn.close()
    return render_template(
        "vehicle_tracking.html",
        deliveries=deliveries,
        active_delivery=active_delivery,
        route_points_json=json.dumps(route_points),
        deliveries_json=json.dumps(all_deliveries_json),
        esp32_sketch=ESP32_SAMPLE_SKETCH,
    )


@app.route("/api/gps/update", methods=["POST"])
def api_gps_update():
    """
    ESP32 + NEO-6M GPS ingestion endpoint.
    Accepts JSON: {"donation_code": "...", "lat": 12.97, "lng": 77.63, "device_id": "ESP32-01"}
    """
    payload = request.get_json(silent=True) or {}
    ok, message, cleaned = validate_esp32_payload(payload)
    if not ok:
        return jsonify({"ok": False, "error": message}), 400

    conn = get_db()
    donation = conn.execute(
        "SELECT id, assigned_ngo_id FROM donations WHERE UPPER(donation_code) = UPPER(?)",
        (cleaned["donation_code"],),
    ).fetchone()
    if not donation:
        conn.close()
        return jsonify({"ok": False, "error": "Donation code not found."}), 404

    existing = conn.execute(
        "SELECT id FROM delivery_records WHERE donation_id = ?", (donation["id"],)
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({"ok": False, "error": "No active delivery record for this donation yet."}), 409

    conn.execute(
        """
        UPDATE delivery_records
        SET current_lat = ?, current_lng = ?, tracking_mode = 'esp32',
            gps_status = ?, last_ping_at = ?
        WHERE donation_id = ?
        """,
        (
            cleaned["lat"],
            cleaned["lng"],
            f"ESP32 Hardware Signal ({cleaned['device_id']})",
            cleaned["timestamp"],
            donation["id"],
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "saved": cleaned})


# ---------------------------------------------------------------------------
# AIML RECOMMENDATION & FOOD RISK REVIEW PAGE
# ---------------------------------------------------------------------------

@app.route("/aiml", methods=["GET", "POST"])
def aiml():
    conn = get_db()
    categories = conn.execute("SELECT * FROM donation_categories ORDER BY module_type, id").fetchall()
    ngos = _fetch_all_ngos(conn)
    engine = get_engine_info()

    # Default demonstration input so visitors immediately see an explainable result
    sample_input = {
        "module_type": "food_waste",
        "category_name": "Cooked Meals",
        "item_name": "Prepared Rice & Curry Trays",
        "description": "Freshly cooked untouched lunch trays from restaurant buffet.",
        "quantity": 40,
        "availability_hours": 3.5,
        "storage_type": "Hot / Insulated",
        "pickup_location": "Indiranagar, MG Road",
        "city": "Bengaluru",
    }

    if request.method == "POST":
        module_type = request.form.get("module_type", "food_waste").strip()
        category_name = request.form.get("category_name", "Cooked Meals").strip()
        item_name = request.form.get("item_name", "").strip() or category_name
        description = request.form.get("description", "").strip()
        pickup_location = request.form.get("pickup_location", "").strip() or "Indiranagar"
        city = request.form.get("city", "").strip() or "Bengaluru"
        storage_type = request.form.get("storage_type", "Hot / Insulated").strip()
        try:
            quantity = max(1.0, float(request.form.get("quantity", 25)))
        except ValueError:
            quantity = 25.0
        try:
            availability_hours = max(0.5, float(request.form.get("availability_hours", 4)))
        except ValueError:
            availability_hours = 4.0

        sample_input = {
            "module_type": module_type,
            "category_name": category_name,
            "item_name": item_name,
            "description": description,
            "quantity": quantity,
            "availability_hours": availability_hours,
            "storage_type": storage_type,
            "pickup_location": pickup_location,
            "city": city,
        }

    lat, lng = estimate_coordinates(sample_input["pickup_location"], sample_input["city"])
    rec_input = dict(sample_input, latitude=lat, longitude=lng)
    recommendations = recommend_ngos(rec_input, ngos, top_k=4)

    cat_row = next((c for c in categories if c["name"] == sample_input["category_name"]), None)
    perishability = cat_row["perishability_level"] if cat_row else "medium"
    risk_result = evaluate_food_risk(
        module_type=sample_input["module_type"],
        category_name=sample_input["category_name"],
        perishability_level=perishability,
        availability_hours=sample_input["availability_hours"],
        storage_type=sample_input["storage_type"],
        quantity=sample_input["quantity"],
    )

    conn.close()
    return render_template(
        "aiml.html",
        categories=categories,
        ngos=ngos,
        engine=engine,
        sample_input=sample_input,
        recommendations=recommendations,
        risk_result=risk_result,
    )


@app.route("/health")
def health():
    """Lightweight health check endpoint for Render and monitoring tools."""
    try:
        conn = get_db()
        conn.execute("SELECT 1").fetchone()
        conn.close()
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception as exc:
        app.logger.error("Health check failed: %s", exc)
        return jsonify({"status": "error", "database": "unavailable"}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    print("=" * 64)
    print("Smart Food Waste Reduction & Food Donation Platform")
    print(f"Running at: http://{host}:{port} (debug={debug_mode})")
    print("Demo Restaurant Login : restaurant@demo.local / demo1234")
    print("Demo Individual Login : individual@demo.local / demo1234")
    print("Demo NGO Login        : ngo@demo.local / demo1234")
    print("=" * 64)
    app.run(debug=debug_mode, host=host, port=port)
