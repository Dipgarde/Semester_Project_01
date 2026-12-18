import math
import os
import uuid
from flask import Flask, render_template, request, redirect, session, jsonify, send_from_directory
import psycopg2
from flask_bcrypt import Bcrypt
from functools import wraps
from datetime import datetime
from config import Config
from routing import CATEGORIES, DEPARTMENTS, STATUS_FLOW, SLA_MINUTES, classify_text, compute_priority
from playbooks import get_playbook, get_outcomes
from resources import DEFAULT_RESOURCES
from facilities import FACILITY_TYPES, DEPT_STYLE
from admin_api import register as register_admin_api
from notify_routes import register as register_notify_routes
from translations import t as _t, DEFAULT_LANG
import translations_pages  # adds Home page + Dashboard texts to the translations
import notify
import women_cell

app = Flask(__name__)
app.secret_key = "change-this-to-something-random-later"
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB upload limit (women_cell raises it to 16 MB)
bcrypt = Bcrypt(app)

UPLOAD_DIR = os.path.join(app.root_path, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

DEFAULT_TEAMS = ["Team 1", "Team 2", "Team 3"]
DEPT_TEAMS = {
    "Fire": ["Fire Team Alpha", "Fire Team Bravo", "Rescue Unit 1", "Water Tanker 1"],
    "Police": ["Patrol Unit 1", "Patrol Unit 2", "Traffic Unit"],
    "Health": ["Ambulance 1", "Ambulance 2", "Medical Team"],
    "Forest": ["Rapid Rescue Team", "Range Officer Team"],
    "Municipality": ["Road Crew", "Road Repair Team", "Pipeline Repair Team", "Water Tanker Team",
                     "Sanitation Crew", "Inspection Team"],
    "Electricity": ["Line Repair Team", "Emergency Crew"],
    "Disaster Management": ["NDRF Team", "Relief Team"],
}

AVAILABILITY = ["Weekdays", "Weekends", "Anytime / On-call", "Emergencies only"]

# Editable from Admin > System Settings
DEFAULT_SETTINGS = {
    "sla_critical": str(SLA_MINUTES["Critical"]),
    "sla_high": str(SLA_MINUTES["High"]),
    "sla_medium": str(SLA_MINUTES["Medium"]),
    "sla_low": str(SLA_MINUTES["Low"]),
    "dup_radius_m": "300",
    "dup_window_hours": "6",
    "announcement": "",
}

# ====================== LANGUAGE (Marathi / English) ======================

def current_lang():
    lang = session.get("lang", DEFAULT_LANG)
    return lang if lang in ("mr", "en") else DEFAULT_LANG


@app.context_processor
def inject_i18n():
    lang = current_lang()
    return dict(t=lambda key: _t(key, lang), lang=lang)


@app.route("/set-lang/<lang>")
def set_lang(lang):
    if lang in ("mr", "en"):
        session["lang"] = lang
    return redirect(request.referrer or "/")

# ========================================================================

def get_settings(cur):
    cur.execute("SELECT skey, svalue FROM settings")
    cfg = dict(DEFAULT_SETTINGS)
    cfg.update(dict(cur.fetchall()))
    return cfg

def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))

def fetch_facilities(cur, dept=None):
    cur.execute("""
        SELECT id, department, name, ftype, latitude, longitude, phone, capacity, note
        FROM facilities WHERE (%s::text IS NULL OR department = %s) ORDER BY department, name
    """, (dept, dept))
    return [{"id": r[0], "department": r[1], "name": r[2], "type": r[3], "lat": r[4], "lng": r[5],
             "phone": r[6] or "", "capacity": r[7], "note": r[8] or ""} for r in cur.fetchall()]

def nearest_facilities(facs, lat, lng, n=1):
    scored = [dict(f, km=round(haversine_km(lat, lng, f["lat"], f["lng"]), 1)) for f in facs]
    return sorted(scored, key=lambda f: f["km"])[:n]

def save_photo(file):
    """Save an uploaded image. Returns the stored filename, None if no file, raises ValueError if invalid."""
    if not file or not file.filename:
        return None
    head = file.read(12)
    file.seek(0)
    if head[:3] == b"\xff\xd8\xff":
        ext = "jpg"
    elif head[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        ext = "webp"
    else:
        raise ValueError("Only JPG, PNG or WEBP photos are allowed.")
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(UPLOAD_DIR, name))
    return name

def get_db_connection():
    return psycopg2.connect(Config.DATABASE_URL)

def login_required(roles=None):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect("/login")
            if roles and session.get("role") not in roles:
                return "Access denied: you don't have permission to view this page.", 403
            return f(*args, **kwargs)
        return wrapped
    return decorator

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id SERIAL PRIMARY KEY,
            description TEXT NOT NULL,
            location TEXT,
            latitude REAL,
            longitude REAL,
            disaster_type TEXT,
            severity_score INTEGER,
            severity_label TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TIMESTAMP DEFAULT NOW()
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            created_at TIMESTAMP DEFAULT NOW()
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

