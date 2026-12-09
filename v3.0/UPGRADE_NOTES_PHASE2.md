# Phase 2 — Cleanup and optimisation

Branch: `upgrade/phase-2-cleanup`. Tag before the cleanup:
`archive-before-cleanup`.

No UI change and no behaviour change. Every URL path and URL name is
what it was — `leave_management/urls.py` is byte-for-byte unchanged —
and the French interface is untouched except where a template now reads
a precomputed number instead of calling a model property. The 410-test
suite passes with `DEBUG=True` and with `DEBUG=False`.

Phase 1 was merged into `main` first: it had not been, despite
appearances, and `main` was 17 commits behind.

---

## 1. What changed

### Deleted

| Path | Why |
|---|---|
`v1.0/`, `v2.0/` | 84 files, 584 KB of superseded code |
`leave_management/views_old.py` | 466 lines, replaced in Phase 1 |
`leave_management/views.py.backup` | stale copy (was untracked) |
`templates/.../hr_dashboard.html.old` | stale copy |
`templates/.../delete_user.html` | orphaned — the only view that rendered it was `views_old.py` |
`static/bootstrap-icons-1.11.0.zip` | 1.7 MB source archive; the extracted `.css` is what is served |
`setup_files.sh` | **not** a setup script: it overwrote `views.py` with a 2025 version through heredocs |
`setup_postgresql.sh` | contained a hard-coded database password |
`render.yaml`, `README_RENDER.md` | production is the VPS, not Render |
`README.md` (v3.0), `README_POSTGRESQL.md`, `README_VPS.md`, `DEPLOYMENT_GUIDE.md` | consolidated, see below |
`matplotlib`, `pytz` | dependencies nothing used |

Kept on purpose: `build.sh` (still the VPS migrate/collectstatic step),
`backup_database.py`, `fixtures/holidays.json`, and
`static/css/bootstrap.min.css.map` — it is referenced by a
`sourceMappingURL` comment inside `bootstrap.min.css`, so deleting half
of a vendored pair would 404 in devtools for no real gain.

### Documentation

Six overlapping documents became two: `README.md` at the repo root and
`docs/DEPLOY_VPS.md`. The old VPS guide was 1000 lines containing two
near-identical copies of the whole procedure which had drifted apart —
one said the database user was `leave_user`, the other
`leave_management_user`, and production uses the latter.

### Structure

`models.Role`, `models.LeaveStatus` and `models.AuditAction` replace 60
role literals and 79 status literals. **The stored values and the French
labels are byte-identical** to what migration 0004 recorded, which
Django confirms: `makemigrations` detects no change, so there is no
migration for this. `tests/test_choices.py` pins every value and label.

`views.py`, 1289 lines, became a `views/` package of seven modules
(`common`, `dashboards`, `requests`, `reviews`, `users`, `holidays`,
`reports`). `views/__init__.py` re-exports every view, so `urls.py` did
not change.

Business logic moved to `services/`:

| Module | Owns |
|---|---|
`balance.py` | entitlement, used, pending, remaining, available; year-aware counting; overlap lookup |
`workflow.py` | all six status transitions, each with its audit entry and notifications |
`notifications.py` | rendering and queueing e-mail |

The five e-mail bodies — 210 lines of French prose that were
triple-quoted f-strings inside `views.py` — are now
`templates/emails/*.txt`, one file per notification, plain text. The
first non-empty line of each file is the subject.

`date.today()` and `datetime.now()` are gone in favour of
`timezone.localdate()` / `timezone.now()`. The VPS runs UTC and the
company works in Africa/Tunis, so between 23:00 and midnight the two
calendars differ by a day: a request submitted at 23:30 on 31 December
was charged to the wrong entitlement year.

**The legacy `decision_at` and `decision_by` columns are still written.**
You asked to stop only if nothing read them. Something does: the Django
admin displays both in the `LeaveRequest` fieldset. Writing them costs
two assignments; not writing them would show blanks in the admin for
every new request.

### Performance

Measured by rendering each page with 3 employees and then with 30:

| Page | before (3 → 30) | after (3 → 30) |
|---|---|---|
`manage_users` | 47 → **290** | 8 → **8** |
`hr_dashboard` | 31 → **193** | 11 → **11** |
`generate_annual_report` | 64 → **145** | 21 → **21** |
`ceo_dashboard` | 15 → 42 | 12 → 12 |
`employee_dashboard` | 15 → 15 | 10 → 10 |
`reports_page` | 10 → 10 | 10 → 10 |

Nothing grows with the size of the team any more.
`tests/test_query_counts.py` asserts the 3-employee and 30-employee
counts are equal, so an N+1 reintroduced in any of these paths fails the
suite.

`manage_users` was the worst because the N+1 was in the **template**: it
asks for `user.remaining_days` three times and `user.balance_adjustment`
twice per row, and each property issues its own queries. The view now
precomputes the list with `balances_for` and the template reads
`user.balance`. Same numbers, same markup.

`matplotlib` was imported at module level in `pdf_reports.py` — and so
loaded into every gunicorn worker at startup, roughly 50 MB with numpy —
while nothing in the file ever called it: no figure, no `savefig`, no
`plt`. Removing it entirely is better than deferring the import; the
comment left in its place says to import it inside the drawing function
if charts are added later.

### E-mail

Notifications are no longer sent during the web request. Each one is a
row in the new `email_outbox` table, written **inside the same
transaction** as the decision that caused it, and a systemd timer sends
it a minute later.

This is a deliberate departure from "queue with
`transaction.on_commit`". An `on_commit` hook runs *after* the commit,
so a crash in between loses the notification silently. An INSERT inside
the transaction cannot be lost, and still rolls back with a failed
decision — which is the other half of what `on_commit` would have given.
There is a test for each direction.

`manage.py send_queued_emails` retries up to 5 times with growing delays
(1, 5, 15, 60 minutes), then marks the row FAILED with the SMTP error in
`last_error`. It claims each row with a status-guarded UPDATE, so the
timer and a manual run never send the same message twice, and it returns
rows stranded in SENDING for over 15 minutes to the queue so a run that
dies mid-send loses nothing. The queue is visible read-only in the
Django admin under « Emails en attente ».

### Tooling

`pyproject.toml` configures ruff (79 columns, py311, migrations
excluded). `requirements-dev.txt` adds ruff and pip-audit.
`v3.0/Makefile` wraps the usual commands — `make help` lists them.

---

## 2. Migrations

Two, both purely additive. `migrate --plan` before applying:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate --plan
```

**0006_emailoutbox** — one `CREATE TABLE email_outbox` and one
`CREATE INDEX` on it. Nothing existing is touched.

**0007_indexes** — six `CREATE INDEX` statements and nothing else:

```sql
CREATE INDEX "user_role_idx"            ON "users" ("role");
CREATE INDEX "leave_status_idx"         ON "leave_requests" ("status");
CREATE INDEX "leave_user_status_idx"    ON "leave_requests" ("user_id", "status");
CREATE INDEX "leave_dates_idx"          ON "leave_requests" ("start_date", "end_date");
CREATE INDEX "leave_status_start_idx"   ON "leave_requests" ("status", "start_date");
CREATE INDEX "adjust_user_year_idx"     ON "leave_adjustments" ("user_id", "year");
```

No column is added, altered or dropped and no data is rewritten. The
tables hold a few hundred rows, so the indexes build instantly.
Reversible with `migrate leave_management 0005`.

---

## 3. Dependencies

`pip-audit` on the old `requirements.txt` found **73 vulnerability
records in three packages**, and in two cases the version range in the
file was itself holding the fix out:

| Package | Was | Problem | Now |
|---|---|---|---|
gunicorn | 21.2.0 | PYSEC-2026-1433, -1434, fixed in 22.0.0 — pin said `<22.0` | **27.0.1** |
Pillow | 10.4.0 | 69 records, fixed from 12.x — pin said `<11.0` | **13.0.0** |
Django | 5.2.12 | several records, fixed in later 5.2.x | **5.2.20** |

`make audit` now reports **No known vulnerabilities found**.

Django stays on the 5.2 LTS line; 6.x is a major upgrade, not a cleanup.
reportlab stays on 4.x for the same reason. Every dependency is now an
exact pin, so the server installs what was tested.

Pillow cannot be removed even though nothing in this project imports it:
`reportlab/lib/utils.py` does `from PIL import Image` at module level.

---

## 4. New `.env` variables

**None.** Phase 2 adds no configuration.

---

## 5. Deploying

The full procedure is `docs/DEPLOY_VPS.md`. The Phase 2 specifics:

### 5.1 Back up

```bash
sudo -u postgres pg_dump leave_management_db > ~/backup_before_phase2_$(date +%F).sql
```

### 5.2 Pull and install

> **Order matters.** `pip install` and `migrate` must both finish before
> the restart. The code expects the `email_outbox` table; between
> deploying and creating it, every submission and every decision would
> answer HTTP 500.

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git fetch origin && sudo -u www-data git checkout upgrade/phase-2-cleanup && sudo -u www-data git pull origin upgrade/phase-2-cleanup
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/pip install -r requirements.txt
```

