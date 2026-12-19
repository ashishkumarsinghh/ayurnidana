"""Web persistence with revocable sessions and upgrade of legacy password hashes."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

_DB_PATH = os.getenv("AYURNIDANA_API_DB_PATH", str(Path(__file__).resolve().parents[2] / "data/ayurnidana_v2.db"))
SESSION_SECONDS = 86400

@contextmanager
def _db():
    if os.getenv("VERCEL") and not os.getenv("AYURNIDANA_API_DB_PATH"):
        raise RuntimeError("Account storage requires AYURNIDANA_API_DB_PATH on a persistent disk.")
    Path(_DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL, full_name TEXT,
                age INTEGER DEFAULT 35, gender TEXT DEFAULT 'Other',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS consultations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                chief_complaint TEXT, symptoms TEXT, primary_condition TEXT,
                sanskrit_name TEXT, dosha_scores TEXT, treatment_summary TEXT,
                case_sheet_md TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS consultations_user_id ON consultations(user_id, id);
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
        """)
        with conn:
            yield conn
    finally:
        conn.close()

def _public_user(row):
    return {key: row[key] for key in ("id", "username", "email", "full_name", "age", "gender")}

def _hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600_000).hex()
    return f"pbkdf2_sha256$600000${salt}${digest}"

def _verify_password(password, encoded):
    if not encoded.startswith("pbkdf2_sha256$"):
        return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), encoded)
    try:
        _, iterations, salt, expected = encoded.split("$")
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def authenticate_user(identity, password):
    with _db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=? OR email=?", (identity.strip().lower(), identity.strip().lower())).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            return False, "Incorrect username or password.", None
        if not row["password_hash"].startswith("pbkdf2_sha256$"):
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (_hash_password(password), row["id"]))
        return True, "Signed in.", _public_user(row)

def register_user(username, email, password, full_name, age, gender):
    username, email = username.strip().lower(), email.strip().lower()
    if len(username) < 3 or "@" not in email or len(password) < 8:
        return False, "Use a username of at least 3 characters, a valid email, and a password of at least 8 characters.", None
    try:
        with _db() as conn:
            conn.execute("INSERT INTO users (username,email,password_hash,full_name,age,gender) VALUES (?,?,?,?,?,?)", (username, email, _hash_password(password), full_name.strip() or username, age, gender))
            row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            return True, "Account created!", _public_user(row)
    except sqlite3.IntegrityError:
        return False, "Username or email already in use.", None

def create_session(user_id):
    token = secrets.token_urlsafe(32)
    with _db() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at<=?", (int(time.time()),))
        conn.execute("INSERT INTO sessions VALUES (?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), user_id, int(time.time()) + SESSION_SECONDS))
    return token

def get_session_user(token):
    if not token:
        return None
    with _db() as conn:
        row = conn.execute("SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires_at>?", (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
        return _public_user(row) if row else None

def delete_session(token):
    with _db() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))

def save_consultation(user_id, chief_complaint, symptoms, primary_condition, sanskrit_name, dosha_scores, treatment_summary, case_sheet_md):
    with _db() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise ValueError("Unknown account")
        cursor = conn.execute("""INSERT INTO consultations
            (user_id,chief_complaint,symptoms,primary_condition,sanskrit_name,dosha_scores,treatment_summary,case_sheet_md)
            VALUES (?,?,?,?,?,?,?,?)""", (user_id, chief_complaint, json.dumps(symptoms), primary_condition, sanskrit_name, json.dumps(dosha_scores), treatment_summary, case_sheet_md))
        return cursor.lastrowid

def get_user_consultations(user_id):
    with _db() as conn:
        rows = conn.execute("SELECT * FROM consultations WHERE user_id=? ORDER BY id DESC", (user_id,)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["symptoms"] = json.loads(item["symptoms"] or "{}")
        item["dosha_scores"] = json.loads(item["dosha_scores"] or "{}")
        result.append(item)
    return result
