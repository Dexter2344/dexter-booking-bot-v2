# WhatsApp AI Booking + Lead Follow-up Bot (Prototype)

For salons / clinics / restaurants / cleaning businesses. Official **WhatsApp
Cloud API only** — no unofficial automation, no ban-risk tooling.
Stdlib-only Python 3 (no pip installs needed). Prototype built 2026-12-12.

## How it works
Customer messages the business WhatsApp → bot replies instantly (24/7):
- **Greeting / FAQ** — services, prices, hours, location from per-business config
- **Booking flow** — name → service → date/time → confirm on same number;
  booking saved to SQLite, owner notified, day-before reminder scheduled
- **Ghost-lead follow-up** — asked price, no booking after X hours → one
  polite follow-up ("still want to book?")
- **Human handover** — "human" / "agent" / complaint → bot pauses for that
  contact, owner notified, staff take over (`Engine.resume(phone)` to hand back)

Pitch line: *"Your ads bring messages at 11pm. Who replies? Our system replies
in seconds, books them, and follows up — you just show up to the appointment."*

## Architecture
```
Customer WhatsApp
  → Meta Cloud API → POST /webhook (webhook.py, stdlib http.server)
  → Engine.handle() (bot.py: intents, booking state machine, handover)
  → reply via Graph API (or dry-run log if no credentials)
  → SQLite: contacts / bookings / followups
followups.py (cron hourly) → due reminders + ghost follow-ups
simulate.py → terminal simulator, no credentials needed
config/<business>.json → services, prices, hours, FAQs per business
```

## Test it now (no credentials)
```bash
cd ~/workspace/whatsapp-booking-bot
python3 simulate.py --demo     # scripted full conversation
python3 simulate.py            # interactive: try hi / prices / book / human
python3 -m unittest discover tests -v
```

## Go live — Meta WhatsApp Cloud API (test number first)
1. Create a Meta developer app (developers.facebook.com) → add **WhatsApp** product.
2. Use Meta's free **test number** first; add Lydia's phone as a test recipient.
3. Copy **Phone Number ID** + a temporary access token (later: permanent
   system-user token). Share via secure entry only — never in chat/files.
4. Deploy `webhook.py` behind HTTPS (any small host / tunnel for testing),
   set webhook URL `https://<host>/webhook` + verify token in Meta dashboard,
   subscribe to `messages`.
5. Env vars (never hardcode):
   ```bash
   export WHATSAPP_TOKEN=...          # Graph API token
   export PHONE_NUMBER_ID=...         # from Meta app
   export WHATSAPP_VERIFY_TOKEN=...   # any string you choose, match in Meta
   export OWNER_NOTIFY_PHONE=...      # optional: owner WhatsApp for alerts
   export BUSINESS_CONFIG=config/demo_salon.json
   python3 webhook.py 8080
   ```
   Without `WHATSAPP_TOKEN`/`PHONE_NUMBER_ID`, replies are dry-run logged.
6. Cron hourly: `python3 followups.py` (reminders + ghost follow-ups).
   Note: outside the 24h customer-service window, Meta requires approved
   template messages — reminders/follow-ups must use templates in production.
7. Production number: business's own number (not previously on WhatsApp app,
   or migrate properly), Meta Business verification for scale.

## Onboard a business
Copy `config/demo_salon.json` → edit business name, services, prices, hours,
location, FAQs, `owner_notify_phone`, follow-up timings. Point
`BUSINESS_CONFIG` at it. One deployment per business (prototype).

## Pricing / pitch notes
- Setup fee: _[placeholder — Lydia to approve, nothing quoted yet]_
- Monthly care/retainer: _[placeholder]_
- Bundle with website + Meta ads: _[placeholder]_
- Meta conversation/template costs pass-through: _[placeholder]_

## Limitations (prototype)
- Rule-based intents (keywords), not LLM — deliberate: predictable, no
  hallucinated prices. LLM layer can sit on top later with config as truth.
- Date/time stored as free text ("Saturday 2pm"); reminder due = +24h from
  booking. Production: parse to real datetime + calendar availability checks.
- No payments, no multi-staff calendars, single business per deployment.
- Template messages needed for out-of-window follow-ups (see step 6).
- Owner notification is a WhatsApp message/stub log, no dashboard yet.
