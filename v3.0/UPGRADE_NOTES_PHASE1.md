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
| Failed logins | unlimited | 5 failures → the (username, IP) pair is locked 30 minutes; 20 failures for one username across all addresses → that username is locked everywhere. French explanation either way |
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
| `check --deploy` | 4 warnings (W004 HSTS, W008 SSL redirect, W012 session cookie, W016 CSRF cookie) | 2 expected warnings (W005, W021 — see below) |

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
| CEO comment | no field; `ceo_notes` was always set to `""` | optional field; where it is filled in it is saved, put in the audit log, in the employee's e-mail and on their dashboard |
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
**290 tests**. `test_redirect.py` (a manual script) deleted.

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
SECURE_HSTS_INCLUDE_SUBDOMAINS=False     # shared domain: leave False
SECURE_HSTS_PRELOAD=False                # shared domain: leave False
CSRF_TRUSTED_ORIGINS=https://conge.mon-domaine.tn

# --- Sessions ---
SESSION_COOKIE_AGE=28800                 # 8 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE=True

# --- Brute-force protection ---
AXES_ENABLED=True
AXES_FAILURE_LIMIT=5                     # per (username, IP)
AXES_USERNAME_FAILURE_LIMIT=20           # per username, all addresses; 0 = off
AXES_COOLOFF_MINUTES=30

# --- Logging ---
LOG_DIR=/var/log/leave_management
LOG_LEVEL=INFO
LOG_MAX_BYTES=5242880
LOG_BACKUP_COUNT=5

# --- E-mail ---
EMAIL_TIMEOUT=10

# --- Tests only, never on the server ---
# USE_SQLITE=True
```

### About HSTS, and two expected `check --deploy` warnings

This application is served under a path on a domain **shared with other
sites and subdomains**, so HSTS is deliberately scoped as narrowly as
possible:

```ini
SECURE_HSTS_SECONDS=3600
SECURE_HSTS_INCLUDE_SUBDOMAINS=False
SECURE_HSTS_PRELOAD=False
```

`includeSubDomains` would force HTTPS on every neighbouring subdomain,
and a browser remembers that for the full `max-age` with no way to
retract it. Preloading is worse: it applies to the whole domain and is
effectively permanent.

**`manage.py check --deploy` therefore reports two warnings, and they
are expected:**

```
?: (security.W005) You have not set SECURE_HSTS_INCLUDE_SUBDOMAINS to True...
?: (security.W021) You have not set the SECURE_HSTS_PRELOAD setting to True...
```

Both are Django telling you HSTS is not at its strictest. That is the
intended trade-off here, not an oversight — do not "fix" them by
switching the settings on unless the domain stops being shared. Any
**other** warning is a real problem and must be resolved before
restarting.

`SECURE_HSTS_SECONDS=3600` (one hour) is also deliberate: a wrong value
is remembered by the browser for its whole duration. Once HTTPS is
proven on this host, raise it in steps — `86400` (a day), then
`2592000` (a month), then `31536000` (a year). The host-scoped header is
safe to lengthen; the two flags above are the ones to leave alone.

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

### 3.3 Static files

```bash
cd /var/www/leave_management/v3.0
sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

### 3.4 The log directory

`LOG_DIR` in `.env` decides where the two log files go. The recommended
location is outside the project directory, so a `git checkout` or a
redeploy never touches the logs:

```ini
LOG_DIR=/var/log/leave_management
```

It must be **writable by the user gunicorn runs as**, which is
`www-data` in `/etc/systemd/system/leave_management.service`. Create it
owned by that user:

```bash
sudo install -d -o www-data -g www-data -m 750 /var/log/leave_management
```

`install -d` creates the directory and sets owner, group and mode in one
step. If it already exists with the wrong owner:

```bash
sudo chown -R www-data:www-data /var/log/leave_management && sudo chmod 750 /var/log/leave_management
```

Check it took:

```bash
ls -ld /var/log/leave_management
```

You want `drwxr-x--- ... www-data www-data`. Mode 750 keeps the logs
unreadable by other users on the box — they contain usernames and IP
addresses.

**If the directory is missing or not writable, the application still
boots.** It prints a warning to stderr and logs to the console only:

```
ATTENTION: le dossier de journalisation « /var/log/leave_management » n'est pas
accessible en écriture (...). Les journaux ne seront écrits que sur la console.
```

That line appears in `journalctl -u leave_management`, so check there
after the first restart. Creating the directory is not by itself
enough — the check actually opens a file for writing, because the usual
mistake is a directory created by `root` that `www-data` cannot write
into.

#### If the rotating handler is not enough

Python's `RotatingFileHandler` is configured by `LOG_MAX_BYTES`
(default 5 MB) and `LOG_BACKUP_COUNT` (default 5), so each file is
capped at roughly 30 MB in total. It rotates **by size only**, and
because gunicorn runs several workers that each hold the file open,
size-based rotation across processes can occasionally interleave badly.

If you would rather rotate by date, keep logs longer, or compress them,
turn the built-in rotation off and let logrotate own the files. Set a
very large `LOG_MAX_BYTES` and `LOG_BACKUP_COUNT=0` in `.env`:

```ini
LOG_MAX_BYTES=1073741824
LOG_BACKUP_COUNT=0
```

Then create `/etc/logrotate.d/leave_management`:

```
/var/log/leave_management/*.log {
    daily
    rotate 30
    missingok
    notifempty
    compress
    delaycompress
    copytruncate
    create 640 www-data www-data
    su www-data www-data
}
```

`copytruncate` matters: it copies the file aside and truncates the
original in place, so the gunicorn workers keep writing to the same open
file descriptor and need no restart. Without it you would have to
restart the service on every rotation.