def init_incident_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id SERIAL PRIMARY KEY,
            ticket_id TEXT UNIQUE,
            user_id INTEGER REFERENCES users(id),
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT,
            latitude REAL,
            longitude REAL,
            priority TEXT NOT NULL,
            sla_minutes INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Reported',
            master_id INTEGER REFERENCES incidents(id),
            created_at TIMESTAMP DEFAULT NOW(),
            resolved_at TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS incident_tasks (
            id SERIAL PRIMARY KEY,
            incident_id INTEGER REFERENCES incidents(id) ON DELETE CASCADE,
            department TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            updated_at TIMESTAMP DEFAULT NOW()
        )
    """)
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS department TEXT")
    cur.execute("ALTER TABLE incident_tasks ADD COLUMN IF NOT EXISTS team TEXT")
    cur.execute("ALTER TABLE incident_tasks ADD COLUMN IF NOT EXISTS note TEXT")
    cur.execute("ALTER TABLE incident_tasks ADD COLUMN IF NOT EXISTS outcome TEXT")
    cur.execute("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS photo TEXT")

    # --- notifications: contact details and channel preferences ---
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS n_sms BOOLEAN NOT NULL DEFAULT TRUE")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS n_whatsapp BOOLEAN NOT NULL DEFAULT TRUE")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS n_email BOOLEAN NOT NULL DEFAULT TRUE")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS n_call BOOLEAN NOT NULL DEFAULT TRUE")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS home_lat REAL")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS home_lng REAL")
    # Old tasks must not trigger a flood of SLA alerts the first time: mark them as already alerted
    cur.execute("ALTER TABLE incident_tasks ADD COLUMN IF NOT EXISTS sla_alerted BOOLEAN")
    cur.execute("UPDATE incident_tasks SET sla_alerted = TRUE WHERE sla_alerted IS NULL")
    cur.execute("ALTER TABLE incident_tasks ALTER COLUMN sla_alerted SET DEFAULT FALSE")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            severity TEXT NOT NULL,
            audience TEXT NOT NULL,
            department TEXT,
            channels TEXT NOT NULL,
            audio_url TEXT,
            center_lat REAL,
            center_lng REAL,
            radius_km REAL,
            created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMP DEFAULT NOW(),
            targets INTEGER DEFAULT 0,
            sent INTEGER DEFAULT 0,
            failed INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'sending'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS notification_log (
            id SERIAL PRIMARY KEY,
            created_at TIMESTAMP DEFAULT NOW(),
            channel TEXT,
            recipient TEXT,
            user_id INTEGER,
            kind TEXT,
            subject TEXT,
            body TEXT,
            status TEXT,
            error TEXT,
            alert_id INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS volunteers (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            department TEXT NOT NULL,
            area TEXT,
            phone TEXT NOT NULL,
            skills TEXT,
            availability TEXT,
            message TEXT,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT NOW(),
            UNIQUE (user_id, department)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS facilities (
            id SERIAL PRIMARY KEY,
            department TEXT NOT NULL,
            name TEXT NOT NULL,
            ftype TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            phone TEXT,
            capacity INTEGER,
            note TEXT,
            created_at TIMESTAMP DEFAULT NOW()
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            skey TEXT PRIMARY KEY,
            svalue TEXT
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

@app.route("/")
def home():
    # Live numbers + latest emergency alert for the public home page (never crashes the page)
    stats = {"total": 0, "resolved": 0, "open": 0, "volunteers": 0}
    broadcasts = []
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE status = 'Resolved') FROM incidents WHERE master_id IS NULL")
            total, resolved = cur.fetchone()
            stats.update(total=total, resolved=resolved, open=total - resolved)
            cur.execute("SELECT COUNT(*) FROM volunteers WHERE status = 'Approved'")
            stats["volunteers"] = cur.fetchone()[0]
        except Exception:
            conn.rollback()
        try:
            cur.execute("SELECT title, message, severity FROM alerts WHERE created_at > NOW() - INTERVAL '24 hours' "
                        "ORDER BY id DESC LIMIT 2")
            broadcasts = cur.fetchall()
        except Exception:
            conn.rollback()
        cur.close()
        conn.close()
    except Exception:
        pass
    return render_template("home.html", stats=stats, broadcasts=broadcasts)

@app.route("/uploads/<path:filename>")
@login_required()
def uploads(filename):
    return send_from_directory(UPLOAD_DIR, filename)

@app.route("/report")
@login_required()
def report():
    # The old fixed-zone form is removed. Reports now use the live location form.
    return redirect("/incident/new")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, name, email, password_hash, role, department FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()

        if not user or not bcrypt.check_password_hash(user[3], password):
            return render_template("login.html", error=_t("err_invalid_login", current_lang()))

        # keep the chosen language across login
        lang = session.get("lang")
        session.clear()
        if lang:
            session["lang"] = lang

        session["user_id"] = user[0]
        session["user_name"] = user[1]
        session["user_email"] = user[2]
        session["role"] = user[4]
        session["department"] = user[5]

        if user[4] == "admin":
            return redirect("/admin")
        if user[4] == "department":
            return redirect("/department")
        return redirect("/dashboard")

    return render_template("login.html")

@app.route("/logout")
def logout():
    lang = session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    return redirect("/login")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        gender = request.form.get("gender")
        if gender not in ("male", "female"):
            gender = None

        password_hash = bcrypt.generate_password_hash(password).decode("utf-8")

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO users (name, email, password_hash, gender) VALUES (%s, %s, %s, %s)",
                (name, email, password_hash, gender)
            )
            conn.commit()
            cur.close()
            conn.close()
            return redirect("/login")
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            cur.close()
            conn.close()
            return render_template("register.html", error=_t("err_email_exists", current_lang()))

    return render_template("register.html")

@app.route("/forgot-password")
def forgot_password():
    return render_template("forgot_password.html")

@app.route("/map")
@login_required()
def live_map():
    return render_template("map.html", departments=DEPARTMENTS, dept_style=DEPT_STYLE)


@app.route("/api/live-map")
@login_required()
def live_map_api():
    role = session.get("role")
    dept = session.get("department") if role == "department" else None
    conn = get_db_connection()
    cur = conn.cursor()
    base = """
        SELECT i.id, i.ticket_id, i.category, i.description, i.location, i.latitude, i.longitude,
               i.priority, COALESCE(m.status, i.status), i.photo, COALESCE(i.master_id, i.id),
               EXTRACT(EPOCH FROM (NOW() - i.created_at))
        FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
        WHERE i.latitude IS NOT NULL AND i.longitude IS NOT NULL
    """
    if role == "user":
        # Citizens only see their own reports
        cur.execute(base + " AND i.user_id = %s ORDER BY i.created_at DESC LIMIT 50", (session["user_id"],))
    elif role == "department":
        # Department officers only see incidents routed to their department
        cur.execute(base + """ AND i.master_id IS NULL AND EXISTS (
                        SELECT 1 FROM incident_tasks t WHERE t.incident_id = i.id AND t.department = %s)
                        ORDER BY i.created_at DESC LIMIT 300""", (dept,))
    else:
        cur.execute(base + " AND i.master_id IS NULL ORDER BY i.created_at DESC LIMIT 300")
    rows = cur.fetchall()

    tasks_by = {}
    roots = list({r[10] for r in rows})
    if roots:
        cur.execute("SELECT incident_id, department, status, team FROM incident_tasks "
                    "WHERE incident_id = ANY(%s) ORDER BY id", (roots,))
        for iid, d, s, t in cur.fetchall():
            tasks_by.setdefault(iid, []).append({"department": d, "status": s, "team": t})

    facilities = fetch_facilities(cur, dept)
    cur.close()
    conn.close()

    incidents = [{
        "ticket": r[1], "category": CATEGORIES.get(r[2], CATEGORIES["other"])["label"],
        "description": r[3], "location": r[4], "lat": r[5], "lng": r[6], "priority": r[7],
        "status": r[8], "photo": ("/uploads/" + r[9]) if r[9] else None,
        "age_sec": float(r[11]), "tasks": tasks_by.get(r[10], []),
    } for r in rows]
    return jsonify(incidents=incidents, facilities=facilities)

@app.route("/dashboard")
@login_required(roles=["user", "admin", "department"])
def dashboard():
    # Department officers go to their own department dashboard
    if session.get("role") == "department":
        return redirect("/department")
    # Admin: district command center (all cases, department-wise)
    if session.get("role") == "admin":
        return render_template("admin_command.html", departments=DEPARTMENTS, dept_style=DEPT_STYLE)

    uid = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT COUNT(*), COUNT(*) FILTER (WHERE COALESCE(m.status, i.status) = 'Resolved')
        FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
        WHERE i.user_id = %s
    """, (uid,))
    total, resolved = cur.fetchone()

    cur.execute("""
        SELECT i.ticket_id, i.category, i.priority, COALESCE(m.status, i.status),
               i.created_at, COALESCE(i.master_id, i.id)
        FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
        WHERE i.user_id = %s ORDER BY i.created_at DESC LIMIT 5
    """, (uid,))
    recent_rows = cur.fetchall()

    tasks_by_incident = {}
    root_ids = [r[5] for r in recent_rows]
    if root_ids:
        cur.execute("SELECT incident_id, department, status FROM incident_tasks "
                    "WHERE incident_id = ANY(%s) ORDER BY id", (root_ids,))
        for inc_id, dept, status in cur.fetchall():
            tasks_by_incident.setdefault(inc_id, []).append((dept, status))

    recent = [{"ticket": r[0], "category": r[1], "priority": r[2], "status": r[3],
               "created": r[4], "tasks": tasks_by_incident.get(r[5], [])} for r in recent_rows]

    cur.execute("""
        SELECT category, location, priority, created_at FROM incidents
        WHERE master_id IS NULL AND status <> 'Resolved' AND priority IN ('Critical', 'High')
          AND created_at > NOW() - INTERVAL '24 hours'
        ORDER BY created_at DESC LIMIT 5
    """)
    alerts = cur.fetchall()

    cur.execute("SELECT department, status FROM volunteers WHERE user_id = %s ORDER BY created_at DESC", (uid,))
    volunteer_regs = cur.fetchall()

    announcement = get_settings(cur)["announcement"]

    # Admin broadcast alerts of the last 24 hours + does the citizen have a mobile number saved?
    cur.execute("SELECT title, message, severity FROM alerts WHERE created_at > NOW() - INTERVAL '24 hours' "
                "AND audience IN ('all', 'citizens') ORDER BY id DESC LIMIT 3")
    broadcasts = cur.fetchall()
    cur.execute("SELECT phone FROM users WHERE id = %s", (uid,))
    has_phone = bool((cur.fetchone() or [None])[0])

    cur.close()
    conn.close()
    return render_template("citizen_dashboard.html", total=total, resolved=resolved,
                           open_count=total - resolved, recent=recent, alerts=alerts,
                           volunteer_regs=volunteer_regs, categories=CATEGORIES, dept_style=DEPT_STYLE,
                           announcement=announcement, broadcasts=broadcasts, has_phone=has_phone)

