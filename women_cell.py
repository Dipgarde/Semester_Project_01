# women_cell.py  -  Women Safety (anonymous cyber-crime reports) for D-ICERS
import os
import uuid
from datetime import datetime, date
from urllib.parse import urlencode
from flask import render_template, request, redirect, session, send_from_directory, abort, jsonify
import notify

MAX_FILES = 5
STATUSES = ["New", "Under Review", "Action Taken", "Closed"]

CATS = {
    "blackmail":    ("Online Blackmail / Sextortion", "ऑनलाइन ब्लॅकमेल / सेक्सटॉर्शन"),
    "threat":       ("Online Threatening", "ऑनलाइन धमकी"),
    "banking":      ("Banking / UPI Fraud Threat", "बँकिंग / UPI फसवणूक व धमकी"),
    "social_abuse": ("Social Media Abuse / Defamation", "सोशल मीडियावरील शिवीगाळ / बदनामी"),
    "harassment":   ("Online Harassment", "ऑनलाइन छळ"),
    "fake_profile": ("Fake Profile / Photo Misuse", "बनावट प्रोफाइल / फोटोचा गैरवापर"),
    "stalking":     ("Cyber Stalking", "सायबर स्टॉकिंग"),
    "other":        ("Other Online Crime", "इतर ऑनलाइन गुन्हा"),
}

PLATFORMS = {
    "whatsapp":  ("WhatsApp", "WhatsApp"),
    "instagram": ("Instagram", "Instagram"),
    "facebook":  ("Facebook", "Facebook"),
    "telegram":  ("Telegram", "Telegram"),
    "sms":       ("SMS / Phone Call", "SMS / फोन कॉल"),
    "banking":   ("Banking / UPI App", "बँकिंग / UPI ॲप"),
    "email":     ("Email", "ईमेल"),
    "other":     ("Other", "इतर"),
}

