"""Local simulator — test full conversations in terminal, no credentials needed.

Usage:
  python3 simulate.py            # interactive chat as a demo customer
  python3 simulate.py --demo     # scripted demo conversation
Try: hi / prices / how much is braids? / book / human
"""
import sys, tempfile, os
from bot import Engine, run_followups
from datetime import datetime, timedelta, timezone

PHONE = "+447700900123"  # demo customer


def make_engine():
    tmp = tempfile.mkdtemp()
    return Engine(db_path=os.path.join(tmp, "sim.db"),
                  sender=lambda to, body, dry_run=None: print(f"  [owner notify → {to}] {body}"))


def chat(engine, text):
    print(f"You: {text}")
    reply = engine.handle(PHONE, text)
    print(f"Bot: {reply if reply else '(silent — human has taken over)'}\n")


def demo():
    e = make_engine()
    for msg in ["hi", "how much is braids?", "book", "Ada Lovelace",
                "Braids", "Saturday 2pm", "yes"]:
        chat(e, msg)
    print("--- follow-ups due in 25h (reminder) ---")
    for phone, kind, msg in run_followups(
            e, at=datetime.now(timezone.utc) + timedelta(hours=25), dry_run=True):
        print(f"[{kind} → {phone}] {msg}")
    print("\n--- handover ---")
    chat(e, "I want to speak to a human")
    chat(e, "hello?")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        e = make_engine()
        print("Demo salon simulator. Type messages, Ctrl-C to quit. Try: hi / prices / book")
        try:
            while True:
                chat(e, input("You: ").strip() or "hi")
        except (KeyboardInterrupt, EOFError):
            print("\nBye!")