@app.route("/admin")
@login_required(roles=["admin"])
def admin():
    return render_template("admin.html", departments=DEPARTMENTS, dept_style=DEPT_STYLE,
                           ftypes=FACILITY_TYPES)

@app.route("/simulation")
@login_required(roles=["admin"])
def simulation():
    return render_template("simulation.html")

# ====================== D-ICERS: INCIDENT ROUTING ======================

@app.route("/incident/new", methods=["GET", "POST"])
@login_required()
def incident_new():
    if request.method == "POST":
        def fail(msg):
            return render_template("incident_new.html", categories=CATEGORIES, error=msg), 400

        description = request.form["description"].strip()
        category = request.form.get("category") or classify_text(description) or "other"
        priority = compute_priority(category, "injured" in request.form, "sensitive" in request.form)

        try:
            lat = float(request.form["lat"])
            lng = float(request.form["lng"])
        except (KeyError, TypeError, ValueError):
            return fail("Please set the incident location (use GPS or tap on the map).")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return fail("Invalid location.")

        try:
            photo = save_photo(request.files.get("photo"))
        except ValueError as e:
            return fail(str(e))

        location = request.form.get("landmark", "").strip() or f"{lat:.5f}, {lng:.5f}"

        conn = get_db_connection()
        cur = conn.cursor()

        cfg = get_settings(cur)
        radius_deg = int(cfg["dup_radius_m"]) / 111000.0
        window_hours = int(cfg["dup_window_hours"])
        sla_minutes = int(cfg["sla_" + priority.lower()])

        # Duplicate detection: same category, within the configured radius and time window, still open
        cur.execute("""
            SELECT id FROM incidents
            WHERE master_id IS NULL AND category = %s AND status <> 'Resolved'
              AND created_at > NOW() - (%s * INTERVAL '1 hour')
              AND ABS(latitude - %s) < %s AND ABS(longitude - %s) < %s
            ORDER BY id LIMIT 1
        """, (category, window_hours, lat, radius_deg, lng, radius_deg))
        master = cur.fetchone()
        master_id = master[0] if master else None

        cur.execute("""
            INSERT INTO incidents (user_id, category, description, location, latitude, longitude,
                                   priority, sla_minutes, master_id, photo)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """, (session["user_id"], category, description, location, lat, lng,
              priority, sla_minutes, master_id, photo))
        new_id = cur.fetchone()[0]
        ticket = f"INC-DIST-{datetime.now().year}-{new_id:06d}"
        cur.execute("UPDATE incidents SET ticket_id = %s WHERE id = %s", (ticket, new_id))

        # Only a master incident creates department tasks; duplicates link to it
        if master_id is None:
            for dept in CATEGORIES[category]["departments"]:
                cur.execute("INSERT INTO incident_tasks (incident_id, department) VALUES (%s, %s)",
                            (new_id, dept))
        conn.commit()
        cur.close()
        conn.close()

        # SMS / WhatsApp / email / call to the departments and a confirmation to the citizen
        notify.on_incident_created(get_db_connection, new_id)
        return redirect(f"/track?ticket={ticket}")

    return render_template("incident_new.html", categories=CATEGORIES)


