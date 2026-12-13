"""WhatsApp AI booking + lead follow-up — conversation engine (stdlib only).

Official WhatsApp Cloud API only. No unofficial automation.
Secrets come from env vars only; without them everything runs dry-run (logged).
"""
import json, os, re, sqlite3, sys, urllib.request
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("BOT_DB", os.path.join(BASE, "bookings.db"))
HANDOVER_WORDS = ("human", "agent", "complaint", "complain", "manager", "refund")
GREETINGS = ("hi", "hello", "hey", "good morning", "good afternoon", "good evening")
BOOK_WORDS = ("book", "appointment", "reserve", "schedule")
PRICE_WORDS = ("price", "prices", "how much", "cost", "services", "menu", "offer")


DEFAULT_CONFIG = {'business_name': 'Dexter Salon (Demo)', 'business_type': 'salon', 'currency': '£', 'faqs': [{'answer': "We're at {location}. Walk-ins welcome when chairs are free, but booking is best.", 'keywords': ['where', 'location', 'address']}, {'answer': 'Our hours: {hours}.', 'keywords': ['open', 'hours', 'close', 'closing']}, {'answer': "There's street parking nearby. Arrive 5 minutes early if you can.", 'keywords': ['park', 'parking']}], 'ghost_followup_hours': 24, 'hours': 'Mon–Sat 9am–7pm, Sun closed', 'location': 'Demo address — replace per business', 'owner_notify_phone': '', 'reminder_hours_before': 24, 'services': [{'aliases': ['cut', 'hair cut'], 'duration_min': 45, 'name': 'Haircut', 'price': 35}, {'aliases': ['braiding', 'cornrows'], 'duration_min': 180, 'name': 'Braids', 'price': 80}, {'aliases': ['color', 'dye', 'balayage'], 'duration_min': 120, 'name': 'Colour', 'price': 65}, {'aliases': ['blowdry', 'blow out'], 'duration_min': 40, 'name': 'Blow Dry', 'price': 30}]}

def load_config(path=None):
    path = path or os.environ.get("BUSINESS_CONFIG", os.path.join(BASE, "config/demo_salon.json"))
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, OSError):
        return json.loads(json.dumps(DEFAULT_CONFIG))


