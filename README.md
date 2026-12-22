# LifeFlow - Your Life, Simplified

LifeFlow is a premium personal life management SaaS built to bring everyday tasks, study plans, finances, goals, notes, documents, and AI guidance into one calm workspace.

## Highlights

- Secure registration and login with Flask-Login and password hashing
- Task manager with deadlines, priorities, completion filters, and editing
- Study planner with subjects, sessions, progress tracking, and focus timer UI
- Finance tracker with income, expenses, categories, charts, and Indian currency support
- Goals and savings with animated progress indicators and editing
- Notes workspace with search, pinning, colors, and editing
- Digital locker with authenticated file uploads, categories, downloads, and deletion
- AI assistant with optional API integration and a local fallback mode
- Responsive premium SaaS interface with animations, dark/light mode, mobile navigation, and charts

## Tech stack

Python, Flask, SQLite, Flask-Login, HTML5, CSS3, JavaScript, Chart.js, Lucide Icons, Gunicorn.

## Screenshots

### Landing page

![LifeFlow landing page](docs/screenshots/landing.png)

### Authentication

![LifeFlow login page](docs/screenshots/login.png)

### Dashboard

![LifeFlow desktop dashboard](docs/screenshots/dashboard-desktop.png)

![LifeFlow mobile dashboard](docs/screenshots/dashboard-mobile.png)

### Finance tracker

![LifeFlow finance tracker](docs/screenshots/finance.png)

### AI assistant

![LifeFlow AI assistant](docs/screenshots/assistant.png)

### Animated solar hero

![LifeFlow solar hero](docs/screenshots/solar-hero.png)

## Run locally

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
py app.py
```

Open http://127.0.0.1:5000 and create an account.

The AI assistant works in local smart-fallback mode without a key. Set `AI_API_KEY` and optionally `AI_API_URL` in `.env` for a compatible chat completion API.

## Deployment

The repository includes `Procfile` and `railway.toml` for Railway deployment. Do not commit `.env`, the local SQLite database, or uploaded personal files.

