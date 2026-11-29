# Cloud-Based Student Result Management System

A small, beginner-friendly web app for managing students, subjects and semester marks, calculating results, and printing marks cards.

**Stack:** Flask (Python) · SQLite · HTML/CSS · Bootstrap 5

## Features

- **Admin login** with hashed password and Flask sessions; all pages are protected
- **Dashboard** with total students, total subjects, passed and failed counts
- **Students:** add, view, edit, delete; duplicate USNs are rejected
- **Subjects:** add, edit, delete (name, code, semester, maximum marks)
- **Marks:** pick a student, enter or update marks for every subject of their semester
- **Results:** total, percentage and Pass/Fail calculated automatically
  (pass = at least **35% in every subject**)
- **Search** by USN or student name
- **Printable marks card** (use the Print button, or Ctrl+P)
- Sample data is created automatically on first run

## Project structure

```
student-result-system/
├── app.py              # Flask app: routes, database, result logic
├── requirements.txt    # Python dependencies
├── Procfile            # Start command for Render / Heroku-style hosts
├── render.yaml         # Optional Render blueprint
├── .gitignore
├── README.md
├── static/
│   └── style.css       # Blue and white theme, print styles
└── templates/
    ├── base.html       # Layout with sidebar
    ├── _macros.html    # Reusable result table and status badge
    ├── login.html
    ├── dashboard.html
    ├── students.html / student_form.html
    ├── subjects.html / subject_form.html
    ├── marks.html
    ├── results.html
    ├── search.html
    ├── marksheet.html  # Printable marks card
    └── error.html
```

The SQLite file `results.db` is created automatically the first time the app starts.

## Database tables

| Table      | Columns |
|------------|---------|
| `admins`   | id, username (unique), password_hash |
| `students` | id, name, usn (unique), department, semester, email |
| `subjects` | id, code (unique), name, semester, max_marks |
| `marks`    | id, student_id, subject_id, marks_obtained (one row per student and subject) |

## Run locally in VS Code

1. Install **Python 3.10+** and **VS Code** (with the Python extension).
2. Open the `student-result-system` folder in VS Code (File > Open Folder).
3. Open the terminal (Terminal > New Terminal) and run:

**Windows (PowerShell)**
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```
If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process Bypass` first.

**macOS / Linux**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

4. Open <http://127.0.0.1:5000> in your browser.
5. Log in with **username `admin`** and **password `admin123`**.

> The default password is only for local testing. Set your own with the environment variables below.

### Optional environment variables

| Variable          | Purpose | Default |
|-------------------|---------|---------|
| `SECRET_KEY`      | Signs session cookies. **Set a long random value in production.** | dev value |
| `ADMIN_USERNAME`  | Admin username created on first run | `admin` |
| `ADMIN_PASSWORD`  | Admin password created on first run | `admin123` |
| `DATABASE_PATH`   | Where the SQLite file is stored | `results.db` next to `app.py` |

The admin is created only when the database is brand new. To change credentials later, delete `results.db` and restart (this also resets the data to the samples).

## Deploy on Render (step by step)

1. **Push the project to GitHub.**
   ```bash
   git init
   git add .
   git commit -m "Student result system"
   git branch -M main
   git remote add origin https://github.com/<your-username>/student-result-system.git
   git push -u origin main
   ```
   (Create the empty repository on github.com first.)
2. Sign in at <https://render.com> (you can use your GitHub account).
3. Click **New +** > **Web Service** and connect your GitHub repository.
4. Fill in the settings:
   - **Language / Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Instance type:** Free
5. Under **Environment Variables**, add:
   - `SECRET_KEY` = a long random string (for example the output of `python -c "import secrets; print(secrets.token_hex(32))"`)
   - `ADMIN_USERNAME` = your admin username
   - `ADMIN_PASSWORD` = a strong password
   - `PYTHON_VERSION` = `3.12.3` (optional but recommended)
6. Click **Create Web Service**. Wait for the build to finish; Render shows a URL like `https://student-result-system.onrender.com`.
7. Open the URL and log in with the credentials you set.

Alternatively, choose **New +** > **Blueprint** and select the repo; Render reads `render.yaml` and you only need to supply `ADMIN_PASSWORD`.

### Important notes about the free tier

- **The disk is temporary.** On Render's free plan the SQLite file is wiped whenever the service restarts or redeploys, so data returns to the sample data. This is fine for a demo. To keep data permanently, use a paid instance with a **Persistent Disk** (mount it at `/var/data` and set `DATABASE_PATH=/var/data/results.db`), or move to a hosted database.
- Free services sleep after inactivity, so the first request after a pause can take about a minute.
- Other Python hosts (Railway, PythonAnywhere, Heroku) also work: the `Procfile` already contains `web: gunicorn app:app`.

## How results are calculated

- Total = sum of marks obtained over the subjects that have marks entered
- Percentage = total / sum of maximum marks x 100
- Status = **Pass** only if every subject has at least 35% of its maximum marks; otherwise **Fail**
- A student with no marks entered shows "No Marks" and is not counted as passed or failed

## Security notes

- Passwords are stored as salted hashes (Werkzeug)
- Pages require login; sessions use signed, HTTP-only cookies
- Every form has a CSRF token and all inputs are validated on the server
- Database queries are parameterised (no SQL injection)
