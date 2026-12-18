"""Notification engine: SMS, WhatsApp, email and voice calls.

NOTIFY_MODE=dry  -> nothing is really sent, every message is only recorded in the delivery log.
NOTIFY_MODE=live -> messages are really sent (credentials are needed in .env).
"""
import base64
import json
import math
import os
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from xml.sax.saxutils import escape

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from routing import CATEGORIES

CHANNELS = ("sms", "whatsapp", "email", "call")
PREF_COL = {"sms": "n_sms", "whatsapp": "n_whatsapp", "email": "n_email", "call": "n_call"}
DELAY = {"sms": 0.1, "whatsapp": 0.2, "email": 0.05, "call": 1.2}   # seconds between messages (live mode)
USER_KEYS = ["id", "name", "email", "phone", "n_sms", "n_whatsapp", "n_email", "n_call",
             "home_lat", "home_lng", "role", "department"]


def cfg(name, default=""):
    return os.environ.get(name, default).strip()


def mode():
    return "live" if cfg("NOTIFY_MODE", "dry").lower() == "live" else "dry"


def base_url():
    return cfg("PUBLIC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")


def normalize_phone(raw):
    """Return the number in international format (+919876543210) or None if it looks invalid."""
    if not raw:
        return None
    s = "".join(c for c in str(raw) if c.isdigit() or c == "+")
    if s.startswith("+"):
        digits = s[1:]
        return "+" + digits if 8 <= len(digits) <= 15 and digits.isdigit() else None
    cc = cfg("DEFAULT_COUNTRY_CODE", "+91")
    if len(s) == 10:
        return cc + s
    if len(s) == 11 and s.startswith("0"):
        return cc + s[1:]
    if 11 <= len(s) <= 15:
        return "+" + s
    return None


def haversine_km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


# ====================== Providers (Twilio for SMS / WhatsApp / calls, SMTP for email) ======================

def _twilio_post(path, data):
    sid, token = cfg("TWILIO_ACCOUNT_SID"), cfg("TWILIO_AUTH_TOKEN")
    if not sid or not token:
        return False, "Twilio credentials missing in .env"
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/{path}.json",
        data=urllib.parse.urlencode(data).encode(), method="POST")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        return True, ""
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("message", str(e))
        except Exception:
            msg = str(e)
        return False, msg[:300]
    except Exception as e:
        return False, str(e)[:300]


def send_sms(to, body):
    sender = cfg("TWILIO_SMS_FROM")
    if not sender:
        return False, "TWILIO_SMS_FROM missing in .env"
    return _twilio_post("Messages", {"To": to, "From": sender, "Body": body[:1500]})


def send_whatsapp(to, body):
    sender = cfg("TWILIO_WHATSAPP_FROM")
    if not sender:
        return False, "TWILIO_WHATSAPP_FROM missing in .env"
    if not sender.startswith("whatsapp:"):
        sender = "whatsapp:" + sender
    return _twilio_post("Messages", {"To": "whatsapp:" + to, "From": sender, "Body": body[:1500]})


def build_twiml(text, audio_url=None):
    lang = cfg("NOTIFY_VOICE_LANG", "hi-IN")
    if audio_url:
        part = f"<Play>{escape(audio_url)}</Play>"
    else:
        part = f'<Say voice="alice" language="{escape(lang)}">{escape(text)}</Say>'
    return f'<Response>{part}<Pause length="1"/>{part}</Response>'   # the message is played twice


def send_call(to, text, audio_url=None):
    sender = cfg("TWILIO_VOICE_FROM")
    if not sender:
        return False, "TWILIO_VOICE_FROM missing in .env"
    return _twilio_post("Calls", {"To": to, "From": sender, "Twiml": build_twiml(text, audio_url)})


def send_email(to, subject, body):
    host, user, pw = cfg("SMTP_HOST"), cfg("SMTP_USER"), cfg("SMTP_PASS")
    sender = cfg("SMTP_FROM") or user
    if not host or not sender:
        return False, "SMTP settings missing in .env"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    port = int(cfg("SMTP_PORT", "587") or 587)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                s.starttls(context=ssl.create_default_context())
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        return True, ""
    except Exception as e:
        return False, str(e)[:300]


def deliver(job):
    """Send one message. Returns (status, error) where status is sent / failed / logged (dry mode)."""
    ch = job["channel"]
    if mode() != "live":
        print(f"[notify DRY] {ch} -> {job['to']}: {job['body'][:90]}")
        return "logged", ""
    if ch == "sms":
        ok, err = send_sms(job["to"], job["body"])
    elif ch == "whatsapp":
        ok, err = send_whatsapp(job["to"], job["body"])
    elif ch == "call":
        ok, err = send_call(job["to"], job["body"], job.get("audio_url"))
    elif ch == "email":
        ok, err = send_email(job["to"], job.get("subject") or "D-ICERS notification", job["body"])
    else:
        ok, err = False, "unknown channel"
    return ("sent", "") if ok else ("failed", err)