WT = {
    "en": {
        "menu_women": "Women Safety (Anonymous)",
        "menu_women_cell": "Women Cyber Cell",
        "gender_q": "Are you male or female?",
        "male": "Male",
        "female": "Female",

        "ws_title": "Women Safety - Anonymous Report",
        "ws_intro": "Report online blackmail, threats, banking fraud threats, social media abuse or harassment. Police officers can NOT see your name, email or account. They only see a case code.",
        "ws_help_title": "In immediate danger?",
        "ws_help_body": "Call 112 (emergency) or 1091 / 181 (women helpline). For online money fraud call 1930 or report at cybercrime.gov.in.",
        "ws_category": "What happened?",
        "ws_platform": "Where did it happen?",
        "ws_select": "-- Select --",
        "ws_accused": "Details of the person (optional)",
        "ws_accused_ph": "Phone number, username, profile link or name, if you know it",
        "ws_date": "Date of incident (optional)",
        "ws_desc": "Describe what happened",
        "ws_desc_ph": "Write in your own words. Do not worry about spelling.",
        "ws_shots": "Screenshots (optional, up to 5)",
        "ws_shots_hint": "JPG, PNG or WEBP. Upload chats, threats, profile or payment screenshots.",
        "ws_share": "I allow police to contact me",
        "ws_phone": "Your 10-digit mobile number",
        "ws_submit": "Submit Anonymous Report",
        "ws_success": "Your report is submitted. Case code:",
        "ws_keep_code": "Keep this code. You can see the status below.",
        "ws_mine": "My Women Safety Reports",
        "ws_none": "No reports yet.",
        "ws_msg_police": "Message from Police",
        "ws_only_women": "This section is only for women.",
        "ws_need_gender": "Please select your gender to continue. This can be set only once.",
        "ws_save": "Save",
        "ws_max_files": "You can upload only 5 screenshots.",
        "ws_thread": "Messages",
        "ws_you": "You",
        "ws_reply_ph": "Write your reply to the police...",
        "ws_reply_btn": "Send reply",
        "ws_closed_note": "This case is closed. You cannot reply.",
        "err_cat": "Please select what happened.",
        "err_desc": "Please describe the incident (at least 10 characters).",
        "err_phone": "Enter a valid 10-digit mobile number or untick contact permission.",
        "err_date": "Incident date cannot be in the future.",
        "err_image": "Only JPG, PNG or WEBP screenshots are allowed.",

        "wc_title": "Women Cyber Cell",
        "wc_sub": "Anonymous cyber-crime complaints from women citizens",
        "wc_privacy": "Complainant identity is hidden. Contact number is shown only if the complainant allowed it.",
        "wc_all": "All",
        "wc_mine": "My cases",
        "wc_none": "No complaints found.",
        "wc_platform": "Platform",
        "wc_accused": "Accused details",
        "wc_incident_date": "Incident date",
        "wc_received": "Received",
        "wc_contact": "Contact (allowed)",
        "wc_no_contact": "Complainant did not share contact",
        "wc_shots": "Screenshots",
        "wc_no_shots": "No screenshots",
        "wc_message": "Message to complainant (she can see this)",
        "wc_update": "Update",
        "wc_assigned": "Assigned to",
        "wc_unassigned": "Not assigned",
        "wc_take": "Take case",
        "wc_takeover": "Take over",
        "wc_thread": "Conversation with complainant",
        "wc_no_msgs": "No messages yet.",
        "wc_from_police": "Police",
        "wc_from_citizen": "Complainant",
        "wc_awaiting": "Complainant replied",
        "wc_history": "Case history",
        "log_created": "Complaint received",
        "log_assigned": "took the case",
        "log_status": "changed the status",
        "log_message": "sent a message to the complainant",
        "log_reply": "Complainant replied",

        "st_New": "New",
        "st_Under Review": "Under Review",
        "st_Action Taken": "Action Taken",
        "st_Closed": "Closed",
    },
    "mr": {
        "menu_women": "महिला सुरक्षा (गोपनीय)",
        "menu_women_cell": "महिला सायबर कक्ष",
        "gender_q": "तुम्ही पुरुष आहात की महिला?",
        "male": "पुरुष",
        "female": "महिला",

        "ws_title": "महिला सुरक्षा - गोपनीय तक्रार",
        "ws_intro": "ऑनलाइन ब्लॅकमेल, धमकी, बँकिंग फसवणुकीची धमकी, सोशल मीडियावरील शिवीगाळ किंवा छळ याची तक्रार करा. पोलिस अधिकाऱ्यांना तुमचे नाव, ईमेल किंवा खाते दिसत नाही. त्यांना फक्त केस कोड दिसतो.",
        "ws_help_title": "तात्काळ धोका आहे का?",
        "ws_help_body": "112 (आपत्कालीन) किंवा 1091 / 181 (महिला हेल्पलाइन) वर कॉल करा. ऑनलाइन पैशांच्या फसवणुकीसाठी 1930 वर कॉल करा किंवा cybercrime.gov.in वर तक्रार करा.",
        "ws_category": "काय घडले?",
        "ws_platform": "कुठे घडले?",
        "ws_select": "-- निवडा --",
        "ws_accused": "त्या व्यक्तीची माहिती (ऐच्छिक)",
        "ws_accused_ph": "माहीत असल्यास फोन नंबर, युजरनेम, प्रोफाइल लिंक किंवा नाव",
        "ws_date": "घटनेची तारीख (ऐच्छिक)",
        "ws_desc": "काय घडले ते सांगा",
        "ws_desc_ph": "तुमच्या शब्दांत लिहा. स्पेलिंगची काळजी करू नका.",
        "ws_shots": "स्क्रीनशॉट (ऐच्छिक, जास्तीत जास्त 5)",
        "ws_shots_hint": "JPG, PNG किंवा WEBP. चॅट, धमक्या, प्रोफाइल किंवा पेमेंटचे स्क्रीनशॉट अपलोड करा.",
        "ws_share": "पोलिसांनी मला संपर्क केलेला चालेल",
        "ws_phone": "तुमचा 10 अंकी मोबाईल नंबर",
        "ws_submit": "गोपनीय तक्रार सादर करा",
        "ws_success": "तुमची तक्रार नोंदवली गेली. केस कोड:",
        "ws_keep_code": "हा कोड जपून ठेवा. खाली स्थिती पाहता येईल.",
        "ws_mine": "माझ्या महिला सुरक्षा तक्रारी",
        "ws_none": "अजून तक्रारी नाहीत.",
        "ws_msg_police": "पोलिसांचा संदेश",
        "ws_only_women": "हा विभाग फक्त महिलांसाठी आहे.",
        "ws_need_gender": "पुढे जाण्यासाठी तुमचे लिंग निवडा. हे फक्त एकदाच ठरवता येते.",
        "ws_save": "जतन करा",
        "ws_max_files": "फक्त 5 स्क्रीनशॉट अपलोड करता येतात.",
        "ws_thread": "संदेश",
        "ws_you": "तुम्ही",
        "ws_reply_ph": "पोलिसांना तुमचे उत्तर लिहा...",
        "ws_reply_btn": "उत्तर पाठवा",
        "ws_closed_note": "ही केस बंद आहे. उत्तर देता येत नाही.",
        "err_cat": "काय घडले ते निवडा.",
        "err_desc": "घटनेचे वर्णन लिहा (किमान 10 अक्षरे).",
        "err_phone": "योग्य 10 अंकी मोबाईल नंबर टाका किंवा संपर्क परवानगी काढा.",
        "err_date": "घटनेची तारीख भविष्यातील असू शकत नाही.",
        "err_image": "फक्त JPG, PNG किंवा WEBP स्क्रीनशॉट चालतील.",

        "wc_title": "महिला सायबर कक्ष",
        "wc_sub": "महिला नागरिकांच्या गोपनीय सायबर गुन्ह्यांच्या तक्रारी",
        "wc_privacy": "तक्रारदाराची ओळख लपवलेली आहे. तक्रारदाराने परवानगी दिली तरच संपर्क नंबर दिसतो.",
        "wc_all": "सर्व",
        "wc_mine": "माझ्या केसेस",
        "wc_none": "कोणतीही तक्रार नाही.",
        "wc_platform": "प्लॅटफॉर्म",
        "wc_accused": "आरोपीची माहिती",
        "wc_incident_date": "घटनेची तारीख",
        "wc_received": "प्राप्त",
        "wc_contact": "संपर्क (परवानगी दिलेली)",
        "wc_no_contact": "तक्रारदाराने संपर्क दिलेला नाही",
        "wc_shots": "स्क्रीनशॉट",
        "wc_no_shots": "स्क्रीनशॉट नाहीत",
        "wc_message": "तक्रारदाराला संदेश (तिला हा दिसतो)",
        "wc_update": "अपडेट करा",
        "wc_assigned": "नियुक्त अधिकारी",
        "wc_unassigned": "कोणालाही नियुक्त नाही",
        "wc_take": "केस स्वतःकडे घ्या",
        "wc_takeover": "केस ताब्यात घ्या",
        "wc_thread": "तक्रारदाराशी संवाद",
        "wc_no_msgs": "अजून संदेश नाहीत.",
        "wc_from_police": "पोलिस",
        "wc_from_citizen": "तक्रारदार",
        "wc_awaiting": "तक्रारदाराचे उत्तर आले",
        "wc_history": "केस इतिहास",
        "log_created": "तक्रार प्राप्त झाली",
        "log_assigned": "यांनी केस घेतली",
        "log_status": "यांनी स्थिती बदलली",
        "log_message": "यांनी तक्रारदाराला संदेश पाठवला",
        "log_reply": "तक्रारदाराने उत्तर दिले",

        "st_New": "नवीन",
        "st_Under Review": "तपासणी सुरू",
        "st_Action Taken": "कारवाई केली",
        "st_Closed": "बंद",
    },
}


