# LifeFlow - Your Life, Simplified

A full-stack personal life management dashboard built with Flask and SQLite.

## Run locally

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
py app.py
```

Open http://127.0.0.1:5000 and create an account.

The app includes tasks, study planning, finance tracking, goals, notes, digital locker uploads, charts, authentication, and an optional AI assistant. Without an API key, the assistant uses a local smart fallback.