@app.route("/track")
def track():
    ticket = request.args.get("ticket", "").strip().upper()
    incident, tasks = None, []
    if ticket:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT i.ticket_id, i.category, i.description, i.location, i.priority,
                   COALESCE(m.status, i.status), i.created_at,
                   COALESCE(i.master_id, i.id), i.master_id IS NOT NULL
            FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
            WHERE i.ticket_id = %s
        """, (ticket,))
        incident = cur.fetchone()
        if incident:
            cur.execute("SELECT department, status, updated_at, team, outcome, note FROM incident_tasks "
                        "WHERE incident_id = %s ORDER BY id", (incident[7],))
            tasks = cur.fetchall()
        cur.close()
        conn.close()
    return render_template("track.html", ticket=ticket, incident=incident, tasks=tasks,
                           categories=CATEGORIES)


@app.route("/my-reports")
@login_required()
def my_reports():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT i.ticket_id, i.category, i.description, i.priority, COALESCE(m.status, i.status), i.created_at
        FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
        WHERE i.user_id = %s ORDER BY i.created_at DESC
    """, (session["user_id"],))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("my_reports.html", rows=rows, categories=CATEGORIES)


def _current_dept():
    if session.get("role") == "department":
        return session.get("department")
    return request.args.get("dept") or None