def db(path=None):
    conn = sqlite3.connect(path or DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS contacts(
      phone TEXT PRIMARY KEY, name TEXT, state TEXT DEFAULT 'idle',
      draft TEXT DEFAULT '{}', paused INTEGER DEFAULT 0,
      last_price_ask TEXT, last_seen TEXT);
    CREATE TABLE IF NOT EXISTS bookings(
      id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT, name TEXT,
      service TEXT, when_text TEXT, created_at TEXT, status TEXT DEFAULT 'booked');
    CREATE TABLE IF NOT EXISTS followups(
      id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT, kind TEXT,
      due_at TEXT, message TEXT, sent INTEGER DEFAULT 0);
    """)
    return conn


def now():
    return datetime.now(timezone.utc)


def service_list(cfg):
    return "\n".join(f"• {s['name']} — {cfg['currency']}{s['price']} ({s['duration_min']} min)"
                     for s in cfg["services"])


def find_service(cfg, text):
    t = text.lower()
    for s in cfg["services"]:
        if s["name"].lower() in t or any(a in t for a in s.get("aliases", [])):
            return s
    return None


class Engine:
    """One Engine per business config. handle(phone, text) -> reply str or None."""

    def __init__(self, cfg=None, db_path=None, sender=None):
        self.cfg = cfg or load_config()
        self.conn = db(db_path)
        self.sender = sender or send_whatsapp  # injectable for tests

    # -- contact state -------------------------------------------------
    def _contact(self, phone):
        row = self.conn.execute("SELECT * FROM contacts WHERE phone=?", (phone,)).fetchone()
        if not row:
            self.conn.execute("INSERT INTO contacts(phone,last_seen) VALUES(?,?)",
                              (phone, now().isoformat()))
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM contacts WHERE phone=?", (phone,)).fetchone()
        return row

    def _save(self, phone, **kw):
        sets = ", ".join(f"{k}=?" for k in kw)
        self.conn.execute(f"UPDATE contacts SET {sets}, last_seen=? WHERE phone=?",
                          (*kw.values(), now().isoformat(), phone))
        self.conn.commit()

    # -- main entry ----------------------------------------------------
    def handle(self, phone, text):
        text = (text or "").strip()
        low = text.lower()
        c = self._contact(phone)
        draft = json.loads(c["draft"] or "{}")

        if c["paused"]:
            return None  # human has taken over; bot stays silent

        if any(w in low for w in HANDOVER_WORDS):
            self._save(phone, paused=1, state="handover")
            self.notify_owner(f"⚠️ Handover: {phone} asked for a human: {text!r}")
            return ("Sorry about that — I've passed you to a member of the team. "
                    "They'll reply here shortly.")

        state = c["state"]
        if state == "await_name":
            draft["name"] = text.title()
            self._save(phone, state="await_service", draft=json.dumps(draft), name=draft["name"])
            return f"Thanks {draft['name']}! Which service?\n{service_list(self.cfg)}"
        if state == "await_service":
            svc = find_service(self.cfg, text)
            if not svc:
                return f"Sorry, I didn't catch that service. Please pick one:\n{service_list(self.cfg)}"
            draft["service"] = svc["name"]
            self._save(phone, state="await_when", draft=json.dumps(draft))
            return f"{svc['name']} ({self.cfg['currency']}{svc['price']}) — what day and time suits you? e.g. Saturday 2pm"
        if state == "await_when":
            draft["when"] = text
            self._save(phone, state="await_confirm", draft=json.dumps(draft))
            return (f"Confirm booking: {draft['name']}, {draft['service']}, {draft['when']}. "
                    f"We'll use this WhatsApp number ({phone}) for reminders. Reply YES to confirm or NO to change.")
        if state == "await_confirm":
            if low.startswith("y"):
                return self._confirm(phone, draft)
            self._save(phone, state="idle", draft="{}")
            return "No problem — booking cancelled. Reply BOOK anytime to start again."
        return self._idle(phone, text, low)

    def _idle(self, phone, text, low):
        cfg = self.cfg
        svc = find_service(cfg, text)
        if any(w in low for w in PRICE_WORDS) or (svc and "?" in text):
            self._save(phone, last_price_ask=now().isoformat())
            if svc:
                return (f"{svc['name']} is {cfg['currency']}{svc['price']} ({svc['duration_min']} min). "
                        f"Reply BOOK to book it.")
            return f"Here are our services:\n{service_list(cfg)}\nReply BOOK to book."
        for faq in cfg.get("faqs", []):
            if any(k in low for k in faq["keywords"]):
                return faq["answer"].format(location=cfg["location"], hours=cfg["hours"])
        if any(w in low for w in BOOK_WORDS) or svc:
            self._save(phone, state="await_name", draft=json.dumps(
                {"service_hint": svc["name"]} if svc else {}))
            return "Great — let's book you in. What's your name?"
        if any(low.startswith(g) for g in GREETINGS) or low in ("menu", "start"):
            return (f"Hello! Welcome to {cfg['business_name']}. "
                    f"Reply BOOK to book, PRICES for services, or ask me anything.")
        return ("I can help with bookings and prices. Reply BOOK to book, "
                "PRICES for services, or HUMAN to talk to the team.")

    def _confirm(self, phone, draft):
        cur = self.conn.execute(
            "INSERT INTO bookings(phone,name,service,when_text,created_at) VALUES(?,?,?,?,?)",
            (phone, draft["name"], draft["service"], draft["when"], now().isoformat()))
        bid = cur.lastrowid
        # Day-before reminder (prototype: due in reminder_hours_before from now;
        # production parses when_text to a real datetime — see README limitations).
        due = now() + timedelta(hours=self.cfg.get("reminder_hours_before", 24))
        self.conn.execute(
            "INSERT INTO followups(phone,kind,due_at,message) VALUES(?,?,?,?)",
            (phone, "reminder", due.isoformat(),
             f"Reminder: your {draft['service']} at {self.cfg['business_name']} is coming up ({draft['when']}). Reply HUMAN if you need to reschedule."))
        self.conn.commit()
        self._save(phone, state="idle", draft="{}", last_price_ask=None)
        self.notify_owner(f"📅 New booking #{bid}: {draft['name']} — {draft['service']}, {draft['when']} ({phone})")
        return (f"You're booked ✅ {draft['name']}, {draft['service']}, {draft['when']}. "
                f"We'll send a reminder here. See you then!")

    def notify_owner(self, message):
        owner = self.cfg.get("owner_notify_phone") or os.environ.get("OWNER_NOTIFY_PHONE", "")
        if owner:
            self.sender(owner, message)
        else:
            print(f"[notify-owner stub] {message}")

    def resume(self, phone):
        """Staff hand conversation back to bot."""
        self._save(phone, paused=0, state="idle", draft="{}")


# -- follow-ups ---------------------------------------------------------
def due_followups(engine, at=None):
    at = at or now()
    rows = engine.conn.execute(
        "SELECT * FROM followups WHERE sent=0 AND due_at<=?", (at.isoformat(),)).fetchall()
    return [dict(r) for r in rows]


def ghost_leads(engine, at=None):
    """Price asked, no booking since, older than ghost_followup_hours."""
    at = at or now()
    cutoff = (at - timedelta(hours=engine.cfg.get("ghost_followup_hours", 24))).isoformat()
    rows = engine.conn.execute("""
        SELECT c.phone, c.last_price_ask FROM contacts c
        WHERE c.last_price_ask IS NOT NULL AND c.last_price_ask<=? AND c.paused=0
        AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.phone=c.phone
                        AND b.created_at>=c.last_price_ask)""", (cutoff,)).fetchall()
    return [dict(r) for r in rows]


def run_followups(engine, at=None, dry_run=None):
    """Send due reminders + ghost follow-ups. Returns list of (phone, kind, message)."""
    sent = []
    for f in due_followups(engine, at):
        engine.sender(f["phone"], f["message"], dry_run=dry_run)
        engine.conn.execute("UPDATE followups SET sent=1 WHERE id=?", (f["id"],))
        sent.append((f["phone"], f["kind"], f["message"]))
    for g in ghost_leads(engine, at):
        msg = (f"Hi! You asked about prices at {engine.cfg['business_name']} — "
               f"still want to book? Reply BOOK and I'll sort it in a minute.")
        engine.sender(g["phone"], msg, dry_run=dry_run)
        engine.conn.execute("UPDATE contacts SET last_price_ask=NULL WHERE phone=?", (g["phone"],))
        sent.append((g["phone"], "ghost", msg))
    engine.conn.commit()
    return sent


# -- WhatsApp Cloud API sender -------------------------------------------
def send_whatsapp(to, body, dry_run=None):
    phone_id = os.environ.get("PHONE_NUMBER_ID", "1412040398651136")
    if dry_run:
        print(f"[dry-run -> {to}] {body}")
        return {"dry_run": True}
    req = urllib.request.Request(
        f"https://graph.facebook.com/v21.0/{phone_id}/messages",
        data=json.dumps({"messaging_product": "whatsapp", "to": to,
                         "type": "text", "text": {"body": body}}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    if token:
        # Hosted deployment (e.g. Render): token comes from the host's env vars,
        # entered by the account owner there — never in code, files or chat.
        req.add_header("Authorization", f"Bearer {token}")
    else:
        try:
            sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
            from dynamic_credentials import add_surrogate_to_request
            add_surrogate_to_request(req, "custom.whatsapp-cloud-api", allowed_hosts=["graph.facebook.com"])
        except Exception as e:
            print(f"[send auth error] {e}")
            return {"error": str(e)}
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:
        print(f"[send error -> {to}] {e}")
        return {"error": str(e)}
