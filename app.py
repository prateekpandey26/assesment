import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

DB_PATH = os.getenv("DB_PATH", "app.db")
SECRET = os.getenv("APP_SECRET", "change-me-in-production")
PORT = int(os.getenv("PORT", "8080"))
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "24"))


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect_db() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','member')),
                created_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                owner_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(owner_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS project_members (
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                PRIMARY KEY(project_id, user_id),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL CHECK(status IN ('todo','in_progress','done')) DEFAULT 'todo',
                assigned_to INTEGER,
                due_date TEXT,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(assigned_to) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 150000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, saved = stored.split("$", 1)
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 150000).hex()
        return hmac.compare_digest(saved, check)
    except Exception:
        return False


def issue_token(user_id: int, role: str) -> str:
    exp = int((datetime.now(timezone.utc) + timedelta(hours=TOKEN_TTL_HOURS)).timestamp())
    payload = f"{user_id}:{role}:{exp}"
    sig = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode()


def decode_token(token: str):
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        uid, role, exp, sig = raw.split(":", 3)
        payload = f"{uid}:{role}:{exp}"
        expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        if int(exp) < int(datetime.now(timezone.utc).timestamp()):
            return None
        return {"id": int(uid), "role": role}
    except Exception:
        return None


def get_request_json(environ):
    length = int(environ.get("CONTENT_LENGTH") or 0)
    body = environ["wsgi.input"].read(length).decode() if length else "{}"
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return None


def json_response(start_response, status_code, payload):
    phrases = {200: "OK", 201: "Created", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 409: "Conflict"}
    body = json.dumps(payload).encode()
    headers = [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
        ("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS"),
    ]
    start_response(f"{status_code} {phrases.get(status_code, 'OK')}", headers)
    return [body]


def current_user(environ):
    auth = environ.get("HTTP_AUTHORIZATION", "")
    if not auth.startswith("Bearer "):
        return None
    return decode_token(auth.split(" ", 1)[1])


def is_member(cur, project_id, user_id):
    return cur.execute("SELECT 1 FROM project_members WHERE project_id=? AND user_id=?", (project_id, user_id)).fetchone() is not None


def app(environ, start_response):
    method = environ["REQUEST_METHOD"]
    path = environ["PATH_INFO"]

    if method == "OPTIONS":
        return json_response(start_response, 200, {"ok": True})
    if path == "/health":
        return json_response(start_response, 200, {"status": "ok", "timestamp": utc_now_iso()})

    if path == "/" and method == "GET":
        with open("index.html", "rb") as f:
            body = f.read()
        start_response("200 OK", [("Content-Type", "text/html"), ("Content-Length", str(len(body)))])
        return [body]

    if path == "/api/auth/signup" and method == "POST":
        data = get_request_json(environ)
        if not data:
            return json_response(start_response, 400, {"error": "Invalid JSON body"})
        name, email, password = (data.get("name", "").strip(), data.get("email", "").strip().lower(), data.get("password", ""))
        role = data.get("role", "member")
        if not name or "@" not in email or len(password) < 6:
            return json_response(start_response, 400, {"error": "Valid name, email and password>=6 required"})
        if role not in ("admin", "member"):
            return json_response(start_response, 400, {"error": "Role must be admin or member"})
        try:
            with connect_db() as conn:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO users(name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                    (name, email, hash_password(password), role, utc_now_iso()),
                )
                uid = cur.lastrowid
            return json_response(start_response, 201, {"token": issue_token(uid, role), "user": {"id": uid, "name": name, "email": email, "role": role}})
        except sqlite3.IntegrityError:
            return json_response(start_response, 409, {"error": "Email already exists"})

    if path == "/api/auth/login" and method == "POST":
        data = get_request_json(environ)
        if not data:
            return json_response(start_response, 400, {"error": "Invalid JSON body"})
        email, password = data.get("email", "").strip().lower(), data.get("password", "")
        with connect_db() as conn:
            cur = conn.cursor()
            row = cur.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return json_response(start_response, 401, {"error": "Invalid credentials"})
        return json_response(start_response, 200, {"token": issue_token(row["id"], row["role"]), "user": {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"]}})

    if not path.startswith("/api/"):
        return json_response(start_response, 404, {"error": "Not found"})

    user = current_user(environ)
    if not user:
        return json_response(start_response, 401, {"error": "Unauthorized"})

    with connect_db() as conn:
        cur = conn.cursor()

        if path == "/api/projects" and method == "POST":
            if user["role"] != "admin":
                return json_response(start_response, 403, {"error": "Admin only"})
            data = get_request_json(environ) or {}
            name = data.get("name", "").strip()
            if not name:
                return json_response(start_response, 400, {"error": "Project name required"})
            cur.execute("INSERT INTO projects(name,description,owner_id,created_at) VALUES (?,?,?,?)", (name, data.get("description", ""), user["id"], utc_now_iso()))
            project_id = cur.lastrowid
            cur.execute("INSERT INTO project_members(project_id,user_id) VALUES(?,?)", (project_id, user["id"]))
            return json_response(start_response, 201, {"id": project_id, "name": name})

        if path == "/api/projects" and method == "GET":
            rows = cur.execute("""
                SELECT p.id, p.name, p.description, p.owner_id, p.created_at
                FROM projects p JOIN project_members pm ON pm.project_id = p.id
                WHERE pm.user_id=? ORDER BY p.id DESC
            """, (user["id"],)).fetchall()
            return json_response(start_response, 200, {"projects": [dict(r) for r in rows]})

        if path == "/api/project-members" and method == "POST":
            if user["role"] != "admin":
                return json_response(start_response, 403, {"error": "Admin only"})
            data = get_request_json(environ) or {}
            project_id, member_id = data.get("project_id"), data.get("user_id")
            if not project_id or not member_id:
                return json_response(start_response, 400, {"error": "project_id and user_id required"})
            if not is_member(cur, project_id, user["id"]):
                return json_response(start_response, 403, {"error": "You are not part of this project"})
            cur.execute("INSERT OR IGNORE INTO project_members(project_id,user_id) VALUES(?,?)", (project_id, member_id))
            return json_response(start_response, 201, {"message": "Member added"})

        if path == "/api/tasks" and method == "POST":
            data = get_request_json(environ) or {}
            project_id, title = data.get("project_id"), data.get("title", "").strip()
            if not project_id or not title:
                return json_response(start_response, 400, {"error": "project_id and title required"})
            if not is_member(cur, project_id, user["id"]):
                return json_response(start_response, 403, {"error": "Not a member of project"})
            status = data.get("status", "todo")
            if status not in ("todo", "in_progress", "done"):
                return json_response(start_response, 400, {"error": "Invalid status"})
            assigned_to = data.get("assigned_to")
            if assigned_to and not is_member(cur, project_id, assigned_to):
                return json_response(start_response, 400, {"error": "Assignee must be project member"})
            cur.execute("""
                INSERT INTO tasks(project_id,title,description,status,assigned_to,due_date,created_by,created_at)
                VALUES(?,?,?,?,?,?,?,?)
            """, (project_id, title, data.get("description", ""), status, assigned_to, data.get("due_date"), user["id"], utc_now_iso()))
            return json_response(start_response, 201, {"id": cur.lastrowid})

        if path == "/api/tasks" and method == "GET":
            qs = parse_qs(environ.get("QUERY_STRING", ""))
            project_id = qs.get("project_id", [None])[0]
            query = """
                SELECT t.*, u.name AS assigned_name
                FROM tasks t
                LEFT JOIN users u ON u.id = t.assigned_to
                WHERE t.project_id IN (SELECT project_id FROM project_members WHERE user_id=?)
            """
            params = [user["id"]]
            if project_id:
                query += " AND t.project_id=?"
                params.append(project_id)
            query += " ORDER BY t.id DESC"
            rows = cur.execute(query, params).fetchall()
            return json_response(start_response, 200, {"tasks": [dict(r) for r in rows]})

        if path.startswith("/api/tasks/") and method == "PUT":
            tid = path.split("/")[-1]
            data = get_request_json(environ) or {}
            task = cur.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
            if not task:
                return json_response(start_response, 404, {"error": "Task not found"})
            if not is_member(cur, task["project_id"], user["id"]):
                return json_response(start_response, 403, {"error": "Not a member of project"})
            status = data.get("status", task["status"])
            if status not in ("todo", "in_progress", "done"):
                return json_response(start_response, 400, {"error": "Invalid status"})
            assigned_to = data.get("assigned_to", task["assigned_to"])
            if assigned_to and not is_member(cur, task["project_id"], assigned_to):
                return json_response(start_response, 400, {"error": "Assignee must be project member"})
            due_date = data.get("due_date", task["due_date"])
            cur.execute("UPDATE tasks SET status=?, assigned_to=?, due_date=? WHERE id=?", (status, assigned_to, due_date, tid))
            return json_response(start_response, 200, {"message": "Task updated"})

        if path == "/api/dashboard" and method == "GET":
            rows = cur.execute("SELECT status, due_date FROM tasks WHERE project_id IN (SELECT project_id FROM project_members WHERE user_id=?)", (user["id"],)).fetchall()
            today = datetime.now(timezone.utc).date().isoformat()
            metrics = {"total": len(rows), "todo": 0, "in_progress": 0, "done": 0, "overdue": 0}
            for row in rows:
                metrics[row["status"]] += 1
                if row["due_date"] and row["due_date"] < today and row["status"] != "done":
                    metrics["overdue"] += 1
            return json_response(start_response, 200, metrics)

    return json_response(start_response, 404, {"error": "Not found"})


if __name__ == "__main__":
    init_db()
    print(f"Server running on http://localhost:{PORT}")
    make_server("", PORT, app).serve_forever()