# ====================== Queue + background worker ======================

def _update_alert(cur, alert_id, done):
    cur.execute("""
        UPDATE alerts SET
            sent = (SELECT COUNT(*) FROM notification_log WHERE alert_id = %s AND status IN ('sent', 'logged')),
            failed = (SELECT COUNT(*) FROM notification_log WHERE alert_id = %s AND status = 'failed'),
            status = CASE WHEN %s THEN 'done' ELSE status END
        WHERE id = %s
    """, (alert_id, alert_id, done, alert_id))


def _run(get_db, jobs, alert_id):
    try:
        conn = get_db()
        cur = conn.cursor()
        for n, j in enumerate(jobs, 1):
            try:
                status, err = deliver(j)
            except Exception as e:
                status, err = "failed", str(e)[:300]
            cur.execute("""
                INSERT INTO notification_log (channel, recipient, user_id, kind, subject, body, status, error, alert_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (j["channel"], j["to"], j.get("user_id"), j.get("kind"), j.get("subject"),
                  j["body"][:1000], status, err, alert_id))
            if alert_id and n % 10 == 0:
                _update_alert(cur, alert_id, False)
            conn.commit()
            if mode() == "live":
                time.sleep(DELAY.get(j["channel"], 0.1))
        if alert_id:
            _update_alert(cur, alert_id, True)
            conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print("[notify] worker error:", e)


def dispatch(get_db, jobs, alert_id=None):
    """Send the jobs in a background thread so the web request is never blocked."""
    if not jobs:
        return
    threading.Thread(target=_run, args=(get_db, jobs, alert_id), daemon=True).start()


def jobs_for_users(users, channels, subject, short, long_text, voice, kind, alert_id=None, audio_url=None):
    """Make one job per (user, channel). User preferences and missing contact details are respected."""
    jobs = []
    for u in users:
        for ch in channels:
            if ch not in CHANNELS or not u.get(PREF_COL[ch]):
                continue
            to = u.get("email") if ch == "email" else normalize_phone(u.get("phone"))
            if not to:
                continue
            if ch == "call":
                body = voice
                if not body and not audio_url:
                    continue
            elif ch in ("email", "whatsapp"):
                body = long_text
            else:
                body = short
            jobs.append({"channel": ch, "to": to, "user_id": u["id"], "kind": kind, "subject": subject,
                         "body": body or "", "audio_url": audio_url, "alert_id": alert_id})
    return jobs


# ====================== Who to notify ======================

def _users(cur, where="", params=()):
    cur.execute("SELECT " + ", ".join(USER_KEYS) + " FROM users" + (" WHERE " + where if where else ""), params)
    return [dict(zip(USER_KEYS, r)) for r in cur.fetchall()]


def audience_users(cur, audience, dept=None, lat=None, lng=None, radius_km=None):
    """Return (users, skipped). Radius applies to citizens only; department officers are always included."""
    if audience == "citizens":
        users = _users(cur, "role = 'user'")
    elif audience == "departments":
        users = _users(cur, "role = 'department'")
    elif audience == "department":
        users = _users(cur, "role = 'department' AND department = %s", (dept,))
    else:
        users = _users(cur, "role IN ('user', 'department')")
    skipped = 0
    if radius_km and lat is not None and lng is not None:
        kept = []
        for u in users:
            if u["role"] == "department":
                kept.append(u)
            elif u["home_lat"] is None or u["home_lng"] is None:
                skipped += 1
            elif haversine_km(lat, lng, u["home_lat"], u["home_lng"]) <= radius_km:
                kept.append(u)
        users = kept
    return users, skipped


def reach(users):
    """How many people can really be reached on each channel."""
    out = {}
    for ch in CHANNELS:
        n = 0
        for u in users:
            if not u.get(PREF_COL[ch]):
                continue
            if (u.get("email") if ch == "email" else normalize_phone(u.get("phone"))):
                n += 1
        out[ch] = n
    return out


def alert_jobs(users, alert, alert_id):
    sev = alert["severity"]
    title, message = alert["title"], alert["message"]
    short = f"[D-ICERS {sev.upper()}] {title}: {message}"[:320]
    long_text = (f"{sev.upper()} ALERT: {title}\n\n{message}\n\n"
                 f"Issued by the District Disaster Control Room (D-ICERS).\nMore information: {base_url()}/dashboard")
    voice = f"{sev} alert. {title}. {message}"
    return jobs_for_users(users, alert["channels"], f"[{sev}] {title}", short, long_text, voice,
                          "alert", alert_id, alert.get("audio_url") or None)


# ====================== Event hooks (called from app.py) ======================

def _label(cat):
    label = CATEGORIES.get(cat, CATEGORIES["other"])["label"]
    return label.split(" ", 1)[1] if " " in label else label


def _maps(lat, lng):
    return f"https://www.google.com/maps?q={lat},{lng}" if lat is not None and lng is not None else ""


def on_incident_created(get_db, incident_id):
    """New report: officers of the routed departments + a confirmation to the citizen."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""SELECT ticket_id, category, priority, location, latitude, longitude, user_id, master_id, description
                       FROM incidents WHERE id = %s""", (incident_id,))
        row = cur.fetchone()
        if not row:
            cur.close(); conn.close()
            return
        ticket, cat, pri, loc, lat, lng, uid, master_id, desc = row
        label, link = _label(cat), _maps(lat, lng)
        jobs = []

        if master_id is None:   # a duplicate report does not create new department tasks
            cur.execute("SELECT department FROM incident_tasks WHERE incident_id = %s", (incident_id,))
            depts = [r[0] for r in cur.fetchall()]
            officers = _users(cur, "role = 'department' AND department = ANY(%s)", (depts,))
            short = f"D-ICERS NEW {pri.upper()} request {ticket}: {label} at {loc}. Map: {link} Dashboard: {base_url()}/department"
            long_text = (f"New {pri} request for your department\n\nTicket: {ticket}\nType: {label}\nLocation: {loc}\n"
                         f"Map: {link}\n\n{desc}\n\nOpen dashboard: {base_url()}/department")
            voice = f"Critical emergency request. {label}. Location {loc}. Please open the dashboard immediately."
            chans = ["sms", "whatsapp", "email"] + (["call"] if pri == "Critical" else [])
            jobs += jobs_for_users(officers, chans, f"[{pri}] New request {ticket} - {label}",
                                   short, long_text, voice, "incident")

        reporter = _users(cur, "id = %s", (uid,)) if uid else []
        track = f"{base_url()}/track?ticket={ticket}"
        short = f"D-ICERS: Report received. Ticket {ticket} ({label}). Track: {track}"
        long_text = (f"Your report has been received.\n\nTicket: {ticket}\nType: {label}\nPriority: {pri}\n"
                     f"Location: {loc}\n\nTrack the live status: {track}")
        jobs += jobs_for_users(reporter, ["sms", "whatsapp", "email"], f"Report received - {ticket}",
                               short, long_text, "", "incident")
        cur.close()
        conn.close()
        dispatch(get_db, jobs)
    except Exception as e:
        print("[notify] on_incident_created:", e)


def on_status_change(get_db, task_id):
    """A department updated its task: tell everyone who reported this incident."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""SELECT t.department, t.status, t.team, t.outcome, i.id, i.ticket_id, i.category
                       FROM incident_tasks t JOIN incidents i ON i.id = t.incident_id WHERE t.id = %s""", (task_id,))
        row = cur.fetchone()
        if not row or row[1] == "Pending":
            cur.close(); conn.close()
            return
        dept, status, team, outcome, iid, ticket, cat = row
        cur.execute("SELECT DISTINCT user_id FROM incidents WHERE (id = %s OR master_id = %s) AND user_id IS NOT NULL",
                    (iid, iid))
        ids = [r[0] for r in cur.fetchall()]
        users = _users(cur, "id = ANY(%s)", (ids,)) if ids else []
        cur.close()
        conn.close()

        extra = f" (team: {team})" if team and status in ("Team Assigned", "Dispatched", "On Site") else ""
        if status == "Resolved" and outcome:
            extra += f". Outcome: {outcome}"
        track = f"{base_url()}/track?ticket={ticket}"
        short = f"D-ICERS {ticket}: {dept} - {status}{extra}. {track}"
        long_text = (f"Update on your report {ticket} ({_label(cat)})\n\nDepartment: {dept}\nStatus: {status}"
                     f"{extra}\n\nTrack the live status: {track}")
        dispatch(get_db, jobs_for_users(users, ["sms", "whatsapp", "email"], f"{ticket}: {dept} - {status}",
                                        short, long_text, "", "status"))
    except Exception as e:
        print("[notify] on_status_change:", e)


def on_backup(get_db, incident_id, target, from_dept, reason):
    """One department asked another for backup."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT ticket_id, category, priority, location, latitude, longitude FROM incidents WHERE id = %s",
                    (incident_id,))
        row = cur.fetchone()
        if not row:
            cur.close(); conn.close()
            return
        ticket, cat, pri, loc, lat, lng = row
        officers = _users(cur, "role = 'department' AND department = %s", (target,))
        cur.close()
        conn.close()
        link = _maps(lat, lng)
        short = f"D-ICERS BACKUP request from {from_dept}: {ticket} {_label(cat)} at {loc}. Map: {link} {base_url()}/department"
        long_text = (f"{from_dept} has requested backup from your department.\n\nTicket: {ticket}\nType: {_label(cat)}\n"
                     f"Priority: {pri}\nLocation: {loc}\nMap: {link}\nReason: {reason or 'not given'}\n\n"
                     f"Open dashboard: {base_url()}/department")
        dispatch(get_db, jobs_for_users(officers, ["sms", "whatsapp", "email"], f"Backup requested - {ticket}",
                                        short, long_text, "", "incident"))
    except Exception as e:
        print("[notify] on_backup:", e)