@app.route("/department")
@login_required(roles=["department", "admin"])
def department_dashboard():
    dept = _current_dept()
    return render_template("department.html", dept=dept or "All Departments", selected=dept or "",
                           departments=DEPARTMENTS, teams=DEPT_TEAMS, default_teams=DEFAULT_TEAMS,
                           ftypes=FACILITY_TYPES, dept_style=DEPT_STYLE)


@app.route("/department/api/tasks")
@login_required(roles=["department", "admin"])
def department_api():
    dept = _current_dept()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT t.id, i.ticket_id, i.category, i.description, i.location, i.latitude, i.longitude,
               i.priority, t.status, i.created_at, t.department, t.team, t.note,
               EXTRACT(EPOCH FROM (i.created_at + i.sla_minutes * INTERVAL '1 minute' - NOW())) / 60,
               EXTRACT(EPOCH FROM (t.updated_at - i.created_at)) / 60,
               (SELECT ARRAY_AGG(p.photo ORDER BY p.id) FROM incidents p
                WHERE (p.id = i.id OR p.master_id = i.id) AND p.photo IS NOT NULL),
               t.outcome
        FROM incident_tasks t JOIN incidents i ON i.id = t.incident_id
        WHERE (%s::text IS NULL OR t.department = %s)
        ORDER BY (t.status = 'Resolved'), i.created_at DESC
        LIMIT 300
    """, (dept, dept))
    rows = cur.fetchall()
    facs_by_dept = {}
    for f in fetch_facilities(cur):
        facs_by_dept.setdefault(f["department"], []).append(f)
    cur.close()
    conn.close()

    tasks, resolved_minutes = [], []
    for r in rows:
        station = None
        if r[5] is not None and r[6] is not None:
            near = nearest_facilities(facs_by_dept.get(r[10], []), r[5], r[6], 1)
            station = near[0] if near else None
        resolved = r[8] == "Resolved"
        if resolved:
            resolved_minutes.append(float(r[14]))
        steps, outcomes = get_playbook(r[10], r[2])
        tasks.append({
            "id": r[0], "ticket": r[1], "category": CATEGORIES.get(r[2], CATEGORIES["other"])["label"],
            "description": r[3], "location": r[4], "lat": r[5], "lng": r[6], "priority": r[7],
            "status": r[8], "created": r[9].strftime("%d %b, %I:%M %p"), "department": r[10],
            "team": r[11], "note": r[12],
            "sla_left": None if resolved else float(r[13]),
            "breached": (not resolved) and float(r[13]) < 0,
            "station": station,
            "photos": ["/uploads/" + p for p in (r[15] or [])],
            "outcome": r[16], "checklist": steps, "outcomes": outcomes,
        })
    stats = {
        "new": sum(1 for t in tasks if t["status"] == "Pending"),
        "active": sum(1 for t in tasks if t["status"] not in ("Pending", "Resolved")),
        "resolved": len(resolved_minutes),
        "breached": sum(1 for t in tasks if t["breached"]),
        "avg_resolution": round(sum(resolved_minutes) / len(resolved_minutes)) if resolved_minutes else None,
    }
    return jsonify(tasks=tasks, stats=stats)


@app.route("/department/task/<int:task_id>/status", methods=["POST"])
@login_required(roles=["department", "admin"])
def update_task_status(task_id):
    new_status = request.form.get("status")
    team = request.form.get("team") or None
    note = request.form.get("note") or None
    outcome = request.form.get("outcome") or None
    if new_status not in STATUS_FLOW:
        return "Invalid status", 400
    if new_status == "Team Assigned" and not team:
        return "Please select a team first.", 400

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT incident_id, department FROM incident_tasks WHERE id = %s", (task_id,))
    task = cur.fetchone()
    if not task:
        cur.close(); conn.close()
        return "Task not found", 404
    if session.get("role") == "department" and task[1] != session.get("department"):
        cur.close(); conn.close()
        return "Access denied: not your department's task.", 403

    if new_status == "Resolved":
        if outcome not in get_outcomes(task[1]):
            cur.close(); conn.close()
            return "Please select a resolution outcome.", 400
    else:
        outcome = None

    cur.execute("UPDATE incident_tasks SET status = %s, team = COALESCE(%s, team), "
                "note = COALESCE(%s, note), outcome = COALESCE(%s, outcome), updated_at = NOW() WHERE id = %s",
                (new_status, team, note, outcome, task_id))
    # Roll the department statuses up into one overall incident status
    cur.execute("SELECT COUNT(*) FILTER (WHERE status = 'Resolved'), COUNT(*), "
                "COUNT(*) FILTER (WHERE status <> 'Pending') FROM incident_tasks WHERE incident_id = %s", (task[0],))
    resolved, total, started = cur.fetchone()
    if resolved == total:
        cur.execute("UPDATE incidents SET status = 'Resolved', resolved_at = NOW() WHERE id = %s", (task[0],))
    elif started:
        cur.execute("UPDATE incidents SET status = 'Active' WHERE id = %s", (task[0],))
    conn.commit()
    cur.close()
    conn.close()

    # Tell the citizen(s) who reported this incident
    notify.on_status_change(get_db_connection, task_id)
    return jsonify(ok=True)


@app.route("/department/task/<int:task_id>/backup", methods=["POST"])
@login_required(roles=["department", "admin"])
def request_backup(task_id):
    target = request.form.get("department")
    reason = (request.form.get("reason") or "").strip()
    if target not in DEPARTMENTS:
        return "Invalid department", 400

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT incident_id, department FROM incident_tasks WHERE id = %s", (task_id,))
    task = cur.fetchone()
    if not task:
        cur.close(); conn.close()
        return "Task not found", 404
    if session.get("role") == "department" and task[1] != session.get("department"):
        cur.close(); conn.close()
        return "Access denied: not your department's task.", 403
    if target == task[1]:
        cur.close(); conn.close()
        return "Choose a different department.", 400

    cur.execute("SELECT 1 FROM incident_tasks WHERE incident_id = %s AND department = %s", (task[0], target))
    if cur.fetchone():
        cur.close(); conn.close()
        return f"{target} is already assigned to this incident.", 400

    cur.execute("INSERT INTO incident_tasks (incident_id, department, note) VALUES (%s, %s, %s)",
                (task[0], target, f"Backup requested by {task[1]}: {reason or 'no reason given'}"))
    conn.commit()
    cur.close()
    conn.close()

    # Tell the officers of the department that was asked for backup
    notify.on_backup(get_db_connection, task[0], target, task[1], reason)
    return jsonify(ok=True)

# ====================== D-ICERS: VOLUNTEERS ======================

@app.route("/volunteer", methods=["GET", "POST"])
@login_required()
def volunteer():
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == "POST":
        dept = request.form.get("department")
        phone = request.form.get("phone", "").strip()
        if dept not in DEPARTMENTS:
            cur.close(); conn.close()
            return "Invalid department", 400
        if not (phone.isdigit() and len(phone) == 10):
            cur.close(); conn.close()
            return "Enter a valid 10-digit phone number.", 400
        cur.execute("""
            INSERT INTO volunteers (user_id, department, area, phone, skills, availability, message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id, department) DO UPDATE SET
                area = EXCLUDED.area, phone = EXCLUDED.phone, skills = EXCLUDED.skills,
                availability = EXCLUDED.availability, message = EXCLUDED.message, status = 'Pending'
        """, (session["user_id"], dept, request.form.get("area", "").strip()[:100], phone,
              request.form.get("skills", "").strip(), request.form.get("availability"),
              request.form.get("message", "").strip()))
        conn.commit()
        cur.close()
        conn.close()
        return redirect("/volunteer?done=1")

    cur.execute("SELECT id, department, area, availability, status, created_at FROM volunteers "
                "WHERE user_id = %s ORDER BY created_at DESC", (session["user_id"],))
    mine = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("volunteer.html", departments=DEPARTMENTS,
                           availability=AVAILABILITY, mine=mine, done=request.args.get("done"))


@app.route("/volunteer/<int:vid>/withdraw", methods=["POST"])
@login_required()
def volunteer_withdraw(vid):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM volunteers WHERE id = %s AND user_id = %s", (vid, session["user_id"]))
    conn.commit()
    cur.close()
    conn.close()
    return redirect("/volunteer")


@app.route("/department/volunteers")
@login_required(roles=["department", "admin"])
def department_volunteers():
    dept = _current_dept()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT v.id, u.name, v.phone, v.department, v.area, v.skills, v.availability,
               v.message, v.status, v.created_at
        FROM volunteers v JOIN users u ON u.id = v.user_id
        WHERE (%s::text IS NULL OR v.department = %s)
        ORDER BY (v.status = 'Pending') DESC, v.created_at DESC
    """, (dept, dept))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("department_volunteers.html", rows=rows, dept=dept or "All Departments",
                           selected=dept or "", departments=DEPARTMENTS)


