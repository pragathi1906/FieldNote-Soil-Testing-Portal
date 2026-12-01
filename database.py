"""SQLite setup and small database helpers for the soil testing portal."""

import os
import secrets
import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('farmer', 'lab', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS soil_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    farmer_id INTEGER NOT NULL REFERENCES users(id),
    farm_name TEXT NOT NULL,
    location TEXT NOT NULL,
    land_area REAL NOT NULL CHECK (land_area > 0),
    crop_to_grow TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Submitted'
        CHECK (status IN ('Submitted', 'Received', 'In Testing', 'Completed')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL UNIQUE REFERENCES soil_requests(id),
    tested_by INTEGER NOT NULL REFERENCES users(id),
    ph REAL NOT NULL CHECK (ph >= 0 AND ph <= 14),
    nitrogen REAL NOT NULL CHECK (nitrogen >= 0),
    phosphorus REAL NOT NULL CHECK (phosphorus >= 0),
    potassium REAL NOT NULL CHECK (potassium >= 0),
    organic_carbon REAL NOT NULL CHECK (organic_carbon >= 0),
    electrical_conductivity REAL NOT NULL CHECK (electrical_conductivity >= 0),
    crop_recommendation TEXT NOT NULL,
    fertilizer_recommendation TEXT NOT NULL,
    published INTEGER NOT NULL DEFAULT 0,
    published_at TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def get_db():
    """Return the request-scoped SQLite connection."""
    if "db" not in g:
        database_path = current_app.config["DATABASE"]
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(database_path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def _get_secret_key(instance_path):
    """Use a configured key or create a persistent local development key."""
    configured_key = os.environ.get("SECRET_KEY")
    if configured_key:
        return configured_key

    key_path = Path(instance_path) / "secret_key"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if not key_path.exists():
        key_path.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_path.read_text(encoding="utf-8").strip()


def init_db(app):
    """Create the schema and add a first admin when the database is new."""
    database_path = app.config["DATABASE"]
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)

    admin_exists = connection.execute(
        "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
    ).fetchone()
    if admin_exists is None:
        username = os.environ.get("INITIAL_ADMIN_USERNAME", "admin")
        password = os.environ.get("INITIAL_ADMIN_PASSWORD") or secrets.token_urlsafe(16)
        email = os.environ.get("INITIAL_ADMIN_EMAIL", "admin@localhost")
        connection.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
            (username, email, generate_password_hash(password)),
        )

    connection.commit()
    connection.close()


def configure_database(app):
    """Set secure defaults and register connection cleanup."""
    app.secret_key = app.config.get("SECRET_KEY") or _get_secret_key(app.instance_path)
    app.config.setdefault("DATABASE", str(Path(app.instance_path) / "soil_portal.sqlite3"))
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    secure_cookie_setting = os.environ.get("SESSION_COOKIE_SECURE")
    if secure_cookie_setting is not None:
        app.config["SESSION_COOKIE_SECURE"] = secure_cookie_setting.lower() in {
            "1", "true", "yes", "on"
        }
    else:
        app.config.setdefault("SESSION_COOKIE_SECURE", False)
    app.teardown_appcontext(close_db)