def on_women_report(get_db, case_code, category_label):
    """New anonymous Women Cyber Cell complaint: tell Police officers.
    Privacy: only the case code and the type are sent. Nothing about the complainant."""
    try:
        conn = get_db()
        cur = conn.cursor()
        officers = _users(cur, "role = 'department' AND department = 'Police'")
        cur.close()
        conn.close()
        link = f"{base_url()}/department/women-cell"
        short = f"D-ICERS Women Cyber Cell: new complaint {case_code} ({category_label}). Open: {link}"
        long_text = (f"New anonymous complaint in the Women Cyber Cell\n\nCase code: {case_code}\n"
                     f"Type: {category_label}\n\nThe complainant's identity is hidden. "
                     f"Open the Women Cyber Cell to see the details and screenshots:\n{link}")
        dispatch(get_db, jobs_for_users(officers, ["sms", "whatsapp", "email"],
                                        f"Women Cyber Cell - new complaint {case_code}",
                                        short, long_text, "", "women"))
    except Exception as e:
        print("[notify] on_women_report:", e)


def on_women_reply(get_db, case_code, assigned_to=None):
    """The complainant replied in a Women Cyber Cell case.
    If an officer owns the case only that officer is told, otherwise all Police officers.
    Privacy: the reply text is NOT sent (SMS is not secure), only the case code and a link."""
    try:
        conn = get_db()
        cur = conn.cursor()
        officers = []
        if assigned_to:
            officers = _users(cur, "id = %s", (assigned_to,))
        if not officers:
            officers = _users(cur, "role = 'department' AND department = 'Police'")
        cur.close()
        conn.close()
        link = f"{base_url()}/department/women-cell"
        short = f"D-ICERS Women Cyber Cell: the complainant replied in case {case_code}. Open: {link}"
        long_text = (f"The complainant has replied in case {case_code}.\n\n"
                     f"For her privacy the message is not included here. "
                     f"Open the Women Cyber Cell to read it and respond:\n{link}")
        dispatch(get_db, jobs_for_users(officers, ["sms", "whatsapp", "email"],
                                        f"Women Cyber Cell - reply in case {case_code}",
                                        short, long_text, "", "women"))
    except Exception as e:
        print("[notify] on_women_reply:", e)


