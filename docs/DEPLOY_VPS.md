# Deploying Gestion des Congés on the VPS

Ubuntu, nginx → gunicorn over a unix socket, PostgreSQL, certbot for
TLS. This replaces `README_VPS.md`, `DEPLOYMENT_GUIDE.md`,
`README_POSTGRESQL.md` and `README_RENDER.md`, which had drifted apart
and contradicted each other — the old VPS guide contained two
near-identical copies of the whole procedure with different database
user names.

Everything here uses the paths production actually uses:

| | |
|---|---|
Application | `/var/www/leave_management/v3.0/` |
Virtualenv | `/var/www/leave_management/v3.0/venv/` |
Runs as | `www-data:www-data` |
systemd unit | `/etc/systemd/system/leave_management.service` |
E-mail timer | `/etc/systemd/system/leave_management-emails.{service,timer}` |
Gunicorn socket | `/var/www/leave_management/v3.0/gunicorn.sock` |
nginx site | `/etc/nginx/sites-available/leave_management` |
Database | `leave_management_db`, user `leave_management_user` |
Logs | `/var/log/leave_management/{app,security}.log` |
URLs | everything under `/etoile-formation-conge/` |

**The `v3.0` directory name is load-bearing.** The systemd unit and the
nginx site both reference it. Do not rename it.

---

# Part A — Updating an existing installation

This is the common case. Read Part B only for a fresh server.

## A.1 Back up the database

```bash
sudo -u postgres pg_dump leave_management_db > ~/backup_$(date +%F_%H%M).sql
```

## A.2 Pull the code

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git fetch origin && sudo -u www-data git checkout main && sudo -u www-data git pull origin main
```

## A.3 Install dependencies and migrate — before restarting

> **The order matters.** Nothing is restarted until `pip install` and
> `migrate` have both finished. Between deploying code and creating the
> tables it needs, the site answers HTTP 500 on every request that
> touches a missing table — in Phase 1 that meant every single login.
> Keep the old process serving until both steps are done.

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/pip install -r requirements.txt
```

Add any new variables to `/var/www/leave_management/v3.0/.env` — the
upgrade notes for the release list them, and `.env.example` documents
every one.

Look at what will run before it runs:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate --plan
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate
```

## A.4 Static files

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

`build.sh` does A.3 and A.4 plus the holidays command in one go, if you
prefer:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data ./build.sh
```

## A.5 Check the configuration

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py check --deploy
```

**Expected output: exactly two warnings, `security.W005` and
`security.W021`.** Both are Django saying HSTS is not at its strictest.
That is deliberate — this application shares its domain with other
sites and subdomains, so HSTS is kept host-scoped. See
`UPGRADE_NOTES_PHASE1.md`. Any *other* warning is a real problem: fix
`.env` before restarting.

## A.6 Restart

```bash
sudo systemctl restart leave_management && sudo systemctl status leave_management --no-pager
```

## A.7 Verify

```bash
curl -sI https://conge.mon-domaine.tn/etoile-formation-conge/login/ | head -1
```

Then in a browser: the login page loads, HR reaches its dashboard, and
the superuser reaches the HR dashboard rather than bouncing. Watch the
logs while you do it:

```bash
sudo tail -f /var/log/leave_management/security.log
```

## A.8 Rolling back

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git checkout <previous-commit> && sudo -u www-data venv/bin/python manage.py collectstatic --no-input && sudo systemctl restart leave_management
```

Additive migrations (new tables, new indexes) are safe to leave in
place: older code ignores them. Restore the dump from A.1 only if a
migration actually changed existing data.

---

# Part B — First installation

## B.1 System packages

```bash
sudo apt update && sudo apt upgrade -y
```

```bash
sudo apt install -y python3 python3-venv python3-dev build-essential libpq-dev postgresql postgresql-contrib nginx git ufw
```

## B.2 Firewall

SSH first, or you will lock yourself out.

```bash
sudo ufw allow OpenSSH && sudo ufw allow 'Nginx Full' && sudo ufw enable && sudo ufw status
```

## B.3 PostgreSQL

```bash
sudo -u postgres psql
```

```sql
CREATE DATABASE leave_management_db;
CREATE USER leave_management_user WITH PASSWORD 'choisissez-un-mot-de-passe-solide';
ALTER ROLE leave_management_user SET client_encoding TO 'utf8';
ALTER ROLE leave_management_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE leave_management_user SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE leave_management_db TO leave_management_user;
\c leave_management_db
GRANT ALL ON SCHEMA public TO leave_management_user;
\q
```

`timezone TO 'UTC'` is correct even though the application displays
Africa/Tunis: Django stores aware datetimes in UTC and converts for
display.

