# Phase 1 — Security, logic fixes and tests

Branch: `upgrade/phase-1-security`

No UI redesign, no file restructuring — that is Phase 2. The French
interface, every URL under `/etoile-formation-conge/` and the admin path
are unchanged.

One new dependency: **django-axes** (brute-force login protection).

---

## 1. What changed

### Security

| | Before | Now |
|---|---|---|
| `build.sh` | created `admin/admin123`, `rh_admin/rh123456`, `ceo_admin/ceo123456` on every deploy, and reset the superuser's role and flags each run | creates no account; accounts come from `createsuperuser` and the app UI |
| New account password | fell back to `changeme123` when empty | required, and must pass Django's validators |
| Failed logins | unlimited | 5 failures → the (username, IP) pair is locked 30 minutes, with a French explanation |
| Production settings | none | HTTPS redirect, secure cookies, HSTS, HSTS proxy header, CSRF trusted origins, 8-hour sessions, `X-Frame-Options: DENY`, nosniff, referrer policy — all only when `DEBUG=False` |
| `SECRET_KEY` | `SECRET_KEY = SECRET_KEY = config(...)` | assigned once |
| Admin URL | hard-coded | `ADMIN_URL` env var, default unchanged |
| Who may create an RH or a Directeur Général | any RH or CEO account | only a superuser |
| Who may edit or delete an RH/CEO account | any RH or CEO account | only a superuser |
| Changing your own role / deleting yourself | possible | refused |
| Superuser login | **could not use the app at all** — endless redirect between `dashboard` and `hr_dashboard` | passes every role-restricted view |
| Decorators | `hr_required`, `ceo_required`, `hr_or_ceo_required`, none with `functools.wraps` | one `role_required(*roles)` |
| Audit of logins and account changes | nothing | `security.log`: logins, failures, lockouts, account/role/balance/entitlement changes, refused access |
| Missing django-axes | — | logs a warning instead of refusing to boot |
| `check --deploy` | 4 warnings (W004 HSTS, W008 SSL redirect, W012 session cookie, W016 CSRF cookie) | clean |

The superuser loop deserves a line of its own: `createsuperuser` cannot
set the application role, so a new superuser had role `EMPLOYEE`.
`dashboard` sent it to `hr_dashboard`, `hr_required` saw a non-HR role
and sent it back. The administrator could not reach a single page.

### Logic

| | Before | Now |
|---|---|---|
| Balance at submission | only `APPROVED` deducted, so 30 days could be requested over and over | `PENDING` and `HR_APPROVED` are deducted too; the page shows "Solde disponible : X jours (dont Y en attente de validation)" |
| Overlapping dates | allowed, charged twice | refused, naming the clashing period and its status |
| Two people deciding at once | two decisions on one request, the second overwriting the first | `transaction.atomic()` + row lock + status re-check; the second person is told nothing was saved |
| Balance at approval time | the review screens' balance blocks rendered **blank** — the templates referenced context the views never passed | figures re-read at decision time; a shortfall is a red warning that says the decision belongs to the RH/CEO, never a refusal |
| CEO comment | no field; `ceo_notes` was always set to `""` | optional on approval, **required on refusal**; saved, in the audit log, in the employee's e-mail, and on their dashboard |
| Leave across 31 December | all days charged to the starting year, none to the next | charged to each year for the days actually taken in it (`working_days_in_year`), dashboards and PDF report agree |
| `?year=abc` on the report | HTTP 500 | French message, redirect to the reports page |
| E-mail failures | `fail_silently=True` — silent, untraceable | logged to `app.log`; a dead SMTP server still never blocks an approval |
| Cancellation of an HR-approved request | the CEO was never notified (the code tested a status it had already overwritten) | the CEO is notified |

Two pre-existing bugs found along the way and fixed:

- the annual report's "Demandes rejetées" and "Demandes en attente"
  counters filtered on the status `REJECTED`, which no longer exists
  (it was split into `REJECTED_BY_HR` / `REJECTED_BY_CEO`), so both
  always read zero;