@app.route("/department/volunteers/<int:vid>/status", methods=["POST"])
@login_required(roles=["department", "admin"])
def update_volunteer_status(vid):
    new_status = request.form.get("status")
    if new_status not in ("Approved", "Rejected", "Pending"):
        return "Invalid status", 400
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT department FROM volunteers WHERE id = %s", (vid,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return "Volunteer not found", 404
    if session.get("role") == "department" and row[0] != session.get("department"):
        cur.close(); conn.close()
        return "Access denied: not your department's volunteer.", 403
    cur.execute("UPDATE volunteers SET status = %s WHERE id = %s", (new_status, vid))
    conn.commit()
    cur.close()
    conn.close()
    back = request.form.get("dept")
    return redirect("/department/volunteers" + (f"?dept={back}" if back else ""))

# ====================== D-ICERS: RESOURCES ======================

def init_resources_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS resources (
            id SERIAL PRIMARY KEY,
            department TEXT NOT NULL,
            icon TEXT,
            name TEXT NOT NULL,
            total INTEGER NOT NULL DEFAULT 0,
            available INTEGER NOT NULL DEFAULT 0,
            note TEXT,
            updated_at TIMESTAMP DEFAULT NOW(),
            UNIQUE (department, name)
        )
    """)
    for dept, items in DEFAULT_RESOURCES.items():
        for icon, name, total, available, note in items:
            cur.execute("""
                INSERT INTO resources (department, icon, name, total, available, note)
                VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (department, name) DO NOTHING
            """, (dept, icon, name, total, available, note))
    conn.commit()
    cur.close()
    conn.close()


@app.route("/api/resources")
@login_required(roles=["department", "admin"])
def resources_api():
    # Department officers only see their own department's resources
    if session.get("role") == "department":
        dept = session.get("department")
    else:
        dept = request.args.get("dept") or None
    if dept and dept not in DEPARTMENTS:
        return jsonify(departments=[]), 400
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, department, icon, name, total, available, note, updated_at
        FROM resources WHERE (%s::text IS NULL OR department = %s) ORDER BY id
    """, (dept, dept))
    rows = cur.fetchall()
    cur.execute("""
        SELECT department, COUNT(*) FROM volunteers
        WHERE status = 'Approved' AND (%s::text IS NULL OR department = %s) GROUP BY department
    """, (dept, dept))
    vols = dict(cur.fetchall())
    cur.close()
    conn.close()

    groups = {d: [] for d in DEPARTMENTS if not dept or d == dept}
    for r in rows:
        if r[1] in groups:
            groups[r[1]].append({
                "id": r[0], "icon": r[2], "name": r[3], "total": r[4], "available": r[5],
                "note": r[6] or "", "updated": r[7].strftime("%d %b, %I:%M %p"), "readonly": False,
            })
    result = []
    for d, items in groups.items():
        n = vols.get(d, 0)
        items.append({"id": None, "icon": "🙋", "name": "Approved Volunteers", "total": n, "available": n,
                      "note": "Citizens registered and approved by this department",
                      "updated": None, "readonly": True})
        result.append({"department": d, "items": items})
    return jsonify(departments=result)


