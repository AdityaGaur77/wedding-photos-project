"""Add the demo wedding from sample_photos/ so you can click through every screen.

Usage:  py -3.11 scripts/seed_demo.py
Does nothing if the demo wedding exists already. Data goes to data/.
The app has the same thing as a button: Load the demo wedding.
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
os.environ.setdefault("SHAADILENS_DATA", os.path.join(BASE_DIR, "data"))

from app import db  # noqa: E402
from app.main import load_demo, DEMO_NAME  # noqa: E402

if __name__ == "__main__":
    db.init_db()
    r = load_demo()
    print(("Created" if r["created"] else "Already there:") + f" {DEMO_NAME} (id {r['id']}). Open http://127.0.0.1:8471")