That upgrade removes matplotlib, numpy and pytz and installs new
gunicorn, Pillow and Django patch releases. To be sure nothing stale is
left behind:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/pip uninstall -y matplotlib pytz 2>/dev/null; true
```

### 5.3 Migrate and collect

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

### 5.4 Check

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py check --deploy
```

Still exactly two warnings, `security.W005` and `security.W021` — the
deliberate HSTS scope from Phase 1. Anything else is a real problem.

### 5.5 The e-mail timer — required

**Without this, no notification is ever sent.** The application only
queues now.

```bash
sudo nano /etc/systemd/system/leave_management-emails.service
```

```ini
[Unit]
Description=Gestion des Congés — send queued e-mails
After=network.target postgresql.service

[Service]
Type=oneshot
User=www-data
Group=www-data
WorkingDirectory=/var/www/leave_management/v3.0
EnvironmentFile=/var/www/leave_management/v3.0/.env
ExecStart=/var/www/leave_management/v3.0/venv/bin/python manage.py send_queued_emails
```

```bash
sudo nano /etc/systemd/system/leave_management-emails.timer
```

```ini
[Unit]
Description=Drain the Gestion des Congés e-mail queue every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=15s
Unit=leave_management-emails.service

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now leave_management-emails.timer
```

```bash
systemctl list-timers leave_management-emails.timer --no-pager
```

### 5.6 Restart gunicorn

```bash
sudo systemctl restart leave_management && sudo systemctl status leave_management --no-pager
```

### 5.7 Verify

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py send_queued_emails --verbosity 2
```

Then in a browser: submit a test request as an employee, and confirm
within a minute that the RH received the e-mail. If not, the queue and
the exact SMTP error are in the admin under « Emails en attente ».

```bash
journalctl -u leave_management-emails -n 20 --no-pager
```

### 5.8 Rolling back

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git checkout main && sudo -u www-data venv/bin/pip install -r requirements.txt && sudo -u www-data venv/bin/python manage.py collectstatic --no-input && sudo systemctl restart leave_management
```

```bash
sudo systemctl disable --now leave_management-emails.timer
```

The two migrations can stay: the Phase 1 code ignores the extra table
and the extra indexes. Drop them only if you want to, with
`migrate leave_management 0005`, **before** checking out the older code.

Anything still sitting in `email_outbox` when you roll back will not be
sent, because the older code sends inline. Drain the queue first:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py send_queued_emails
```

---

## 6. Running the suite

```bash
cd v3.0 && make test
```

```bash
cd v3.0 && make test-prod
```

| Target | Does |
|---|---|
`make test` | 410 tests on SQLite |
`make test-prod` | the same with `DEBUG=False` |
`make lint` / `make format` | ruff |
`make check` | `check --deploy` with production-like values |
`make audit` | `pip-audit` on the pinned requirements |
`make emails` | drain the outbox once, as the timer does |
