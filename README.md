# MedVerify Backend

A Flask API that lets people check whether a medicine is on Kenya's Pharmacy and Poisons Board (PPB) register, and report suspicious products. Reports are reviewed by an admin before they become public.

The React frontend lives in [med-verify-frontend](https://github.com/adisacodes/med-verify-frontend).

**Live demo:** _coming soon_

> **Not affiliated with the PPB.** This is an independent project. A match on the register means a product is registered in Kenya. It cannot confirm that the specific pack in someone's hand is genuine, and "not found" does not prove a product is fake.

## Features

- Public search by product name, active ingredient, or registration number
- Exact verification by registration number
- Accounts with JWT login (12-hour sessions)
- Suspicious-product reports with optional map coordinates
- Admin review queue: reports start as `pending` and only `approved` ones are public, without the reporter's identity
- Reporters can see the status of their own reports
- Interactive API documentation (Swagger UI)
- Rate limiting, input validation, and production safety checks

## Tech stack

Python, Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-JWT-Extended, Flask-CORS, Flask-Limiter, Flasgger (Swagger UI). SQLite for local development, PostgreSQL for production.

## Project structure

```
app/
  __init__.py       app factory, CORS, rate limiting, production checks
  extensions.py     database, JWT, CORS, rate limiter, Swagger
  models/           Drug, User, Report
  routes/           drugs, auth, reports
  utils/auth.py     admin_required decorator
config.py           settings read from environment variables
run.py              development entry point (production: gunicorn run:app)
ppb_scraper.py      copies the PPB public register
import_ppb_data.py  loads the scraped CSV into the database
ppb_drug_register.csv / .json   snapshot of the register
```

## Getting started

```bash
git clone https://github.com/adisacodes/med-verify-backend.git
cd med-verify-backend
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Put two long random values in `.env` for `SECRET_KEY` and `JWT_SECRET_KEY`. Generate each with:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Create the tables, load the register snapshot, and start the server:

```bash
python3 -c "from app import create_app; from app.extensions import db; app = create_app(); app.app_context().push(); db.create_all(); print('Tables created')"
python3 import_ppb_data.py
python run.py
```

The API runs at `http://127.0.0.1:5000`. Interactive docs are at `http://127.0.0.1:5000/apidocs/`.

### Making an admin

Register an account (through the frontend or `POST /api/auth/register`), then promote it:

```bash
python3 -c "
from app import create_app
from app.extensions import db
from app.models.user import User

app = create_app()
with app.app_context():
    user = User.query.filter_by(email='you@example.com').first()
    user.role = 'admin'
    db.session.commit()
"
```

## API overview

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/health` | anyone | Health check |
| GET | `/api/drugs/search?q=` | anyone | Search the register |
| GET | `/api/drugs/verify?registration_number=` | anyone | Exact check of one number |
| GET | `/api/drugs/<id>` | anyone | One drug by internal id |
| POST | `/api/auth/register` | anyone | Create an account (10 per hour) |
| POST | `/api/auth/login` | anyone | Log in, returns a JWT (10 per minute) |
| POST | `/api/reports` | logged in | Submit a report (10 per hour, 30 per day) |
| GET | `/api/reports` | anyone | Approved reports only |
| GET | `/api/reports/mine` | logged in | Your own reports, with status |
| GET | `/api/reports/review?status=` | admin | Review queue |
| PATCH | `/api/reports/<id>/status` | admin | Approve or reject a report |

Registration numbers contain `/` characters, so verification takes the number as a query parameter, not part of the URL path.

## Where the data comes from

The register data is copied from the PPB's public product register (`products.pharmacyboardkenya.org`) by `ppb_scraper.py`, which waits 1.5 seconds between requests. The committed snapshot was taken in **September 2026** and holds about 3,000 unique products (3,224 rows scraped, with duplicates merged on import).

Limitations:

- It is a snapshot, so products registered after September 2026 will be missing until it is refreshed.
- The register's page order is not stable, so the snapshot may be incomplete.
- The scraper depends on the PPB site's current structure and may break if it changes.

To refresh:

```bash
python ppb_scraper.py
python3 import_ppb_data.py
```

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Database address (default: local SQLite file) |
| `SECRET_KEY`, `JWT_SECRET_KEY` | Long random values; required in production |
| `APP_ENV` | `development` (default) or `production`; production refuses to start with weak keys |
| `CORS_ORIGINS` | Comma-separated websites allowed to call the API |
| `BEHIND_PROXY` | Set to `1` only when running behind a host's proxy |
| `RATELIMIT_STORAGE_URI` | Shared store for rate limits when running several processes |

## Known limitations

- No photo upload yet
- No automated tests yet
- Reports are community observations; this app does not forward them to the PPB. For harm or official investigations, contact the PPB directly.

## License

See the `LICENSE` file.