# Smart Food Waste Reduction & Food Donation Platform (HarvestBridge)

A complete, beginner-friendly full-stack web application built for a **third-semester Computer Science & Engineering (AI & ML)** project. It connects restaurants, individual donors, and NGOs on one digital platform to reduce surplus food wastage and coordinate dry grocery donations during natural calamities.

## Key Features

- **Home Landing Page** with hero call-to-action, two distinct module cards, how-it-works section, demonstration impact stats (computed directly from SQLite), and sample NGO profiles.
- **Module 1 — Food Waste Management** (Deep Forest Green theme): For restaurants and food businesses to submit surplus food, view an explainable pickup urgency score, get ranked NGO recommendations, and see a clear food-safety responsibility disclaimer.
- **Module 2 — Natural Calamity Relief Management** (Visually separate Slate & Warm Amber theme): For individual citizens donating sealed dry groceries (`Rice`, `Wheat`, `Pulses`, `Sugar`, `Other essential groceries`).
- **Role-Based Authentication**: Registration and login for Restaurant Donors, Individual Donors, and NGOs using hashed passwords (`werkzeug.security`) and secure Flask session cookies.
- **Donor Dashboard**: Total, pending, accepted/in-transit, and completed KPI cards, offline-safe HTML5 Canvas charts, donation history table, status tracking links, and edit workflow for Pending/Accepted donations.
- **NGO Dashboard**: NGO profile summary, food vs relief filters, incoming queue sorted by priority score, Accept/Reject actions, and workflow progression: **Pending → Accepted → Collected → Delivered**.
- **Donation Tracking**: Lookup by donation code (e.g. `FD-DEMO-102` or `CR-DEMO-201`), visual 4-stage progress stepper, and full SQLite status history log.
- **Vehicle & GPS Tracking**: Interactive **Leaflet.js + OpenStreetMap** map (with automatic offline schematic canvas fallback), clearly labelled **simulated route playback**, and separated **ESP32 + NEO-6M** hardware integration structure (`gps_tracker.py` + `POST /api/gps/update`).
- **AIML Recommendation & Food-Risk Review**: Honest, explainable rule-based scoring paired with **Scikit-learn `TfidfVectorizer` + cosine similarity** (`recommendation.py` & `food_risk.py`).
- **Contact Us**: Working form saved directly in SQLite (`contact_messages` table).
- **Health Check Endpoint**: `GET /health` verifies server and SQLite connectivity for cloud hosting monitors.

## Technologies Used

- **Frontend:** HTML5 (Jinja2 templates), CSS3, Vanilla JavaScript, HTML5 Canvas charts, Leaflet.js + OpenStreetMap
- **Backend:** Python 3, Flask, Gunicorn (for Linux production hosting on Render)
- **Database:** SQLite3 (auto-created at `database/food_donation.db`, or custom `SQLITE_DB_PATH`)
- **AIML:** Transparent rule-based scoring + Scikit-learn (`TfidfVectorizer`, `cosine_similarity`)

## Folder Structure

```text
smart_food_donation/
├── app.py                  # Flask routes, auth, API endpoints, /health check
├── database.py             # SQLite schema, WAL mode & demonstration seed data
├── recommendation.py       # NGO matcher (weighted rules + scikit-learn TF-IDF)
├── food_risk.py            # Rule-based food-risk review & prioritisation
├── gps_tracker.py          # ESP32 + NEO-6M integration & simulated waypoints
├── requirements.txt        # Python dependencies (Flask, scikit-learn, gunicorn)
├── Procfile                # Production startup command for Render / PaaS hosts
├── render.yaml             # Optional Render Blueprint configuration
├── .python-version         # Python 3.12.8 pin for reliable wheel installs on Render
├── .env.example            # Example environment variables (no real secrets)
├── .gitignore              # Excludes venv, cache, .env, and local .db files
├── database/
│   ├── README.txt          # Keeps database folder present in Git
│   └── food_donation.db    # Auto-created locally (ignored by Git)
├── templates/              # 14 Jinja2 HTML templates
├── static/
│   ├── css/style.css       # Complete responsive visual theme
│   ├── js/                 # main.js, charts.js, tracking.js
│   └── images/             # logo.svg, hero-visual.svg
└── README.md
```

## Installation & Local Execution

1. Open a terminal inside the `smart_food_donation` folder:
   ```bash
   cd smart_food_donation
   ```

2. (Recommended) Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Run locally:
   ```bash
   python app.py
   ```
   *(On Windows, `FLASK_DEBUG` defaults to `false`; set `FLASK_DEBUG=true` only while actively editing code.)*

5. Open in your browser:
   ```text
   http://127.0.0.1:5000
   ```

### Demo Login Accounts

The database auto-seeds sample accounts on first startup (password for all demo accounts is **`demo1234`**):