- the RH and CEO review screens had never shown their balance panel.

### Tests

`leave_management/tests.py` → `leave_management/tests/` package,
**261 tests**. `test_redirect.py` (a manual script) deleted.

```bash
# from v3.0/
USE_SQLITE=True python manage.py test leave_management
```

`USE_SQLITE=True` swaps in an in-memory SQLite database. It exists
because the production PostgreSQL role has no `CREATEDB` privilege and
cannot create a test database. **Never set it on the server.**

---

## 2. New `.env` variables

All have safe defaults — set only what you want to change. The full
documented list is in `.env.example`.

On the VPS the file systemd reads is
`/var/www/leave_management/v3.0/.env`.

```ini
# --- Admin path (default keeps the current URL) ---
ADMIN_URL=etoile-formation-conge/admin/

# --- Production hardening (ignored while DEBUG=True) ---
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_HSTS_SECONDS=3600                 # 1 h to start; raise later
SECURE_HSTS_INCLUDE_SUBDOMAINS=True      # False if a subdomain is still HTTP
SECURE_HSTS_PRELOAD=True                 # header directive only
CSRF_TRUSTED_ORIGINS=https://conge.mon-domaine.tn

# --- Sessions ---
SESSION_COOKIE_AGE=28800                 # 8 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE=True

# --- Brute-force protection ---
AXES_ENABLED=True
AXES_FAILURE_LIMIT=5
AXES_COOLOFF_MINUTES=30

# --- Logging ---
LOG_DIR=/var/www/leave_management/v3.0/logs
LOG_LEVEL=INFO
LOG_MAX_BYTES=5242880
LOG_BACKUP_COUNT=5

# --- E-mail ---
EMAIL_TIMEOUT=10

# --- Tests only, never on the server ---
# USE_SQLITE=True
```

### About `SECURE_HSTS_SECONDS`

A browser remembers HSTS for the full duration and **you cannot take it
back**. 3600 (one hour) is deliberate. Once HTTPS is proven on the
domain and its subdomains, raise it in steps: `86400` (a day), then
`2592000` (a month), then `31536000` (a year).

`SECURE_HSTS_PRELOAD=True` only adds the `preload` keyword to the
header. Nothing happens until you deliberately submit the domain at
hstspreload.org, which is effectively irreversible. Do not submit it
while `SECURE_HSTS_SECONDS` is 3600.

---

## 3. Deploying on the VPS

### 3.1 Back up first

```bash
sudo -u postgres pg_dump leave_management_db > ~/backup_before_phase1_$(date +%F).sql
```

### 3.2 Pull, install, migrate

> **Order matters.** `pip install` and `migrate` must both finish before
> you restart gunicorn. The new code asks django-axes about every login
> attempt, so between deploying the code and creating its tables **every
> login answers HTTP 500** — `relation "axes_accessattempt" does not
> exist`. Verified: that is exactly what happens if you restart early.
> Keep the service running on the old code until both steps are done; a
> restart is the last action.

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data git fetch origin
sudo -u www-data git checkout upgrade/phase-1-security
sudo -u www-data git pull origin upgrade/phase-1-security
```

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data venv/bin/pip install -r requirements.txt
```

Add the new variables to `.env` (section 2), then:

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data venv/bin/python manage.py migrate
```

**What `migrate` does**: it creates django-axes' own tables
(`axes_accessattempt`, `axes_accesslog`, `axes_accessfailurelog`,
`axes_accessattemptexpiration`) and, if it has not run on the server
yet, `leave_adjustments` from `0005_leaveadjustment`. Nothing alters or
drops an existing table — no change to `users`, `leave_requests`,
`holidays` or `audit_logs`. Verify before applying with:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate --plan
```

To roll the axes tables back: `manage.py migrate axes zero`.

### 3.3 Static files and the log directory

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

```bash
sudo install -d -o www-data -g www-data -m 750 /var/www/leave_management/v3.0/logs
```

If `LOG_DIR` points outside the project (e.g. `/var/log/gestion-conges`),
create it the same way — it must be writable by `www-data`. An
unwritable directory does not stop the site: logging falls back to the
console, readable with `journalctl -u leave_management`.