Test the configuration without waiting a day:

```bash
sudo logrotate -d /etc/logrotate.d/leave_management
```

`-d` is a dry run and prints what it would do. Replace it with
`-f` to force a real rotation once you are satisfied.

### 3.5 Check the configuration before restarting

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py check --deploy
```

This must print `System check identified no issues`. If it lists
warnings, fix `.env` before restarting — do not restart into a
configuration you have not checked.

### 3.6 nginx — and why the headers matter

Two of the new behaviours depend on headers nginx sets. Add any that are
missing **inside the `location /` block** that proxies to gunicorn:

```nginx
location / {
    proxy_set_header Host              $http_host;
    proxy_set_header X-Real-IP         $remote_addr;
    proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
}
```

Check what your live file actually has:

```bash
sudo grep -n "proxy_set_header" /etc/nginx/sites-available/leave_management
```

Then:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

**`X-Forwarded-Proto $scheme`** — this is how Django learns the original
request was HTTPS. Without it, `SECURE_SSL_REDIRECT=True` sees a plain
HTTP request from nginx and redirects for ever: the browser shows
"too many redirects" and the site is unusable.

**`X-Real-IP $remote_addr`** — this is the address the lockout counts
against, and the one written to `security.log`. Without it the client
address falls back to `REMOTE_ADDR`, which is empty over a unix socket,
so **every** visitor shares one lockout key and five failures anywhere
would lock everybody out.

#### Why X-Real-IP and not X-Forwarded-For

`X-Forwarded-For` is **not** consulted, on purpose. It is a list the
client contributes to: `$proxy_add_x_forwarded_for` appends the real
peer to whatever the client sent, so the header always contains
attacker-controlled entries, and reading it safely means counting
proxies exactly right. Get that off by one and an attacker varies the
header on each request, lands on a different lockout key every time, and
never trips the limit.

`X-Real-IP` has no such ambiguity. `proxy_set_header` **overwrites** it,
so whatever the client sent is discarded and the value is always the
single address nginx is talking to. A test in
`tests/test_lockout_ip.py` makes five attempts with a different forged
`X-Forwarded-For` each time and asserts the account is still locked.

This holds only while **gunicorn is reachable solely through nginx**. It
listens on a unix socket, so that is the case today. Never bind it to a
public TCP port: a client reaching gunicorn directly could set
`X-Real-IP` itself and sidestep the lockout entirely.

```bash
sudo ss -lntp | grep gunicorn
```

That should print nothing — a unix socket is not a TCP listener.

#### The two lockout tiers

| Tier | Threshold | Cool-off |
|---|---|---|
| `(username, IP address)` | `AXES_FAILURE_LIMIT` = 5 | 30 min |
| `username`, all addresses | `AXES_USERNAME_FAILURE_LIMIT` = 20 | 30 min |

The pair is the everyday rule: five wrong passwords from one machine
locks that person there, while a colleague on the same office address
and the same person on another machine are untouched.

The second tier catches what the pair cannot see — an attacker spreading
guesses over many addresses, who otherwise gets five free guesses per
address for ever.

**The trade-off, stated plainly:** anyone who knows a username can lock
that account for 30 minutes by failing 20 times, from anywhere. The
victim cannot clear it by entering the right password (a locked account
is refused even with correct credentials) and must wait, or ask for an
unlock (section 4). At 20 attempts this is a deliberate nuisance rather
than an accident, and the protection against distributed password
guessing is worth it — but if it ever becomes a problem in practice,
`AXES_USERNAME_FAILURE_LIMIT=0` switches that tier off and leaves the
pair rule intact.

Both tiers share one implementation detail worth knowing: axes applies a
single `AXES_FAILURE_LIMIT` to every lockout parameter group, so the two
thresholds come from a callable in `leave_management/lockout.py` that
adds the username group only once the wider threshold is reached. If
that function ever raises, it falls back to the pair rule and logs the
error — it can weaken the second net, never stop people logging in.

### 3.7 Restart

```bash
sudo systemctl restart leave_management && sudo systemctl status leave_management --no-pager
```

### 3.8 Verify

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
4b. confirm the logged address is the real one, not `-` or empty:
   `sudo grep LOGIN_FAILED /var/log/leave_management/security.log | tail -3`
   — if the address is missing, nginx is not sending `X-Real-IP`;
5. open a report with a bad year:
   `/etoile-formation-conge/reports/annual/?year=abc` — a French message,
   not a 500.

```bash
sudo tail -f /var/www/leave_management/v3.0/logs/security.log
```

### 3.9 Rolling back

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

An account locks for 30 minutes after 5 failed attempts from one address,
or 20 failed attempts for that username from any addresses (see the two
tiers in 3.6). Either way it unlocks by itself after the cool-off; to do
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

Clearing by username removes the recorded failures for that name from
every address, so it lifts both tiers at once — which is what you want
when an employee rings up locked out.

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

Both live in `LOG_DIR` (recommended: `/var/log/leave_management`, mode
750, owned by `www-data` — see 3.4), rotate at 5 MB keeping 5 archives,
and are also written to the console (`journalctl -u leave_management`).

Passwords are never logged. Account changes record the actor, the target
and the old → new values. The recorded IP address is the one nginx
vouches for, never a client-supplied `X-Forwarded-For`.

The files contain usernames and IP addresses, so keep them unreadable to
other users on the box and apply whatever retention your policy
requires — `logrotate` with `rotate 30` in 3.4 gives 30 days. If
`LOG_DIR` is left inside the project directory, exclude it from backups
of that directory.