def _lang():
    lang = session.get("lang", "mr")
    return lang if lang in WT else "mr"


def _idx():
    return 0 if _lang() == "en" else 1


def _tw(key):
    return WT[_lang()].get(key) or WT["en"].get(key, key)


def _is_police():
    role = session.get("role")
    return role == "admin" or (role == "department" and session.get("department") == "Police")


def _fmt(dt):
    return dt.strftime("%d %b, %I:%M %p")


def _log(cur, rid, action, detail=None, actor=True):
    """Case history entry. actor=False for the complainant (keeps her anonymous)."""
    cur.execute("INSERT INTO women_case_log (report_id, actor_id, action, detail) VALUES (%s, %s, %s, %s)",
                (rid, session.get("user_id") if actor else None, action, detail))


def _back_url():
    q = {}
    back = request.form.get("back") or ""
    if back in STATUSES:
        q["status"] = back
    if request.form.get("mine") == "1":
        q["mine"] = "1"
    return "/department/women-cell" + ("?" + urlencode(q) if q else "")


def init_db(get_db):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS gender TEXT")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS women_reports (
            id SERIAL PRIMARY KEY,
            case_code TEXT UNIQUE,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            category TEXT NOT NULL,
            platform TEXT,
            accused_info TEXT,
            incident_date DATE,
            description TEXT NOT NULL,
            share_contact BOOLEAN NOT NULL DEFAULT FALSE,
            contact_phone TEXT,
            status TEXT NOT NULL DEFAULT 'New',
            police_note TEXT,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW()
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS women_report_files (
            id SERIAL PRIMARY KEY,
            report_id INTEGER REFERENCES women_reports(id) ON DELETE CASCADE,
            filename TEXT NOT NULL
        )
    """)
    # --- officer assignment, two-way messages, case history ---
    cur.execute("ALTER TABLE women_reports ADD COLUMN IF NOT EXISTS assigned_to INTEGER "
                "REFERENCES users(id) ON DELETE SET NULL")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS women_messages (
            id SERIAL PRIMARY KEY,
            report_id INTEGER REFERENCES women_reports(id) ON DELETE CASCADE,
            sender TEXT NOT NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            body TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT NOW()
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS women_case_log (
            id SERIAL PRIMARY KEY,
            report_id INTEGER REFERENCES women_reports(id) ON DELETE CASCADE,
            actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            detail TEXT,
            created_at TIMESTAMP DEFAULT NOW()
        )
    """)
    # old single "police note" becomes the first message of the new conversation
    cur.execute("""
        INSERT INTO women_messages (report_id, sender, body, created_at)
        SELECT r.id, 'police', r.police_note, r.updated_at FROM women_reports r
        WHERE r.police_note IS NOT NULL AND r.police_note <> ''
          AND NOT EXISTS (SELECT 1 FROM women_messages m WHERE m.report_id = r.id)
    """)
    conn.commit()
    cur.close()
    conn.close()