@app.route("/department/resource/<int:rid>/update", methods=["POST"])
@login_required(roles=["department", "admin"])
def update_resource(rid):
    try:
        available = int(request.form["available"])
        total_raw = request.form.get("total")
        total = int(total_raw) if total_raw not in (None, "") else None
    except (KeyError, ValueError):
        return "Enter valid numbers.", 400

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT department, total, note FROM resources WHERE id = %s", (rid,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return "Resource not found", 404
    if session.get("role") == "department" and row[0] != session.get("department"):
        cur.close(); conn.close()
        return "Access denied: not your department's resource.", 403

    new_total = total if total is not None else row[1]
    if not (0 <= new_total <= 100000 and 0 <= available <= new_total):
        cur.close(); conn.close()
        return "Available must be between 0 and the total.", 400
    note = request.form.get("note")
    new_note = row[2] if note is None else (note.strip()[:200] or None)

    cur.execute("UPDATE resources SET total = %s, available = %s, note = %s, updated_at = NOW() WHERE id = %s",
                (new_total, available, new_note, rid))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify(ok=True)

# ====================== D-ICERS: FACILITIES (stations / shelters) ======================

@app.route("/api/facilities")
@login_required()
def facilities_api():
    dept = request.args.get("dept") or None
    if dept and dept not in DEPARTMENTS:
        return jsonify(facilities=[]), 400
    conn = get_db_connection()
    cur = conn.cursor()
    facs = fetch_facilities(cur, dept)
    cur.close()
    conn.close()
    return jsonify(facilities=facs)


