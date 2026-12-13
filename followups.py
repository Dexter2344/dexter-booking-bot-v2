"""Cron-ready follow-up runner: reminders + ghost-lead follow-ups.

Cron example (hourly):
  0 * * * * cd ~/workspace/whatsapp-booking-bot && python3 followups.py
Dry-run logging when WHATSAPP_TOKEN/PHONE_NUMBER_ID are unset.
"""
from bot import Engine, run_followups

if __name__ == "__main__":
    sent = run_followups(Engine())
    print(f"followups sent/logged: {len(sent)}")
    for phone, kind, _ in sent:
        print(f"  {kind} → {phone}")
