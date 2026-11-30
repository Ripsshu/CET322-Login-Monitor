"""
Login Monitor - CET322 Track D
--------------------------------
A small Flask web app that:
  * shows a login page,
  * records EVERY login attempt (username, IP address, time, success or failure)
    in a PostgreSQL database,
  * shows a dashboard that flags usernames and IP addresses with
    FAIL_LIMIT or more failed attempts inside the last WINDOW_MINUTES minutes.

All settings come from environment variables, so the same code works on the
VM (Stage 1), in Docker (Stage 2), on Kubernetes (Stage 3) and in the hybrid
setup (Stage 4). Only the variables change, never the code.
"""

import os
import time
from functools import wraps

import psycopg2
import psycopg2.extras
from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

# ---------------------------------------------------------------------------
# Settings (read from environment variables, with safe defaults for testing)
# ---------------------------------------------------------------------------
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "loginmonitor")
DB_USER = os.environ.get("DB_USER", "loginmon")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "loginmon")

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
FAIL_LIMIT = int(os.environ.get("FAIL_LIMIT", "5"))          # failures ...
WINDOW_MINUTES = int(os.environ.get("WINDOW_MINUTES", "10"))  # ... within this many minutes

# The test account created automatically the first time the app starts.
SEED_USERNAME = os.environ.get("SEED_USERNAME", "admin")
SEED_PASSWORD = os.environ.get("SEED_PASSWORD", "Admin@123")

app = Flask(__name__)
app.secret_key = SECRET_KEY


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    """Open a new connection to PostgreSQL."""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        connect_timeout=5,
    )


def init_db(retries=10, delay=3):
    """Create the tables (if missing) and the seeded test user.

    Retries a few times because in Docker/Kubernetes the database may start
    a few seconds after the app.
    """
    for attempt in range(1, retries + 1):
        try:
            conn = get_db()
            break
        except psycopg2.OperationalError as exc:
            print(f"[init_db] database not ready (try {attempt}/{retries}): {exc}", flush=True)
            if attempt == retries:
                raise
            time.sleep(delay)

    with conn:
        with conn.cursor() as cur:
            # Only one app process at a time runs the setup (Gunicorn starts several).
            cur.execute("SELECT pg_advisory_xact_lock(322322)")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            SERIAL PRIMARY KEY,
                    username      VARCHAR(50) UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS login_attempts (
                    id           SERIAL PRIMARY KEY,
                    username     VARCHAR(50) NOT NULL,
                    ip_address   VARCHAR(45) NOT NULL,
                    success      BOOLEAN NOT NULL,
                    attempted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_attempts_time ON login_attempts (attempted_at)"
            )
            # The password is stored as a salted hash, never as plain text.
            cur.execute(
                """
                INSERT INTO users (username, password_hash)
                VALUES (%s, %s)
                ON CONFLICT (username) DO NOTHING
                """,
                (SEED_USERNAME, generate_password_hash(SEED_PASSWORD)),
            )
    conn.close()
    print("[init_db] database ready", flush=True)


def client_ip():
    """The visitor's IP address. Nginx passes it in the X-Real-IP header."""
    return (
        request.headers.get("X-Real-IP")
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or "unknown"
    )


def record_attempt(username, success):
    conn = get_db()
    with conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO login_attempts (username, ip_address, success) VALUES (%s, %s, %s)",
                (username[:50], client_ip()[:45], success),
            )
    conn.close()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("dashboard") if "user" in session else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
        conn.close()

        ok = row is not None and check_password_hash(row[0], password)
        record_attempt(username or "(empty)", ok)

        if ok:
            session["user"] = username
            return redirect(url_for("dashboard"))
        error = "Wrong username or password. This attempt has been recorded."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_db()
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        # Usernames with too many failures in the time window
        cur.execute(
            """
            SELECT username, COUNT(*) AS failures, MAX(attempted_at) AS last_attempt
            FROM login_attempts
            WHERE success = FALSE
              AND attempted_at > NOW() - make_interval(mins => %s)
            GROUP BY username
            HAVING COUNT(*) >= %s
            ORDER BY failures DESC
            """,
            (WINDOW_MINUTES, FAIL_LIMIT),
        )
        flagged_users = cur.fetchall()

        # IP addresses with too many failures in the time window
        cur.execute(
            """
            SELECT ip_address, COUNT(*) AS failures, MAX(attempted_at) AS last_attempt
            FROM login_attempts
            WHERE success = FALSE
              AND attempted_at > NOW() - make_interval(mins => %s)
            GROUP BY ip_address
            HAVING COUNT(*) >= %s
            ORDER BY failures DESC
            """,
            (WINDOW_MINUTES, FAIL_LIMIT),
        )
        flagged_ips = cur.fetchall()

        # The 50 most recent attempts
        cur.execute(
            """
            SELECT username, ip_address, success, attempted_at
            FROM login_attempts
            ORDER BY attempted_at DESC
            LIMIT 50
            """
        )
        recent = cur.fetchall()

        cur.execute(
            "SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE success = FALSE) AS failed FROM login_attempts"
        )
        totals = cur.fetchone()
    conn.close()

    flagged_names = {row["username"] for row in flagged_users}
    return render_template(
        "dashboard.html",
        flagged_users=flagged_users,
        flagged_ips=flagged_ips,
        flagged_names=flagged_names,
        recent=recent,
        totals=totals,
        fail_limit=FAIL_LIMIT,
        window=WINDOW_MINUTES,
        db_host=DB_HOST,
    )


@app.route("/health")
def health():
    """Simple check used by you (and later by Kubernetes) to see if the app and DB work."""
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        conn.close()
        return {"status": "ok", "database": DB_HOST}, 200
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)}, 500


# Create tables + test user when the app is loaded (by Gunicorn or by "python app.py").
init_db()

if __name__ == "__main__":
    # Development server only. On the VM, Gunicorn runs the app instead.
    app.run(host="0.0.0.0", port=8000, debug=False)