| Role | Email | Password |
| --- | --- | --- |
| Restaurant Donor (Food Waste) | `restaurant@demo.local` | `demo1234` |
| Individual Donor (Relief Groceries) | `individual@demo.local` | `demo1234` |
| NGO Coordinator | `ngo@demo.local` | `demo1234` |

## Environment Variables

| Variable | Required in Production? | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | **Yes** | Keeps Flask login sessions secure and consistent across restarts. Render generates this automatically with `render.yaml`. |
| `FLASK_DEBUG` | No (default `false`) | Keep `false` on public servers so stack traces are never exposed. |
| `PORT` | Automatic on Render | Hosting provider sets the port automatically. |
| `SQLITE_DB_PATH` | Optional | Custom path for the SQLite file (for example, a Render Persistent Disk mount like `/var/data/food_donation.db`). Defaults to `database/food_donation.db`. |
| `SESSION_COOKIE_SECURE` | Automatic on Render | Marks session cookies HTTPS-only on Render (`RENDER=true`). Keep unset/false for local HTTP testing. |

Never commit a real `.env` file or secret key to GitHub. See `.env.example` for a safe template.

## Upload Project to GitHub

Run these commands inside `C:\Users\lenovo\cp\smart_food_donation`:

1. Create a new empty repository on GitHub (do **not** initialize it with a README or `.gitignore`).
2. Initialize Git and check which files will be uploaded:
   ```bash
   git init
   git status
   ```
   Confirm that `database/food_donation.db`, `__pycache__/`, `.venv/`, and `.env` are **not** listed (they are excluded by `.gitignore`).
3. Commit and push (replace `<YOUR_GITHUB_REPO_URL>` with your real repository URL):
   ```bash
   git add .
   git commit -m "Prepare Smart Food Donation Platform for deployment"
   git branch -M main
   git remote add origin <YOUR_GITHUB_REPO_URL>
   git push -u origin main
   ```

## Deploy on Render

### Option A: Manual Web Service (Easiest to Follow)
1. Go to [render.com](https://render.com) and sign in with GitHub.
2. Click **New + → Web Service** and select your uploaded repository.
3. Configure these settings:
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120`
   - **Health Check Path:** `/health`
   - **Instance Type:** `Free`
4. Open **Environment Variables** and add:
   - `SECRET_KEY` → click **Generate** (or paste a random 64-character hex string)
   - `FLASK_DEBUG` → `false`
   - `PYTHON_VERSION` → `3.12.8`
5. Click **Create Web Service** and wait for the build to finish.
6. Test the generated public URL (including `/health`, `/login`, `/food-waste`, `/calamity-relief`, `/aiml`, and `/vehicle-tracking`).

### Option B: Render Blueprint (`render.yaml`)
Since `render.yaml` is already included, you can also choose **New + → Blueprint** in Render and select the repository — Render will auto-fill the build command, start command, health check, Python version, and generated `SECRET_KEY`.

## Important SQLite Persistence Limitations on Free Hosting

Your project intentionally keeps **SQLite** (no hidden database swap), which works great for college demos and testing — **but be aware of these free-tier hosting limits**:

1. **Ephemeral Filesystem on Render Free Tier:** Whenever Render redeploys your app, restarts the service, or spins down after inactivity and wakes back up, the local container filesystem resets. Any newly registered accounts, donations, or contact messages created on the deployed site will disappear and revert to the seeded demo records on startup.
2. **Single-Writer Concurrency:** That is why the start command uses `--workers 1 --threads 4` and SQLite runs in WAL mode (`PRAGMA journal_mode = WAL`) — safe for demo/student traffic, but not built for heavy multi-server traffic.
3. **Cold Starts:** Render free web services sleep after ~15 minutes without requests; the first visit after sleep can take 30–60 seconds to wake up.
4. **How to Persist Real Data Later:**
   - Attach a **Render Persistent Disk** (paid plan) and set `SQLITE_DB_PATH=/var/data/food_donation.db`, **or**
   - Migrate `database.py` to a managed PostgreSQL database (for example, Render Postgres, Neon, or Supabase) when moving beyond a college prototype.

## Honest Disclosures (Project Review)

1. **AIML Prototype:** `recommendation.py` uses transparent weighted scoring + Scikit-learn TF-IDF cosine similarity, and `food_risk.py` uses an explainable rule-based rubric. They are not claimed to be trained deep-learning or medical safety models.
2. **GPS Tracking:** No physical ESP32/NEO-6M hardware is connected by default. Vehicle positions shown on `/vehicle-tracking` are clearly labelled **simulated demonstration coordinates**.
3. **Sample Data:** Seeded impact metrics, sample NGO profiles (marked `(Demo)`), and contact numbers are demonstration data.
4. **Food Safety:** Physical inspection, storage hygiene, and safe consumption verification remain the responsibility of the donor and receiving NGO.