The `GRANT ALL ON SCHEMA public` line is needed on PostgreSQL 15 and
later, where new users no longer get it implicitly.

This role deliberately has **no** `CREATEDB` privilege, so
`manage.py test` cannot create a test database on the server. Run the
suite locally with `USE_SQLITE=True` instead.

## B.4 Code and virtualenv

```bash
sudo mkdir -p /var/www/leave_management && sudo chown -R $USER:$USER /var/www/leave_management
```

```bash
git clone <repository-url> /var/www/leave_management && cd /var/www/leave_management/v3.0
```

```bash
python3 -m venv venv && venv/bin/pip install --upgrade pip && venv/bin/pip install -r requirements.txt
```

## B.5 Configuration

```bash
cp /var/www/leave_management/.env.example /var/www/leave_management/v3.0/.env && chmod 600 /var/www/leave_management/v3.0/.env && sudo nano /var/www/leave_management/v3.0/.env
```

The file lives in `v3.0/` because the systemd unit reads it with
`EnvironmentFile=`. At minimum set `SECRET_KEY`, `DEBUG=False`,
`ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, the `DB_*` values and
`LOG_DIR`. Every variable is documented in `.env.example`.

Generate the secret key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

## B.6 Log directory

```bash
sudo install -d -o www-data -g www-data -m 750 /var/log/leave_management
```

```bash
ls -ld /var/log/leave_management
```

You want `drwxr-x--- ... www-data www-data`. Mode 750 keeps usernames
and IP addresses out of other users' reach.

If the directory is missing or unwritable the application still boots:
it prints a warning to stderr and logs to the console only. Check for
that warning after the first start with
`journalctl -u leave_management | grep ATTENTION`. Creating the
directory is not enough on its own — it must be writable by `www-data`,
which is the mistake `install -d -o www-data` above avoids.

### Rotation

The Python handler rotates at `LOG_MAX_BYTES` (5 MB) keeping
`LOG_BACKUP_COUNT` (5) archives. To rotate by date, keep logs longer or
compress them, hand the files to logrotate instead: set
`LOG_MAX_BYTES=1073741824` and `LOG_BACKUP_COUNT=0` in `.env`, then
create `/etc/logrotate.d/leave_management`:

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

`copytruncate` matters: gunicorn workers hold the file open, so the file
must be truncated in place rather than renamed, or nothing would be
written until the next restart.

```bash
sudo logrotate -d /etc/logrotate.d/leave_management
```

## B.7 Database schema and the first account

```bash
cd /var/www/leave_management/v3.0 && venv/bin/python manage.py migrate && venv/bin/python manage.py collectstatic --no-input && venv/bin/python manage.py populate_tunisia_holidays
```

```bash
cd /var/www/leave_management/v3.0 && venv/bin/python manage.py createsuperuser
```

No account is created automatically. Sign in as this superuser and
create the RH and Directeur Général accounts from « Gérer les
utilisateurs »; only a superuser may grant those roles.

## B.8 Ownership

```bash
sudo chown -R www-data:www-data /var/www/leave_management && sudo chmod -R 750 /var/www/leave_management
```

## B.9 gunicorn under systemd

```bash
sudo nano /etc/systemd/system/leave_management.service
```

```ini
[Unit]
Description=Gestion des Congés — Gunicorn daemon
After=network.target postgresql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/leave_management/v3.0
Environment="PATH=/var/www/leave_management/v3.0/venv/bin"
EnvironmentFile=/var/www/leave_management/v3.0/.env
ExecStart=/var/www/leave_management/v3.0/venv/bin/gunicorn \
    --workers 3 \
    --bind unix:/var/www/leave_management/v3.0/gunicorn.sock \
    leave_management_project.wsgi:application
