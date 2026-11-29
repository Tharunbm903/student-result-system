"""Cloud-Based Student Result Management System
A small Flask + SQLite app for managing students, subjects, marks and results.
"""
import os
import re
import secrets
import sqlite3
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "results.db"))
PASS_PERCENT = 35  # minimum percent needed in EVERY subject

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# --------------------------------------------------------------------------
# Database helpers
# --------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    usn TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    semester INTEGER NOT NULL CHECK (semester BETWEEN 1 AND 8),
    email TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    semester INTEGER NOT NULL CHECK (semester BETWEEN 1 AND 8),
    max_marks INTEGER NOT NULL CHECK (max_marks > 0)
);
CREATE TABLE IF NOT EXISTS marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    marks_obtained REAL NOT NULL CHECK (marks_obtained >= 0),
    UNIQUE (student_id, subject_id)
);
"""

SAMPLE_STUDENTS = [
    ("Aarav Sharma", "1CS21CS001", "Computer Science", 5, "aarav@example.com"),
    ("Diya Nair", "1CS21CS002", "Computer Science", 5, "diya@example.com"),
    ("Rohan Gowda", "1CS21CS003", "Computer Science", 5, "rohan@example.com"),
    ("Sneha Rao", "1CS21CS004", "Computer Science", 5, "sneha@example.com"),
    ("Karthik Iyer", "1CS21CS005", "Computer Science", 5, "karthik@example.com"),
]
SAMPLE_SUBJECTS = [
    ("CS501", "Software Engineering", 5, 100),
    ("CS502", "Computer Networks", 5, 100),
    ("CS503", "Database Management Systems", 5, 100),
    ("CS504", "Theory of Computation", 5, 100),
    ("CS505", "Web Technologies", 5, 100),
]
# marks listed in the same order as SAMPLE_SUBJECTS (None = not entered)
SAMPLE_MARKS = {
    "1CS21CS001": [88, 76, 92, 81, 85],   # pass
    "1CS21CS002": [67, 72, 58, 64, 70],   # pass
    "1CS21CS003": [45, 38, 52, 41, 49],   # pass (narrow)
    "1CS21CS004": [78, 30, 66, 71, 60],   # fail: 30 < 35 in Networks
    "1CS21CS005": [34, 55, 48, 62, 51],   # fail: 34 < 35 in SE
}


def init_db():
    """Create tables and, on a brand-new database, seed admin + sample data."""
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)

    if db.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0:
        username = os.environ.get("ADMIN_USERNAME", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "admin123")
        db.execute("INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                   (username, generate_password_hash(password)))

        db.executemany("INSERT INTO students (name, usn, department, semester, email) "
                       "VALUES (?, ?, ?, ?, ?)", SAMPLE_STUDENTS)
        db.executemany("INSERT INTO subjects (code, name, semester, max_marks) "
                       "VALUES (?, ?, ?, ?)", SAMPLE_SUBJECTS)
        for usn, values in SAMPLE_MARKS.items():
            sid = db.execute("SELECT id FROM students WHERE usn = ?", (usn,)).fetchone()[0]
            for (code, *_), m in zip(SAMPLE_SUBJECTS, values):
                subj = db.execute("SELECT id FROM subjects WHERE code = ?", (code,)).fetchone()[0]
                db.execute("INSERT INTO marks (student_id, subject_id, marks_obtained) "
                           "VALUES (?, ?, ?)", (sid, subj, m))
    db.commit()
    db.close()


# --------------------------------------------------------------------------
# Security: login protection + CSRF
# --------------------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "admin_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, description="Invalid or missing form token. Reload the page and try again.")


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,59}$")
USN_RE = re.compile(r"^[A-Z0-9]{5,20}$")
CODE_RE = re.compile(r"^[A-Z0-9]{2,15}$")


def validate_student(form):
    name = form.get("name", "").strip()
    usn = form.get("usn", "").strip().upper()
    dept = form.get("department", "").strip()
    email = form.get("email", "").strip().lower()
    sem_raw = form.get("semester", "").strip()
    errors = []
    if not NAME_RE.match(name):
        errors.append("Name must be 2-60 characters (letters, spaces, . ' -).")
    if not USN_RE.match(usn):
        errors.append("USN must be 5-20 letters/digits with no spaces.")
    if not (2 <= len(dept) <= 60):
        errors.append("Department must be 2-60 characters.")
    if not EMAIL_RE.match(email) or len(email) > 100:
        errors.append("Enter a valid email address.")
    if not sem_raw.isdigit() or not 1 <= int(sem_raw) <= 8:
        errors.append("Semester must be a number from 1 to 8.")
    data = dict(name=name, usn=usn, department=dept, email=email,
                semester=int(sem_raw) if sem_raw.isdigit() else sem_raw)
    return data, errors


def validate_subject(form):
    name = form.get("name", "").strip()
    code = form.get("code", "").strip().upper()
    sem_raw = form.get("semester", "").strip()
    max_raw = form.get("max_marks", "").strip()
    errors = []
    if not (2 <= len(name) <= 80):
        errors.append("Subject name must be 2-80 characters.")
    if not CODE_RE.match(code):
        errors.append("Subject code must be 2-15 letters/digits with no spaces.")
    if not sem_raw.isdigit() or not 1 <= int(sem_raw) <= 8:
        errors.append("Semester must be a number from 1 to 8.")
    if not max_raw.isdigit() or not 1 <= int(max_raw) <= 1000:
        errors.append("Maximum marks must be a whole number from 1 to 1000.")
    data = dict(name=name, code=code,
                semester=int(sem_raw) if sem_raw.isdigit() else sem_raw,
                max_marks=int(max_raw) if max_raw.isdigit() else max_raw)
    return data, errors


# --------------------------------------------------------------------------
# Result calculation
# --------------------------------------------------------------------------
def fmt(n):
    """Show 80.0 as 80 and 79.5 as 79.5."""
    return int(n) if float(n).is_integer() else round(float(n), 2)


def get_result(student_id):
    """Return subject-wise rows plus total, percentage and pass/fail status."""
    rows = get_db().execute(
        """SELECT s.code, s.name, s.max_marks, m.marks_obtained
           FROM marks m JOIN subjects s ON s.id = m.subject_id
           WHERE m.student_id = ? ORDER BY s.semester, s.code""",
        (student_id,)).fetchall()
    subjects, total, max_total, all_pass = [], 0.0, 0, True
    for r in rows:
        obtained, maximum = r["marks_obtained"], r["max_marks"]
        pct = obtained / maximum * 100
        ok = pct >= PASS_PERCENT
        all_pass = all_pass and ok
        total += obtained
        max_total += maximum
        subjects.append(dict(code=r["code"], name=r["name"], max=maximum,
                             obtained=fmt(obtained), percent=round(pct, 2),
                             passed=ok))
    if not subjects:
        return dict(subjects=[], total=0, max_total=0, percentage=0, status="No Marks")
    return dict(subjects=subjects, total=fmt(total), max_total=max_total,
                percentage=round(total / max_total * 100, 2),
                status="Pass" if all_pass else "Fail")


# --------------------------------------------------------------------------
# Auth routes
# --------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("dashboard" if "admin_id" in session else "login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = get_db().execute("SELECT * FROM admins WHERE username = ?",
                                 (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["username"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_subjects = db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
    passed = failed = 0
    for s in db.execute("SELECT id FROM students").fetchall():
        status = get_result(s["id"])["status"]
        if status == "Pass":
            passed += 1
        elif status == "Fail":
            failed += 1
    return render_template("dashboard.html", total_students=total_students,
                           total_subjects=total_subjects, passed=passed,
                           failed=failed, pending=total_students - passed - failed)


# --------------------------------------------------------------------------
# Student management
# --------------------------------------------------------------------------
@app.route("/students")
@login_required
def students():
    rows = get_db().execute("SELECT * FROM students ORDER BY usn").fetchall()
    return render_template("students.html", students=rows)


@app.route("/students/add", methods=["GET", "POST"])
@login_required
def add_student():
    form = {}
    if request.method == "POST":
        form, errors = validate_student(request.form)
        if not errors:
            try:
                get_db().execute(
                    "INSERT INTO students (name, usn, department, semester, email) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (form["name"], form["usn"], form["department"],
                     form["semester"], form["email"]))
                get_db().commit()
                flash("Student added successfully.", "success")
                return redirect(url_for("students"))
            except sqlite3.IntegrityError:
                errors.append(f"A student with USN {form['usn']} already exists.")
        for e in errors:
            flash(e, "danger")
    return render_template("student_form.html", student=form, mode="Add")


@app.route("/students/<int:sid>/edit", methods=["GET", "POST"])
@login_required
def edit_student(sid):
    db = get_db()
    student = db.execute("SELECT * FROM students WHERE id = ?", (sid,)).fetchone()
    if student is None:
        abort(404)
    form = dict(student)
    if request.method == "POST":
        form, errors = validate_student(request.form)
        form["id"] = sid
        if not errors:
            try:
                db.execute(
                    "UPDATE students SET name=?, usn=?, department=?, semester=?, email=? "
                    "WHERE id=?",
                    (form["name"], form["usn"], form["department"],
                     form["semester"], form["email"], sid))
                db.commit()
                flash("Student updated successfully.", "success")
                return redirect(url_for("students"))
            except sqlite3.IntegrityError:
                errors.append(f"A student with USN {form['usn']} already exists.")
        for e in errors:
            flash(e, "danger")
    return render_template("student_form.html", student=form, mode="Edit")


@app.route("/students/<int:sid>/delete", methods=["POST"])
@login_required
def delete_student(sid):
    db = get_db()
    db.execute("DELETE FROM students WHERE id = ?", (sid,))
    db.commit()
    flash("Student and their marks were deleted.", "info")
    return redirect(url_for("students"))


# --------------------------------------------------------------------------
# Subject management
# --------------------------------------------------------------------------
@app.route("/subjects")
@login_required
def subjects():
    rows = get_db().execute("SELECT * FROM subjects ORDER BY semester, code").fetchall()
    return render_template("subjects.html", subjects=rows)


@app.route("/subjects/add", methods=["GET", "POST"])
@login_required
def add_subject():
    form = {"max_marks": 100}
    if request.method == "POST":
        form, errors = validate_subject(request.form)
        if not errors:
            try:
                get_db().execute(
                    "INSERT INTO subjects (code, name, semester, max_marks) VALUES (?, ?, ?, ?)",
                    (form["code"], form["name"], form["semester"], form["max_marks"]))
                get_db().commit()
                flash("Subject added successfully.", "success")
                return redirect(url_for("subjects"))
            except sqlite3.IntegrityError:
                errors.append(f"Subject code {form['code']} already exists.")
        for e in errors:
            flash(e, "danger")
    return render_template("subject_form.html", subject=form, mode="Add")


@app.route("/subjects/<int:sub_id>/edit", methods=["GET", "POST"])
@login_required
def edit_subject(sub_id):
    db = get_db()
    subject = db.execute("SELECT * FROM subjects WHERE id = ?", (sub_id,)).fetchone()
    if subject is None:
        abort(404)
    form = dict(subject)
    if request.method == "POST":
        form, errors = validate_subject(request.form)
        form["id"] = sub_id
        if not errors:
            top = db.execute("SELECT MAX(marks_obtained) FROM marks WHERE subject_id = ?",
                             (sub_id,)).fetchone()[0]
            if top is not None and top > form["max_marks"]:
                errors.append(f"Maximum marks cannot be below existing marks ({fmt(top)}).")
        if not errors:
            try:
                db.execute("UPDATE subjects SET code=?, name=?, semester=?, max_marks=? "
                           "WHERE id=?",
                           (form["code"], form["name"], form["semester"],
                            form["max_marks"], sub_id))
                db.commit()
                flash("Subject updated successfully.", "success")
                return redirect(url_for("subjects"))
            except sqlite3.IntegrityError:
                errors.append(f"Subject code {form['code']} already exists.")
        for e in errors:
            flash(e, "danger")
    return render_template("subject_form.html", subject=form, mode="Edit")


@app.route("/subjects/<int:sub_id>/delete", methods=["POST"])
@login_required
def delete_subject(sub_id):
    db = get_db()
    db.execute("DELETE FROM subjects WHERE id = ?", (sub_id,))
    db.commit()
    flash("Subject and its marks were deleted.", "info")
    return redirect(url_for("subjects"))


# --------------------------------------------------------------------------
# Marks management
# --------------------------------------------------------------------------
@app.route("/marks", methods=["GET", "POST"])
@login_required
def marks():
    db = get_db()
    all_students = db.execute("SELECT id, name, usn, semester FROM students ORDER BY usn").fetchall()
    selected_id = request.values.get("student_id", "").strip()
    student, rows = None, []

    if selected_id.isdigit():
        student = db.execute("SELECT * FROM students WHERE id = ?", (int(selected_id),)).fetchone()

    if student:
        rows = db.execute(
            """SELECT s.id, s.code, s.name, s.max_marks, m.marks_obtained
               FROM subjects s
               LEFT JOIN marks m ON m.subject_id = s.id AND m.student_id = ?
               WHERE s.semester = ? ORDER BY s.code""",
            (student["id"], student["semester"])).fetchall()

        if request.method == "POST":
            errors, updates = [], []
            for r in rows:
                raw = request.form.get(f"marks_{r['id']}", "").strip()
                if raw == "":
                    updates.append((r["id"], None))
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    errors.append(f"{r['code']}: '{raw}' is not a number.")
                    continue
                if value != value or value < 0 or value > r["max_marks"]:
                    errors.append(f"{r['code']}: marks must be between 0 and {r['max_marks']}.")
                    continue
                updates.append((r["id"], round(value, 2)))
            if errors:
                for e in errors:
                    flash(e, "danger")
            else:
                for sub_id, value in updates:
                    if value is None:
                        db.execute("DELETE FROM marks WHERE student_id=? AND subject_id=?",
                                   (student["id"], sub_id))
                    else:
                        db.execute(
                            """INSERT INTO marks (student_id, subject_id, marks_obtained)
                               VALUES (?, ?, ?)
                               ON CONFLICT(student_id, subject_id)
                               DO UPDATE SET marks_obtained = excluded.marks_obtained""",
                            (student["id"], sub_id, value))
                db.commit()
                flash("Marks saved successfully.", "success")
                return redirect(url_for("marks", student_id=student["id"]))
    return render_template("marks.html", students=all_students, student=student,
                           rows=rows, fmt=fmt)


# --------------------------------------------------------------------------
# Results, search and marks card
# --------------------------------------------------------------------------
@app.route("/results")
@login_required
def results():
    out = []
    for s in get_db().execute("SELECT * FROM students ORDER BY usn").fetchall():
        out.append((s, get_result(s["id"])))
    return render_template("results.html", results=out)


@app.route("/search")
@login_required
def search():
    q = request.args.get("q", "").strip()[:60]
    found = []
    if q:
        like = f"%{q}%"
        rows = get_db().execute(
            "SELECT * FROM students WHERE usn LIKE ? OR name LIKE ? ORDER BY usn LIMIT 10",
            (like, like)).fetchall()
        found = [(s, get_result(s["id"])) for s in rows]
    return render_template("search.html", q=q, found=found)


@app.route("/marksheet/<int:sid>")
@login_required
def marksheet(sid):
    student = get_db().execute("SELECT * FROM students WHERE id = ?", (sid,)).fetchone()
    if student is None:
        abort(404)
    return render_template("marksheet.html", student=student, result=get_result(sid))


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, message=e.description), 400


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="Page not found."), 404


# Create the database automatically when the app starts (also under gunicorn).
init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1",
            port=int(os.environ.get("PORT", 5000)))
