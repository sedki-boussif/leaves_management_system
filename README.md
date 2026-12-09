# Gestion des Congés

Leave management for Étoile Formation: employees request leave, HR
reviews it, the Directeur Général decides. Django 5.2, PostgreSQL,
French interface throughout.

The application lives in **`v3.0/`**. That path is not cosmetic — the
production systemd unit and nginx site both point at
`/var/www/leave_management/v3.0/`, so the directory must keep its name.
Versions 1.0 and 2.0 were removed in the Phase 2 cleanup and remain in
git history under the tag `archive-before-cleanup`.

## What it does

Two-stage approval. An employee submits a request; HR approves or
rejects it; if HR approves, it goes to the Directeur Général for the
final decision. Every transition is written to an audit log and
notified by e-mail.

| Role | Can |
|---|---|
`EMPLOYEE` | submit, cancel and follow their own requests |
`HR` | review pending requests, manage employees, holidays, balances, reports |
`CEO` | take the final decision, manage holidays, reports |
superuser | everything, plus create and manage HR and CEO accounts |

Leave is counted in working days: **Monday to Saturday**, excluding
Sundays and the public holidays recorded in the application. A leave
that straddles 31 December is charged to each year for the days actually
taken in it.

## Layout

```
.
├── README.md                     this file
├── docs/DEPLOY_VPS.md            production deployment procedure
├── .env.example                  every configuration variable, documented
└── v3.0/
    ├── manage.py
    ├── build.sh                  migrate + collectstatic + holidays
    ├── backup_database.py
    ├── requirements.txt           runtime dependencies
    ├── requirements-dev.txt       lint and audit tooling
    ├── UPGRADE_NOTES_PHASE1.md    security hardening (merged)
    ├── UPGRADE_NOTES_PHASE2.md    cleanup and optimisation (merged)
    ├── leave_management/          the application
    ├── leave_management_project/  settings, root URLconf, WSGI
    ├── templates/                 French UI, Django templates
    └── static/                    Bootstrap 5, served by WhiteNoise
```

## Local setup

Requires Python 3.11+ and, unless you use the SQLite option below,
PostgreSQL.

```bash
git clone <repository-url> && cd leave_management_system
```

```bash
python3 -m venv venv && ./venv/bin/pip install -r v3.0/requirements.txt
```

```bash
cp .env.example .env && chmod 600 .env
```

Edit `.env`: set `SECRET_KEY` (see the comment in the file for how to
generate one), `DEBUG=True` for local work, and the `DB_*` values. Then:

```bash
cd v3.0 && ../venv/bin/python manage.py migrate
```

```bash
cd v3.0 && ../venv/bin/python manage.py createsuperuser
```

```bash
cd v3.0 && ../venv/bin/python manage.py populate_tunisia_holidays
```

Run it:

```bash
cd v3.0 && ../venv/bin/python manage.py runserver
```

The application is at <http://127.0.0.1:8000/etoile-formation-conge/>.
Sign in as the superuser you just created, then create the HR and
Directeur Général accounts from « Gérer les utilisateurs » — only a
superuser may hand out those two roles.

## Running the tests

```bash
cd v3.0 && USE_SQLITE=True ../venv/bin/python manage.py test leave_management
```

`USE_SQLITE=True` swaps in an in-memory SQLite database. It is there
because the production PostgreSQL role has no `CREATEDB` privilege and
cannot create a test database; it is never set on the server. If your
local role does have `CREATEDB`, dropping the variable runs the same
suite on PostgreSQL.

The suite must also pass with production settings, which is how two
Phase 1 bugs were found:

```bash
cd v3.0 && env DEBUG=False SECRET_KEY=x-long-enough-key-for-the-checks-0123456789 ALLOWED_HOSTS=example.tn USE_SQLITE=True ../venv/bin/python manage.py test leave_management
```

## Everyday commands

A `Makefile` in `v3.0/` wraps the usual ones:

```bash
cd v3.0 && make help
```

| Target | Does |
|---|---|
`make test` | the full suite on SQLite |
`make test-prod` | the full suite with production settings |
`make lint` | `ruff check` |
`make format` | `ruff format` |
`make run` | the development server |
`make check` | `manage.py check --deploy` with production-like values |
`make audit` | `pip-audit` against `requirements.txt` |

## Deployment

See **[docs/DEPLOY_VPS.md](docs/DEPLOY_VPS.md)**. In short: nginx
terminates TLS and proxies over a unix socket to gunicorn, which systemd
supervises; PostgreSQL is local; certbot handles certificates.

Two things that will bite you if skipped, both explained in that
document: `pip install` and `migrate` must finish **before** the
restart, and nginx must send `X-Forwarded-Proto` and `X-Real-IP`.

## Security

Covered in `v3.0/UPGRADE_NOTES_PHASE1.md`: brute-force lockout
(django-axes, two tiers), production security headers, role-escalation
rules, and a `security.log` recording who did what to whom. No account
is ever created by a deploy script.