ExecReload=/bin/kill -s HUP $MAINPID
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now leave_management && sudo systemctl status leave_management --no-pager
```

Keep gunicorn on the **unix socket**. If it ever listens on a public TCP
port, a client could reach it directly and set its own `X-Real-IP`,
which would defeat the brute-force lockout entirely. This prints
nothing on a correct installation:

```bash
sudo ss -lntp | grep gunicorn
```

## B.10 nginx

```bash
sudo nano /etc/nginx/sites-available/leave_management
```

```nginx
server {
    listen 80;
    server_name conge.mon-domaine.tn;

    client_max_body_size 10M;

    location /static/ {
        alias /var/www/leave_management/v3.0/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias /var/www/leave_management/v3.0/media/;
        expires 30d;
    }

    location / {
        proxy_set_header Host              $http_host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 60s;
        proxy_send_timeout    60s;
        proxy_read_timeout    60s;
        proxy_pass http://unix:/var/www/leave_management/v3.0/gunicorn.sock;
    }
}
```

```bash
sudo ln -sf /etc/nginx/sites-available/leave_management /etc/nginx/sites-enabled/ && sudo rm -f /etc/nginx/sites-enabled/default && sudo nginx -t && sudo systemctl reload nginx
```

### Why those two proxy headers are not optional

**`X-Forwarded-Proto $scheme`** is how Django learns the request arrived
over HTTPS. Without it, `SECURE_SSL_REDIRECT=True` sees plain HTTP from
nginx and redirects for ever — the browser reports a redirect loop and
the site is unusable.

**`X-Real-IP $remote_addr`** is the address the lockout counts against
and the one written to `security.log`. Without it the address falls back
to `REMOTE_ADDR`, which is *empty over a unix socket*, so every visitor
shares one lockout key and five failures from anyone would lock out
everyone.

`X-Forwarded-For` is forwarded for completeness but the application
deliberately ignores it: the client contributes to that header, so its
contents cannot be trusted. Only `X-Real-IP`, which nginx overwrites, is
believed.

Check what the live file has whenever logins or lockouts misbehave:

```bash
sudo grep -n "proxy_set_header" /etc/nginx/sites-available/leave_management
```

## B.11 HTTPS

```bash
sudo apt install -y certbot python3-certbot-nginx
```

```bash
sudo certbot --nginx -d conge.mon-domaine.tn
```

certbot edits the nginx site to add the TLS listener and the redirect.
Renewal is installed as a systemd timer; confirm it:

```bash
sudo certbot renew --dry-run
```

---

# Part C — The e-mail queue

Notifications are not sent during the web request. They are written to
an `EmailOutbox` row inside the same transaction as the decision that
caused them, so an approval is never delayed or lost because an SMTP
server is slow, and a rolled-back decision sends nothing. A systemd
timer drains the queue once a minute.

## C.1 The service and timer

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

## C.2 Checking it

```bash
systemctl list-timers leave_management-emails.timer --no-pager
```

```bash
sudo systemctl start leave_management-emails.service && journalctl -u leave_management-emails.service -n 20 --no-pager
```

The command is safe to run by hand at any time, and safe to run
concurrently with the timer: it claims each row before sending, so two
runs never send the same message twice.

## C.3 When e-mails are not arriving

Queued messages and their last error are visible in the Django admin
under « Emails en attente » (read-only). From the shell:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py send_queued_emails --verbosity 2
```

A message is retried up to 5 times with growing delays, then marked
`FAILED` with the error kept in `last_error`. Failures are also logged
to `/var/log/leave_management/app.log`.

---

# Part D — Operations

## D.1 Unlocking an account

Five failed logins from one address, or twenty for one username across
all addresses, lock the account for 30 minutes. It clears by itself; to
clear it now:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py unlock_account <username>
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py unlock_account --list
```

Clearing by username lifts both tiers at once.

## D.2 Backups

```bash
sudo -u postgres pg_dump leave_management_db | gzip > /var/backups/conges_$(date +%F).sql.gz
```

A nightly cron entry for the `postgres` user:

```
15 2 * * * pg_dump leave_management_db | gzip > /var/backups/conges_$(date +\%F).sql.gz
```

Keep the backups off the VPS as well — a snapshot that only exists on
the machine it protects is not a backup.

## D.3 Yearly reset

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py populate_tunisia_holidays
```

Moveable feasts (Aïd, Mouled) are not fixed-date and must be added by
hand under « Gérer les jours fériés ».

## D.4 Logs

| File | Contents |
|---|---|
`/var/log/leave_management/security.log` | logins, failures, lockouts, account/role/balance changes, refused access |
`/var/log/leave_management/app.log` | application errors: e-mail failures, report failures, unhandled errors |
`journalctl -u leave_management` | gunicorn stdout/stderr, startup warnings |
`journalctl -u leave_management-emails` | each queue drain |
`/var/log/nginx/error.log` | TLS and proxy problems |

## D.5 Common failures

| Symptom | Cause |
|---|---|
Redirect loop in the browser | nginx is not sending `X-Forwarded-Proto` |
Every login returns 500 | `migrate` has not run for a new dependency's tables |
One failed login locks everybody | nginx is not sending `X-Real-IP` |
`502 Bad Gateway` | gunicorn is down — `systemctl status leave_management` |
Logs only in journalctl | `LOG_DIR` is not writable by `www-data` |
No e-mails at all | the timer is not enabled, or the outbox shows the SMTP error |
`DisallowedHost` | the hostname is missing from `ALLOWED_HOSTS` |