### 3.4 Check the configuration before restarting

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py check --deploy
```

This must print `System check identified no issues`. If it lists
warnings, fix `.env` before restarting — do not restart into a
configuration you have not checked.

### 3.5 nginx

The configuration documented in `README_VPS.md` already sends all four
headers the new settings need:

```nginx
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
```

**Confirm your live file actually has them**, because two things now
depend on it:

- `X-Forwarded-Proto` is how Django knows the original request was
  HTTPS. Without it, `SECURE_SSL_REDIRECT=True` sends the browser into
  a redirect loop.
- `X-Forwarded-For` / `X-Real-IP` is how the lockout identifies the
  client. Without them every visitor looks like the same address and one
  person's failures would lock everyone.

```bash
sudo grep -n "proxy_set_header" /etc/nginx/sites-available/leave_management
```

Add any that are missing inside the `location /` block, then:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

### 3.6 Restart

```bash
sudo systemctl restart leave_management && sudo systemctl status leave_management --no-pager
```

### 3.7 Verify

```bash
curl -sI https://conge.mon-domaine.tn/etoile-formation-conge/login/ | grep -iE "strict-transport|x-frame|content-type-options|referrer"
```

Then, in a browser:

0. the login page itself loads (if it answers 500, `migrate` did not
   run — see the warning in 3.2);
1. sign in as RH — the dashboard loads;
2. sign in as the **superuser** — you reach the RH dashboard instead of
   bouncing (this was broken before);
3. type a wrong password 5 times on a test account — the French lockout
   page appears;
4. unlock it (section 4);
5. open a report with a bad year:
   `/etoile-formation-conge/reports/annual/?year=abc` — a French message,
   not a 500.

```bash
sudo tail -f /var/www/leave_management/v3.0/logs/security.log
```

### 3.8 Rolling back

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data git checkout main
sudo -u www-data venv/bin/python manage.py collectstatic --no-input
sudo systemctl restart leave_management
```

The axes tables can stay — the old code ignores them. If you want them
gone, run `manage.py migrate axes zero` **before** checking out `main`.

---

## 4. Unlocking a locked account

The account locks for 30 minutes after 5 failed attempts, on the
combination of username **and** IP address. It unlocks by itself; to do
it immediately:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py unlock_account <username>
```

See which accounts are locked:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py unlock_account --list
```

Also unlock an address:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py unlock_account <username> --ip 197.0.0.1
```

`unlock_account` wraps django-axes' own reset and records who unlocked
what in `security.log`. The axes commands still work directly
(`axes_reset_username <username>`, `axes_reset_ip <ip>`, `axes_reset`),
but they write nothing to the security log.

If the lockout ever misbehaves, `AXES_ENABLED=False` in `.env` plus a
restart switches it off. Treat that as a temporary measure.

---

## 5. Creating the administrator and the RH/CEO accounts

`build.sh` no longer creates anyone. On a fresh installation:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py createsuperuser
```

Then sign in as that superuser and create the RH and Directeur Général
accounts under « Gérer les utilisateurs ». Only a superuser is offered
those two roles; an RH or a CEO can only create employees.

**If the old default accounts still exist on the server**, they have
publicly known passwords. Change or remove them:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py changepassword admin
```

---

## 6. Log files

| File | Contents |
|---|---|
| `logs/security.log` | `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `LOCKOUT`, `LOCKOUT_RESET`, `ACCESS_DENIED`, `USER_CREATED`, `USER_UPDATED`, `ROLE_CHANGED`, `USER_DELETED`, `ENTITLEMENT_CHANGED`, `BALANCE_ADJUSTED` |
| `logs/app.log` | application errors: failed e-mails, report generation failures, unhandled request errors |

Both rotate at 5 MB, keeping 5 archives, and are also written to the
console (`journalctl -u leave_management`). Passwords are never logged.
Account changes record the actor, the target and the old → new values.
Add `logs/` to your backup exclusions if you back up the project
directory.
