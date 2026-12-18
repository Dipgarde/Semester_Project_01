import os
import psycopg2
from flask import jsonify, request, session

ROLES = ("user", "department", "admin")


def register(app, *, get_db, admin_only, bcrypt, upload_dir, categories, departments,
             default_settings, get_settings):

    def remove_photos(photos):
        for p in photos:
            if p:
                try:
                    os.remove(os.path.join(upload_dir, os.path.basename(p)))
                except OSError:
                    pass

    def root_of(cur, iid):
        cur.execute("SELECT COALESCE(master_id, id) FROM incidents WHERE id = %s", (iid,))
        row = cur.fetchone()
        return row[0] if row else None

    def role_error(role, dept):
        if role not in ROLES:
            return "Invalid role."
        if role == "department" and dept not in departments:
            return "Select a department for a department officer."
        return None

    # ====================== REPORTS ======================

    @app.route("/admin/api/incidents")
    @admin_only
    def admin_incidents():
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT i.id, i.ticket_id, i.category, i.description, i.location, i.latitude, i.longitude,
                   i.priority, COALESCE(m.status, i.status), i.created_at, i.photo, m.ticket_id,
                   COALESCE(i.master_id, i.id), u.name, EXTRACT(EPOCH FROM (NOW() - i.created_at))
            FROM incidents i
            LEFT JOIN incidents m ON m.id = i.master_id
            LEFT JOIN users u ON u.id = i.user_id
            ORDER BY i.created_at DESC LIMIT 500
        """)
        rows = cur.fetchall()
        root_ids = list({r[12] for r in rows})
        tasks_by = {}
        if root_ids:
            cur.execute("SELECT incident_id, department, status, team, outcome FROM incident_tasks "
                        "WHERE incident_id = ANY(%s) ORDER BY id", (root_ids,))
            for iid, d, s, t, o in cur.fetchall():
                tasks_by.setdefault(iid, []).append({"department": d, "status": s, "team": t, "outcome": o})
        cur.close()
        conn.close()
        out = [{
            "id": r[0], "ticket": r[1], "category": categories.get(r[2], categories["other"])["label"],
            "description": r[3], "location": r[4], "lat": r[5], "lng": r[6], "priority": r[7],
            "status": r[8], "created": r[9].strftime("%d %b %Y, %I:%M %p"),
            "photo": ("/uploads/" + r[10]) if r[10] else None, "duplicate_of": r[11],
            "reporter": r[13] or "Deleted user", "age_sec": float(r[14]), "tasks": tasks_by.get(r[12], []),
        } for r in rows]
        return jsonify(incidents=out)

    @app.route("/admin/incident/<int:iid>/resolve", methods=["POST"])
    @admin_only
    def admin_incident_resolve(iid):
        conn = get_db()
        cur = conn.cursor()
        root = root_of(cur, iid)
        if root is None:
            cur.close(); conn.close()
            return "Incident not found", 404
        cur.execute("UPDATE incident_tasks SET status = 'Resolved', outcome = COALESCE(outcome, 'Closed by admin'), "
                    "updated_at = NOW() WHERE incident_id = %s AND status <> 'Resolved'", (root,))
        cur.execute("UPDATE incidents SET status = 'Resolved', resolved_at = NOW() WHERE id = %s", (root,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify(ok=True)

    @app.route("/admin/incident/<int:iid>/delete", methods=["POST"])
    @admin_only
    def admin_incident_delete(iid):
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT photo FROM incidents WHERE id = %s OR master_id = %s", (iid, iid))
        rows = cur.fetchall()
        if not rows:
            cur.close(); conn.close()
            return "Incident not found", 404
        cur.execute("DELETE FROM incidents WHERE master_id = %s", (iid,))
        cur.execute("DELETE FROM incidents WHERE id = %s", (iid,))
        conn.commit()
        cur.close()
        conn.close()
        remove_photos([r[0] for r in rows])
        return jsonify(ok=True)

    @app.route("/admin/incident/<int:iid>/add-department", methods=["POST"])
    @admin_only
    def admin_incident_add_department(iid):
        dept = request.form.get("department")
        if dept not in departments:
            return "Select a valid department.", 400
        conn = get_db()
        cur = conn.cursor()
        root = root_of(cur, iid)
        if root is None:
            cur.close(); conn.close()
            return "Incident not found", 404
        cur.execute("SELECT 1 FROM incident_tasks WHERE incident_id = %s AND department = %s", (root, dept))
        if cur.fetchone():
            cur.close(); conn.close()
            return f"{dept} is already assigned to this incident.", 400
        cur.execute("INSERT INTO incident_tasks (incident_id, department, note) VALUES (%s, %s, %s)",
                    (root, dept, "Added by admin"))
        cur.execute("UPDATE incidents SET status = 'Active', resolved_at = NULL WHERE id = %s AND status = 'Resolved'", (root,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify(ok=True)

    # ====================== USERS ======================

    @app.route("/admin/api/users")
    @admin_only
    def admin_users():
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT u.id, u.name, u.email, u.role, u.department, u.created_at,
                   (SELECT COUNT(*) FROM incidents WHERE user_id = u.id)
            FROM users u ORDER BY u.created_at DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify(users=[{
            "id": r[0], "name": r[1], "email": r[2], "role": r[3], "department": r[4],
            "joined": r[5].strftime("%d %b %Y"), "reports": r[6], "me": r[0] == session.get("user_id"),
        } for r in rows])

    @app.route("/admin/user/<int:uid>/role", methods=["POST"])
    @admin_only
    def admin_user_role(uid):
        if uid == session.get("user_id"):
            return "You cannot change your own role.", 400
        role = request.form.get("role")
        dept = request.form.get("department") or None
        err = role_error(role, dept)
        if err:
            return err, 400
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE users SET role = %s, department = %s WHERE id = %s",
                    (role, dept if role == "department" else None, uid))
        found = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        return (jsonify(ok=True)) if found else ("User not found", 404)

    @app.route("/admin/user/<int:uid>/delete", methods=["POST"])
    @admin_only
    def admin_user_delete(uid):
        if uid == session.get("user_id"):
            return "You cannot delete your own account.", 400
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE incidents SET user_id = NULL WHERE user_id = %s", (uid,))
        cur.execute("DELETE FROM users WHERE id = %s", (uid,))
        found = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        return (jsonify(ok=True)) if found else ("User not found", 404)

    @app.route("/admin/user/add", methods=["POST"])
    @admin_only
    def admin_user_add():
        name = (request.form.get("name") or "").strip()[:100]
        email = (request.form.get("email") or "").strip().lower()[:200]
        password = request.form.get("password") or ""
        role = request.form.get("role")
        dept = request.form.get("department") or None
        if not name or "@" not in email:
            return "Enter a name and a valid email.", 400
        if len(password) < 6:
            return "Password must be at least 6 characters.", 400
        err = role_error(role, dept)
        if err:
            return err, 400
        pw_hash = bcrypt.generate_password_hash(password).decode("utf-8")
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO users (name, email, password_hash, role, department) VALUES (%s, %s, %s, %s, %s)",
                        (name, email, pw_hash, role, dept if role == "department" else None))
            conn.commit()
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            cur.close(); conn.close()
            return "Email already registered.", 400
        cur.close()
        conn.close()
        return jsonify(ok=True)

    # ====================== RESOURCES ======================

    @app.route("/admin/resource/add", methods=["POST"])
    @admin_only
    def admin_resource_add():
        dept = request.form.get("department")
        name = (request.form.get("name") or "").strip()[:100]
        icon = (request.form.get("icon") or "📦").strip()[:8] or "📦"
        if dept not in departments or not name:
            return "Select a department and enter a name.", 400
        try:
            total = int(request.form.get("total", ""))
            available = int(request.form.get("available", ""))
        except ValueError:
            return "Enter valid numbers.", 400
        if not (0 <= available <= total <= 100000):
            return "Available must be between 0 and the total.", 400
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO resources (department, icon, name, total, available) VALUES (%s, %s, %s, %s, %s)",
                        (dept, icon, name, total, available))
            conn.commit()
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            cur.close(); conn.close()
            return "That resource already exists for this department.", 400
        cur.close()
        conn.close()
        return jsonify(ok=True)

    @app.route("/admin/resource/<int:rid>/delete", methods=["POST"])
    @admin_only
    def admin_resource_delete(rid):
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM resources WHERE id = %s", (rid,))
        found = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        return (jsonify(ok=True)) if found else ("Resource not found", 404)

    # ====================== VOLUNTEERS ======================

    @app.route("/admin/api/volunteers")
    @admin_only
    def admin_volunteers():
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT v.id, u.name, u.email, v.phone, v.department, v.area, v.skills, v.availability,
                   v.message, v.status, v.created_at
            FROM volunteers v JOIN users u ON u.id = v.user_id
            ORDER BY (v.status = 'Pending') DESC, v.created_at DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify(volunteers=[{
            "id": r[0], "name": r[1], "email": r[2], "phone": r[3], "department": r[4], "area": r[5] or "",
            "skills": r[6] or "", "availability": r[7] or "", "message": r[8] or "", "status": r[9],
            "created": r[10].strftime("%d %b %Y"),
        } for r in rows])

    @app.route("/admin/volunteer/<int:vid>/status", methods=["POST"])
    @admin_only
    def admin_volunteer_status(vid):
        status = request.form.get("status")
        if status not in ("Approved", "Rejected", "Pending"):
            return "Invalid status", 400
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE volunteers SET status = %s WHERE id = %s", (status, vid))
        found = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        return (jsonify(ok=True)) if found else ("Volunteer not found", 404)

    @app.route("/admin/volunteer/<int:vid>/delete", methods=["POST"])
    @admin_only
    def admin_volunteer_delete(vid):
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM volunteers WHERE id = %s", (vid,))
        found = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        return (jsonify(ok=True)) if found else ("Volunteer not found", 404)

    # ====================== SETTINGS ======================

    @app.route("/admin/api/settings")
    @admin_only
    def admin_settings_get():
        conn = get_db()
        cur = conn.cursor()
        cfg = get_settings(cur)
        cur.close()
        conn.close()
        return jsonify(settings=cfg)

    @app.route("/admin/settings", methods=["POST"])
    @admin_only
    def admin_settings_save():
        limits = {
            "sla_critical": (1, 100000), "sla_high": (1, 100000), "sla_medium": (1, 100000),
            "sla_low": (1, 100000), "dup_radius_m": (50, 5000), "dup_window_hours": (1, 72),
        }
        values = {}
        for key, (lo, hi) in limits.items():
            try:
                v = int(request.form.get(key, ""))
            except ValueError:
                return f"Enter a valid number for {key}.", 400
            if not (lo <= v <= hi):
                return f"{key} must be between {lo} and {hi}.", 400
            values[key] = str(v)
        values["announcement"] = (request.form.get("announcement") or "").strip()[:300]

        conn = get_db()
        cur = conn.cursor()
        for k, v in values.items():
            cur.execute("INSERT INTO settings (skey, svalue) VALUES (%s, %s) "
                        "ON CONFLICT (skey) DO UPDATE SET svalue = EXCLUDED.svalue", (k, v))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify(ok=True)