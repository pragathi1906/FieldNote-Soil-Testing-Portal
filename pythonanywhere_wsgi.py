"""PythonAnywhere WSGI configuration template for FieldNote.

Copy this file's contents into the WSGI configuration file shown on the
PythonAnywhere Web tab. Keep the secret key and SQLite database outside the
project directory and deployment archive.
"""

import os
import sys


PROJECT_DIR = os.environ.get(
    "FIELDNOTE_PROJECT_DIR", "/home/fieldnoteportal/soil_testing_portal"
)
SECRET_KEY_FILE = os.environ.get(
    "FIELDNOTE_SECRET_KEY_FILE",
    "/home/fieldnoteportal/.config/fieldnoteportal/secret_key",
)
DATABASE_PATH = os.environ.get(
    "FIELDNOTE_DATABASE",
    "/home/fieldnoteportal/.local/share/fieldnoteportal/soil_portal.sqlite3",
)

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

with open(SECRET_KEY_FILE, encoding="utf-8") as key_file:
    os.environ["SECRET_KEY"] = key_file.read().strip()

os.environ["DATABASE"] = DATABASE_PATH
os.environ["SESSION_COOKIE_SECURE"] = "true"

from app import create_app

application = create_app()