def register(app, get_db, login_required):
    # 5 screenshots can be more than the old 5 MB limit
    app.config["MAX_CONTENT_LENGTH"] = max(app.config.get("MAX_CONTENT_LENGTH") or 0, 16 * 1024 * 1024)

    wdir = os.path.join(app.root_path, "women_uploads")
    os.makedirs(wdir, exist_ok=True)

    def get_gender():
        """female / male / None. Cached in the session."""
        if "gender" in session:
            return session["gender"] or None
        g = None
        try:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT gender FROM users WHERE id = %s", (session["user_id"],))
            row = cur.fetchone()
            g = row[0] if row else None
            cur.close()
            conn.close()
        except Exception:
            return None
        session["gender"] = g or ""
        return g

    def save_image(f):
        head = f.read(12)
        f.seek(0)
        if head[:3] == b"\xff\xd8\xff":
            ext = "jpg"
        elif head[:8] == b"\x89PNG\r\n\x1a\n":
            ext = "png"
        elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            ext = "webp"
        else:
            raise ValueError("err_image")
        name = f"ws_{uuid.uuid4().hex}.{ext}"
        f.save(os.path.join(wdir, name))
        return name

    # ---------- template helpers (tw, is_female, is_police) ----------
    @app.context_processor
    def inject_women():
        female = bool(session.get("user_id")) and session.get("role") == "user" and get_gender() == "female"
        return dict(tw=_tw, is_female=female, is_police=bool(session.get("user_id")) and _is_police())

    # ---------- citizen side ----------
    def render_form(error=None, done=None, status=200):
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT id, case_code, category, status, created_at
            FROM women_reports WHERE user_id = %s ORDER BY created_at DESC LIMIT 20
        """, (session["user_id"],))
        rows = cur.fetchall()
        msgs = {}
        ids = [r[0] for r in rows]
        if ids:
            cur.execute("SELECT report_id, sender, body, created_at FROM women_messages "
                        "WHERE report_id = ANY(%s) ORDER BY id", (ids,))
            for rid, sender, body, ts in cur.fetchall():
                msgs.setdefault(rid, []).append({"sender": sender, "body": body, "time": _fmt(ts)})
        cur.close()
        conn.close()

        mine = [{"code": r[1], "category": CATS.get(r[2], CATS["other"])[_idx()], "status": r[3],
                 "created": r[4].strftime("%d %b %Y, %I:%M %p"), "msgs": msgs.get(r[0], [])} for r in rows]
        cats = [(k, v[_idx()]) for k, v in CATS.items()]
        plats = [(k, v[_idx()]) for k, v in PLATFORMS.items()]
        return render_template("women_safety.html", state="form", cats=cats, plats=plats, mine=mine,
                               error=error, done=done, today=date.today().isoformat(),
                               max_files=MAX_FILES), status

    @app.route("/women-safety")
    @login_required(roles=["user"])
    def women_safety():
        g = get_gender()
        if g is None:
            return render_template("women_safety.html", state="need_gender")
        if g != "female":
            return render_template("women_safety.html", state="denied"), 403
        return render_form(done=request.args.get("done"))

    @app.route("/women-safety/gender", methods=["POST"])
    @login_required(roles=["user"])
    def women_set_gender():
        g = request.form.get("gender")
        if g in ("male", "female"):
            conn = get_db()
            cur = conn.cursor()
            cur.execute("UPDATE users SET gender = %s WHERE id = %s AND gender IS NULL", (g, session["user_id"]))
            conn.commit()
            cur.close()
            conn.close()
            session.pop("gender", None)
        return redirect("/women-safety")

    @app.route("/women-safety/report", methods=["POST"])
    @login_required(roles=["user"])
    def women_report_submit():
        if get_gender() != "female":
            return redirect("/women-safety")

        def err(key):
            return render_form(error=_tw(key), status=400)

        category = request.form.get("category")
        platform = request.form.get("platform")
        accused = (request.form.get("accused_info") or "").strip()[:300] or None
        desc = (request.form.get("description") or "").strip()[:3000]
        share = "share_contact" in request.form
        phone = (request.form.get("contact_phone") or "").strip()

        if category not in CATS:
            return err("err_cat")
        if platform not in PLATFORMS:
            platform = "other"
        if len(desc) < 10:
            return err("err_desc")
        if share and not (phone.isdigit() and len(phone) == 10):
            return err("err_phone")

        inc_date = None
        raw_date = request.form.get("incident_date")
        if raw_date:
            try:
                inc_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
            except ValueError:
                inc_date = None
            if inc_date and inc_date > date.today():
                return err("err_date")

        saved = []
        try:
            files = [f for f in request.files.getlist("screenshots") if f and f.filename][:MAX_FILES]
            for f in files:
                saved.append(save_image(f))
        except ValueError as e:
            for n in saved:
                try:
                    os.remove(os.path.join(wdir, n))
                except OSError:
                    pass
            return err(str(e))

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO women_reports (user_id, category, platform, accused_info, incident_date,
                                       description, share_contact, contact_phone)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """, (session["user_id"], category, platform, accused, inc_date, desc,
              share, phone if share else None))
        rid = cur.fetchone()[0]
        code = f"WS-{datetime.now().year}-{rid:06d}"
        cur.execute("UPDATE women_reports SET case_code = %s WHERE id = %s", (code, rid))
        for n in saved:
            cur.execute("INSERT INTO women_report_files (report_id, filename) VALUES (%s, %s)", (rid, n))
        _log(cur, rid, "created", actor=False)
        conn.commit()
        cur.close()
        conn.close()

        # Tell the Police officers (only case code + type, nothing about the complainant)
        notify.on_women_report(get_db, code, CATS[category][0])
        return redirect(f"/women-safety?done={code}")

    @app.route("/women-safety/<code>/reply", methods=["POST"])
    @login_required(roles=["user"])
    def women_reply(code):
        body = (request.form.get("body") or "").strip()[:1000]
        if not body:
            return redirect("/women-safety")
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id, status, assigned_to FROM women_reports WHERE case_code = %s AND user_id = %s",
                    (code, session["user_id"]))
        row = cur.fetchone()
        sent = False
        assigned = None
        if row and row[1] != "Closed":
            assigned = row[2]
            # user_id is NOT stored on her messages, so police can never trace her
            cur.execute("INSERT INTO women_messages (report_id, sender, body) VALUES (%s, 'citizen', %s)",
                        (row[0], body))
            cur.execute("UPDATE women_reports SET updated_at = NOW() WHERE id = %s", (row[0],))
            _log(cur, row[0], "reply", actor=False)
            conn.commit()
            sent = True
        cur.close()
        conn.close()

        # SMS / WhatsApp / email to the assigned officer (or all Police officers). No message text inside.
        if sent:
            notify.on_women_reply(get_db, code, assigned)
        return redirect("/women-safety")

    # ---------- screenshot download (owner or police/admin only) ----------
    @app.route("/women/file/<name>")
    @login_required()
    def women_file(name):
        if "/" in name or "\\" in name or ".." in name:
            abort(404)
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT r.user_id FROM women_report_files f
            JOIN women_reports r ON r.id = f.report_id WHERE f.filename = %s
        """, (name,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row:
            abort(404)
        owner = session.get("role") == "user" and row[0] == session.get("user_id")
        if not (owner or _is_police()):
            abort(403)
        return send_from_directory(wdir, name)

    # ---------- police side ----------
    @app.route("/department/women-cell/count")
    @login_required(roles=["department", "admin"])
    def women_cell_count():
        """Badge number = new complaints + open cases where the complainant replied last."""
        if not _is_police():
            return jsonify(new=0), 403
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT COUNT(*) FROM women_reports r
            WHERE r.status = 'New'
               OR (r.status <> 'Closed' AND
                   (SELECT m.sender FROM women_messages m WHERE m.report_id = r.id
                    ORDER BY m.id DESC LIMIT 1) = 'citizen')
        """)
        n = cur.fetchone()[0]
        cur.close()
        conn.close()
        return jsonify(new=n)

    @app.route("/department/women-cell")
    @login_required(roles=["department", "admin"])
    def women_cell():
        if not _is_police():
            return "Access denied: only the Police department can view this section.", 403
        flt = request.args.get("status")
        if flt not in STATUSES:
            flt = None
        mine = request.args.get("mine") == "1"
        uid = session["user_id"]

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT r.id, r.case_code, r.category, r.platform, r.accused_info, r.incident_date,
                   r.description, r.share_contact, r.contact_phone, r.status, r.created_at,
                   r.assigned_to, u.name,
                   (SELECT ARRAY_AGG(f.filename ORDER BY f.id) FROM women_report_files f WHERE f.report_id = r.id)
            FROM women_reports r LEFT JOIN users u ON u.id = r.assigned_to
            WHERE (%s::text IS NULL OR r.status = %s) AND (NOT %s OR r.assigned_to = %s)
            ORDER BY (r.status = 'Closed'), r.created_at DESC LIMIT 300
        """, (flt, flt, mine, uid))
        rows = cur.fetchall()
        ids = [r[0] for r in rows]

        msgs, logs = {}, {}
        if ids:
            cur.execute("""
                SELECT m.report_id, m.sender, m.body, m.created_at, u.name
                FROM women_messages m LEFT JOIN users u ON u.id = m.user_id
                WHERE m.report_id = ANY(%s) ORDER BY m.id
            """, (ids,))
            for rid, sender, body, ts, who in cur.fetchall():
                msgs.setdefault(rid, []).append({"sender": sender, "body": body, "time": _fmt(ts), "who": who})
            cur.execute("""
                SELECT l.report_id, l.action, l.detail, l.created_at, u.name
                FROM women_case_log l LEFT JOIN users u ON u.id = l.actor_id
                WHERE l.report_id = ANY(%s) ORDER BY l.id
            """, (ids,))
            for rid, action, detail, ts, who in cur.fetchall():
                if action == "status" and detail and ">" in detail:
                    old, new = detail.split(">", 1)
                    detail = f"{_tw('st_' + old)} → {_tw('st_' + new)}"
                if action in ("created", "reply"):
                    text = _tw("log_" + action)
                else:
                    text = f"{who or '?'} {_tw('log_' + action)}" + (f": {detail}" if detail else "")
                logs.setdefault(rid, []).append({"time": _fmt(ts), "text": text})

        cur.execute("SELECT status, COUNT(*) FROM women_reports GROUP BY status")
        counts = dict(cur.fetchall())
        cur.execute("SELECT COUNT(*) FROM women_reports WHERE assigned_to = %s", (uid,))
        mine_count = cur.fetchone()[0]
        cur.close()
        conn.close()

        i = _idx()
        cases = []
        for r in rows:
            m = msgs.get(r[0], [])
            cases.append({
                "id": r[0], "code": r[1], "category": CATS.get(r[2], CATS["other"])[i],
                "platform": PLATFORMS.get(r[3], PLATFORMS["other"])[i], "accused": r[4],
                "inc_date": r[5].strftime("%d %b %Y") if r[5] else None, "desc": r[6],
                "phone": r[8] if r[7] else None, "status": r[9],
                "created": r[10].strftime("%d %b %Y, %I:%M %p"),
                "assigned_name": r[12], "is_mine": r[11] == uid,
                "files": r[13] or [], "msgs": m, "log": logs.get(r[0], []),
                "awaiting": bool(m) and m[-1]["sender"] == "citizen" and r[9] != "Closed",
            })
        return render_template("women_cell.html", cases=cases, counts=counts, statuses=STATUSES,
                               flt=flt or "", mine=mine, mine_count=mine_count, total=sum(counts.values()))

    @app.route("/department/women-cell/<int:rid>/take", methods=["POST"])
    @login_required(roles=["department", "admin"])
    def women_cell_take(rid):
        if not _is_police():
            return "Access denied.", 403
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT status, assigned_to FROM women_reports WHERE id = %s FOR UPDATE", (rid,))
        row = cur.fetchone()
        if row and row[1] != session["user_id"]:
            old = row[0]
            cur.execute("""UPDATE women_reports SET assigned_to = %s, updated_at = NOW(),
                           status = CASE WHEN status = 'New' THEN 'Under Review' ELSE status END
                           WHERE id = %s""", (session["user_id"], rid))
            _log(cur, rid, "assigned")
            if old == "New":
                _log(cur, rid, "status", "New>Under Review")
            conn.commit()
        cur.close()
        conn.close()
        return redirect(_back_url())

    @app.route("/department/women-cell/<int:rid>/status", methods=["POST"])
    @login_required(roles=["department", "admin"])
    def women_cell_update(rid):
        if not _is_police():
            return "Access denied.", 403
        status = request.form.get("status")
        if status not in STATUSES:
            return "Invalid status", 400
        message = (request.form.get("message") or "").strip()[:1000]

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT status, assigned_to FROM women_reports WHERE id = %s FOR UPDATE", (rid,))
        row = cur.fetchone()
        if not row:
            cur.close(); conn.close()
            return "Case not found", 404
        old, assigned = row

        # the officer who acts on an unassigned case becomes its owner
        cur.execute("""UPDATE women_reports SET status = %s, updated_at = NOW(),
                       assigned_to = COALESCE(assigned_to, %s) WHERE id = %s""",
                    (status, session["user_id"], rid))
        if assigned is None:
            _log(cur, rid, "assigned")
        if status != old:
            _log(cur, rid, "status", f"{old}>{status}")
        if message:
            cur.execute("INSERT INTO women_messages (report_id, sender, user_id, body) "
                        "VALUES (%s, 'police', %s, %s)", (rid, session["user_id"], message))
            _log(cur, rid, "message")
        conn.commit()
        cur.close()
        conn.close()
        return redirect(_back_url())