@app.route("/department/facility/add", methods=["POST"])
@login_required(roles=["department", "admin"])
def add_facility():
    if session.get("role") == "department":
        dept = session.get("department")
    else:
        dept = request.form.get("department")
    if dept not in DEPARTMENTS:
        return "Select a department first.", 400

    name = (request.form.get("name") or "").strip()[:100]
    ftype = request.form.get("ftype")
    if not name:
        return "Enter a name.", 400
    if ftype not in FACILITY_TYPES.get(dept, []):
        return "Select a valid facility type.", 400
    try:
        lat = float(request.form["lat"])
        lng = float(request.form["lng"])
    except (KeyError, ValueError):
        return "Pick the location on the map first.", 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return "Invalid location.", 400

    phone = (request.form.get("phone") or "").strip()[:20]
    if phone and not all(c.isdigit() or c in "+- " for c in phone):
        return "Invalid phone number.", 400
    capacity = None
    cap_raw = (request.form.get("capacity") or "").strip()
    if cap_raw:
        try:
            capacity = int(cap_raw)
        except ValueError:
            return "Capacity must be a number.", 400
        if not (0 <= capacity <= 100000):
            return "Invalid capacity.", 400
    note = (request.form.get("note") or "").strip()[:200] or None

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO facilities (department, name, ftype, latitude, longitude, phone, capacity, note)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """, (dept, name, ftype, lat, lng, phone or None, capacity, note))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify(ok=True)


@app.route("/department/facility/<int:fid>/delete", methods=["POST"])
@login_required(roles=["department", "admin"])
def delete_facility(fid):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT department FROM facilities WHERE id = %s", (fid,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return "Facility not found", 404
    if session.get("role") == "department" and row[0] != session.get("department"):
        cur.close(); conn.close()
        return "Access denied: not your department's facility.", 403
    cur.execute("DELETE FROM facilities WHERE id = %s", (fid,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify(ok=True)


@app.route("/api/my-cases")
@login_required(roles=["user"])
def my_cases_api():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT i.ticket_id, i.category, i.description, i.latitude, i.longitude,
               COALESCE(m.status, i.status), COALESCE(i.master_id, i.id)
        FROM incidents i LEFT JOIN incidents m ON m.id = i.master_id
        WHERE i.user_id = %s AND i.latitude IS NOT NULL
        ORDER BY i.created_at DESC LIMIT 10
    """, (session["user_id"],))
    cases = cur.fetchall()

    depts_by = {}
    root_ids = [c[6] for c in cases]
    if root_ids:
        cur.execute("SELECT incident_id, department FROM incident_tasks "
                    "WHERE incident_id = ANY(%s) ORDER BY id", (root_ids,))
        for iid, d in cur.fetchall():
            depts_by.setdefault(iid, []).append(d)

    facs_by_dept = {}
    for f in fetch_facilities(cur):
        facs_by_dept.setdefault(f["department"], []).append(f)
    cur.close()
    conn.close()

    out = []
    for c in cases:
        depts = list(dict.fromkeys(depts_by.get(c[6], [])))
        out.append({
            "ticket": c[0], "category": CATEGORIES.get(c[1], CATEGORIES["other"])["label"],
            "description": c[2], "lat": c[3], "lng": c[4], "status": c[5],
            "groups": [{"department": d,
                        "facilities": nearest_facilities(facs_by_dept.get(d, []), c[3], c[4], 3)} for d in depts],
        })
    return jsonify(cases=out)

# ====================== D-ICERS: ADMIN PANEL + NOTIFICATIONS ======================

admin_only = login_required(roles=["admin"])

register_admin_api(
    app,
    get_db=get_db_connection,
    admin_only=admin_only,
    bcrypt=bcrypt,
    upload_dir=UPLOAD_DIR,
    categories=CATEGORIES,
    departments=DEPARTMENTS,
    default_settings=DEFAULT_SETTINGS,
    get_settings=get_settings,
)

register_notify_routes(
    app,
    get_db=get_db_connection,
    login_required=login_required,
    admin_only=admin_only,
    departments=DEPARTMENTS,
)

# ====================== D-ICERS: WOMEN SAFETY (anonymous cyber-crime reports) ======================

women_cell.register(app, get_db=get_db_connection, login_required=login_required)

if __name__ == "__main__":
    DEBUG = True
    init_db()
    init_incident_db()
    init_resources_db()
    women_cell.init_db(get_db_connection)   # adds users.gender + women_reports tables
    # Background check that alerts officers when a task crosses its SLA time.
    # With debug=True Flask runs twice, so start it only in the reloaded process.
    if (not DEBUG) or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        notify.start_scheduler(get_db_connection)
    app.run(debug=DEBUG)