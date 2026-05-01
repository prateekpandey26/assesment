# Team Task Manager (Full-Stack)

This project includes a backend API plus a simple browser UI for authentication, project management, task assignment, and dashboard tracking with role-based access control.

## Features
- Signup/Login authentication
- Roles: Admin / Member
- Project creation and team member assignment
- Task creation, assignment, status updates
- Dashboard metrics with overdue counting
- SQL schema with relational constraints

## Stack
- Python WSGI app (`app.py`)
- SQLite database
- Vanilla HTML/CSS/JS frontend (`index.html`)
- Railway deployment files (`Procfile`, `railway.json`)

## Local Run
```bash
python app.py
```
Open:
- App UI: `http://localhost:8080/`
- Health: `http://localhost:8080/health`

## Core API Endpoints
- `POST /api/auth/signup`
- `POST /api/auth/login`
- `POST /api/projects` (admin)
- `GET /api/projects`
- `POST /api/project-members` (admin)
- `POST /api/tasks`
- `GET /api/tasks`
- `PUT /api/tasks/:id`
- `GET /api/dashboard`

## Deploy on Railway
1. Push this repo to GitHub.
2. Create Railway project from GitHub repo.
3. Railway will run `python app.py` from `Procfile`/`railway.json`.
4. Set environment variable `APP_SECRET` to a secure random value.
5. Open the generated Railway domain.

## Submission Fields
- Live URL: _replace with your Railway URL_
- GitHub Repo: _replace with repo URL_
- README: ✅

## Automated Smoke Test
Run local smoke test after starting server:
```bash
BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh
```

For Railway:
```bash
BASE_URL=https://your-app.up.railway.app ./scripts/smoke_test.sh
```
