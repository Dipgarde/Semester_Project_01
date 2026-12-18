import notify
from flask import jsonify, redirect, render_template, request, session

SEVERITIES = ("Advisory", "Warning", "Emergency")
AUDIENCES = ("all", "citizens", "departments", "department")


def register(app, *, get_db, login_required, admin_only, departments):

    # ====================== Every user: notification settings ======================

    @app.route("/notifications/settings", methods=["GET", "POST"])
    @login_required()
    def notify_settings():
        uid = session["user_id"]
        conn = get_db()
        cur = conn.cursor()
        error = None
        if request.method == "POST":
            raw = request.form.get("phone", "").strip()
            phone = notify.normalize_phone(raw) if raw else ""
            try:
                lat = float(request.form["home_lat"]) if request.form.get("home_lat") else None
                lng = float(request.form["home_lng"]) if request.form.get("home_lng") else None
            except ValueError:
                lat = lng = None
            if raw and not phone:
                error = "Enter a valid mobile number (10 digits, or with country code like +91...)."
            else:
                cur.execute("""UPDATE users SET phone = %s, n_sms = %s, n_whatsapp = %s, n_email = %s, n_call = %s,
                               home_lat = %s, home_lng = %s WHERE id = %s""",
                            (phone or None, "n_sms" in request.form, "n_whatsapp" in request.form,
                             "n_email" in request.form, "n_call" in request.form, lat, lng, uid))
                conn.commit()
                cur.close(); conn.close()
                return redirect("/notifications/settings?saved=1")
        cur.execute("SELECT email, phone, n_sms, n_whatsapp, n_email, n_call, home_lat, home_lng FROM users WHERE id = %s", (uid,))
        u = cur.fetchone()
        cur.close()
        conn.close()
        return render_template("notify_settings.html", u=u, saved=request.args.get("saved"), error=error,
                               mode=notify.mode()), (400 if error else 200)

    @app.route("/notifications/test", methods=["POST"])
    @login_required()
    def notify_test():
        chans = [c for c in request.form.getlist("channels") if c in notify.CHANNELS]
        conn = get_db()
        cur = conn.cursor()
        users = notify._users(cur, "id = %s", (session["user_id"],))
        cur.close()
        conn.close()
        if not users or not chans:
            return jsonify(message="Select at least one channel."), 400
        u = users[0]
        for c in notify.PREF_COL.values():
            u[c] = True   # a test ignores the saved preferences
        text = "This is a test message from D-ICERS. Your notifications are working."
        jobs = notify.jobs_for_users([u], chans, "D-ICERS test message", text, text, text, "test")
        if not jobs:
            return jsonify(message="Nothing to send. Save your mobile number first (email needs no number)."), 400
        notify.dispatch(get_db, jobs)
        where = "really sent" if notify.mode() == "live" else "only recorded (dry mode)"
        return jsonify(message=f"{len(jobs)} test message(s) {where}.")

    # ====================== Admin: broadcast alerts ======================

    def parse_alert(form):
        title = form.get("title", "").strip()[:120]
        message = form.get("message", "").strip()[:600]
        severity = form.get("severity")
        audience = form.get("audience", "all")
        dept = form.get("department") or None
        channels = [c for c in form.getlist("channels") if c in notify.CHANNELS]
        audio_url = form.get("audio_url", "").strip()[:300]
        if not title or not message:
            return None, "Enter a title and a message."
        if severity not in SEVERITIES:
            return None, "Select a severity."
        if audience not in AUDIENCES or (audience == "department" and dept not in departments):
            return None, "Select a valid audience."
        if not channels:
            return None, "Select at least one channel."
        if audio_url and not audio_url.startswith(("http://", "https://")):
            return None, "The recorded audio link must start with http:// or https://"
        lat = lng = radius = None
        if form.get("area") == "radius":
            try:
                lat, lng, radius = float(form["lat"]), float(form["lng"]), float(form["radius_km"])
            except (KeyError, ValueError):
                return None, "Click on the map to set the center and enter a radius."
            if not (0.5 <= radius <= 500):
                return None, "Radius must be between 0.5 and 500 km."
        return {"title": title, "message": message, "severity": severity, "audience": audience,
                "department": dept if audience == "department" else None, "channels": channels,
                "audio_url": audio_url, "lat": lat, "lng": lng, "radius": radius}, None

    @app.route("/admin/alerts")
    @admin_only
    def admin_alerts_page():
        return render_template("admin_alerts.html", departments=departments)

    @app.route("/admin/api/alerts")
    @admin_only
    def admin_alerts_list():
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""SELECT id, title, severity, audience, department, channels, radius_km, targets, sent, failed,
                              status, created_at FROM alerts ORDER BY id DESC LIMIT 30""")
        alerts = [{"id": r[0], "title": r[1], "severity": r[2], "audience": r[3], "department": r[4],
                   "channels": r[5], "radius_km": r[6], "targets": r[7], "sent": r[8], "failed": r[9],
                   "status": r[10], "created": r[11].strftime("%d %b, %I:%M %p")} for r in cur.fetchall()]
        cur.execute("""SELECT created_at, channel, recipient, kind, status, error FROM notification_log
                       ORDER BY id DESC LIMIT 100""")
        log = [{"time": r[0].strftime("%d %b, %I:%M:%S %p"), "channel": r[1], "to": r[2], "kind": r[3],
                "status": r[4], "error": r[5] or ""} for r in cur.fetchall()]
        cur.close()
        conn.close()
        return jsonify(alerts=alerts, log=log, mode=notify.mode())

    @app.route("/admin/alerts/preview", methods=["POST"])
    @admin_only
    def admin_alerts_preview():
        a, err = parse_alert(request.form)
        if err:
            return err, 400
        conn = get_db()
        cur = conn.cursor()
        users, skipped = notify.audience_users(cur, a["audience"], a["department"], a["lat"], a["lng"], a["radius"])
        cur.close()
        conn.close()
        reach = notify.reach(users)
        return jsonify(people=len(users), skipped=skipped, reach={c: reach[c] for c in a["channels"]})

    @app.route("/admin/alerts/send", methods=["POST"])
    @admin_only
    def admin_alerts_send():
        a, err = parse_alert(request.form)
        if err:
            return err, 400
        conn = get_db()
        cur = conn.cursor()
        users, skipped = notify.audience_users(cur, a["audience"], a["department"], a["lat"], a["lng"], a["radius"])
        cur.execute("""INSERT INTO alerts (title, message, severity, audience, department, channels, audio_url,
                                           center_lat, center_lng, radius_km, created_by, targets, status)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'sending') RETURNING id""",
                    (a["title"], a["message"], a["severity"], a["audience"], a["department"], ",".join(a["channels"]),
                     a["audio_url"] or None, a["lat"], a["lng"], a["radius"], session["user_id"], len(users)))
        alert_id = cur.fetchone()[0]
        jobs = notify.alert_jobs(users, a, alert_id)
        if not jobs:
            cur.execute("UPDATE alerts SET status = 'done' WHERE id = %s", (alert_id,))
        conn.commit()
        cur.close()
        conn.close()
        notify.dispatch(get_db, jobs, alert_id)
        return jsonify(ok=True, people=len(users), messages=len(jobs), mode=notify.mode())