def sla_scan(get_db):
    """Find tasks that just crossed their SLA time and alert the department officers and admins (once)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT t.id, t.department, i.ticket_id, i.category, i.priority, i.location, i.latitude, i.longitude
        FROM incident_tasks t JOIN incidents i ON i.id = t.incident_id
        WHERE t.status <> 'Resolved' AND t.sla_alerted = FALSE
          AND NOW() > i.created_at + i.sla_minutes * INTERVAL '1 minute'
    """)
    rows = cur.fetchall()
    jobs = []
    if rows:
        admins = _users(cur, "role = 'admin'")
        for tid, dept, ticket, cat, pri, loc, lat, lng in rows:
            cur.execute("UPDATE incident_tasks SET sla_alerted = TRUE WHERE id = %s", (tid,))
            officers = _users(cur, "role = 'department' AND department = %s", (dept,))
            short = f"D-ICERS SLA BREACHED: {ticket} ({_label(cat)}, {pri}) is still pending for {dept}. {base_url()}/department"
            long_text = (f"SLA breached\n\nTicket: {ticket}\nDepartment: {dept}\nType: {_label(cat)}\nPriority: {pri}\n"
                         f"Location: {loc}\nMap: {_maps(lat, lng)}\n\nThis request has crossed its response time target.\n"
                         f"Open dashboard: {base_url()}/department")
            jobs += jobs_for_users(officers + admins, ["sms", "whatsapp", "email"], f"SLA breached - {ticket}",
                                   short, long_text, "", "sla")
        conn.commit()
    cur.close()
    conn.close()
    dispatch(get_db, jobs)


def start_scheduler(get_db, every=60):
    def loop():
        while True:
            time.sleep(every)
            try:
                sla_scan(get_db)
            except Exception as e:
                print("[notify] sla scan error:", e)
    threading.Thread(target=loop, daemon=True).start()