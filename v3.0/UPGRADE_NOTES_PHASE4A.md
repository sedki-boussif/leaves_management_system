# Phase 4a — UI foundation

Branch: `upgrade/phase-4a-foundation`. Reference:
`docs/design/DESIGN_BRIEF.md` and the mockups beside it.

This phase builds the theme, the app shell and the shared components, and
moves the existing pages onto them. **No page is redesigned** — the
dashboards and the request form show exactly what they showed before.
Their redesign is 4b (employee), 4c (HR) and 4d (DG); each template says
so in a comment.

Every URL path and URL name is unchanged, `leave_management/urls.py`
gains three names and loses none, and the French wording is unchanged
except where this document says otherwise. 569 tests pass with
`DEBUG=True` and with `DEBUG=False`.

Phase 2 was merged into `main` first: it had not been, and `main` was 15
commits behind.

---

## 1. What changed

### Theme and assets — all self-hosted, no CDN, no Node

| File | What |
|---|---|
`static/css/app.css` | the brief's tokens as CSS variables, plus the shell, components and controls, layered on Bootstrap |
`static/js/app.js` | the only hand-written JavaScript: confirm dialog, toasts, phone user menu, HTMX CSRF |
`static/js/htmx.min.js` | **HTMX 2.0.11**, 52 182 bytes, sha256 `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
`static/fonts/inter/Inter-{Regular,Medium,SemiBold,Bold}.woff2` | **Inter 4.1**, the `web/` build from the official rsms/inter release |
`static/fonts/inter/OFL.txt` | its SIL OFL 1.1 licence, kept beside the fonts |

Bootstrap was **not** upgraded: the vendored copy is already 5.3.0, which
is what the brief assumes. Bootstrap Icons 1.10.5 was already there and
every icon the brief names exists in it.

`app.css` also maps the tokens onto Bootstrap's own `--bs-*` variables,
so Bootstrap components inherit the theme instead of being overridden
rule by rule.

### App shell

`base.html` is the layout from the brief's table: at ≥ 768 px a left
sidebar with the ÉF monogram, the role menu with badges, a "Mes congés"
section and the user card; below that a top bar and a fixed bottom bar.
Skip link first, `aria-current="page"` on the active entry, `lang="fr"`,
logout as a POST.

`services/navigation.py` defines every entry **once**. A view never
builds navigation and a template never decides who sees what.

Badge counts cost **three queries for the whole menu**, whatever the role
or the team size: one grouped aggregate for both queues, one count of who
is away today, one for negative balances computed in the database. An
employee's menu shows no badge and issues no query at all. Tested at 3
and at 30 employees.

**Three menu entries from the brief are deliberately absent**, because
their pages are built later and an entry pointing nowhere is worse than
no entry:

| Entry | Arrives in |
|---|---|
Planning d'équipe | 4b |
Journal d'activité | 4c |
Vue d'ensemble | 4d |

Adding each one is a single line in `navigation.py`. A test asserts every
entry that *is* there resolves to a real URL, so this cannot rot.

### Components

`templates/components/` with inclusion tags in
`templatetags/components.py`: status badge, stat card, request card,
status timeline, balance bar, empty state, page header, confirm dialog,
toasts, form field.

`models.STATUS_PRESENTATION` sits next to `LeaveStatus` and is the only
place a status's label, tone and icon are written.

**A gallery of every component in every state** is at
`/etoile-formation-conge/composants/`. It raises 404 unless `DEBUG` is on
**and** the visitor is a superuser, so it cannot be opened on the VPS; a
test asserts that with `DEBUG=False`.

### Formats

`templatetags/formats.py`, all through `timezone.localdate()`:

| Filter | Renders |
|---|---|
`short_date` | `lun. 15 déc.` |
`date_range` | `lun. 14 → sam. 19 déc.`, year only when not the current one |
`waiting_since` | `depuis 5 h` · `depuis 1 jour` · `depuis 3 jours` |
`waiting_is_late` | true from 48 h |
`working_days` | `5 j ouvrables` |
`days` / `full_days` | `13 j` · `18 jours` |
`days_until` | `aujourd'hui` · `demain` · `dans 19 jours` |
`initials` | `ST`, for avatars |

### New pages

| URL | Name | What |
|---|---|---|
`/etoile-formation-conge/profil/` | `profile` | name, e-mail, service, role (read-only), notification preference |
`/etoile-formation-conge/profil/mot-de-passe/` | `password_change` | Django's `PasswordChangeView` with the new design, logged to the security logger |
`/etoile-formation-conge/composants/` | `components_gallery` | the gallery, superuser + DEBUG only |

### New models

**`Department`** (a service: Formation, Administration…) and a nullable
`User.department` FK with `on_delete=SET_NULL` — a service is an
attribute of a person, not their owner, and deleting one must never
delete the people in it. The conflict logic that uses it is 4c.

**`User.notification_preference`**: `EACH` (default) or `DAILY`. The
daily summary itself is 4d; the field is here so the choice can be made
beforehand.

### Pages moved onto the shell

The thirteen existing pages: login, lockout, the three dashboards, the
request form, both review pages, holidays, users list/add/edit, adjust
entitlement, adjust balance, reports — plus branded 403/404/500.

Removed from the templates, per the brief: **emoji** (7 templates used
⏳ ✓ ✗ ⊗ 📊 📄 👤 as status markers), **inline `style=""`** (6
occurrences), **browser `confirm()`** and **`onsubmit=`** (3 templates),
and **Bootstrap colour classes used to mean a status**. A role or a
holiday kind now uses a neutral `.tag`, so colour keeps meaning status.

`tests/test_template_rules.py` scans `templates/` and fails with the file
and line if any of those reappear, plus `<script>` blocks and CDN
references.

---

## 2. Migrations

**One, additive.** `migrate --plan` before applying:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate --plan
```

`0008_department_and_notification_preference`:

```sql
CREATE TABLE "departments" ("id" bigint … , "name" varchar(100) NOT NULL UNIQUE);
ALTER TABLE "users" ADD COLUMN "notification_preference" varchar(10) DEFAULT 'EACH' NOT NULL;
ALTER TABLE "users" ADD COLUMN "department_id" bigint NULL REFERENCES "departments"("id") …;
CREATE INDEX "departments_name_42385b2a_like" ON "departments" ("name" varchar_pattern_ops);
CREATE INDEX "users_department_id_f0b302db" ON "users" ("department_id");
```

One new table and two new columns — one nullable, one with a default. No
column is altered or dropped and no data is rewritten. Reversible with
`migrate leave_management 0007`.

---

## 3. New static files — `collectstatic` is required

This is the step that is easy to miss. The new theme, the fonts and HTMX
are static files, so **the pages will render unstyled until
`collectstatic` has run**.

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

Roughly 142 files are copied and post-processed. The project uses
`CompressedManifestStaticFilesStorage`, so every file is hashed and
`app.css`'s `url(../fonts/inter/…)` references are rewritten to the
hashed names — which is also why a broken reference would fail the
command rather than silently 404 in a browser.

Nothing new is needed in `.env`: **Phase 4a adds no configuration.**

---

## 4. Deploying

The full procedure is `docs/DEPLOY_VPS.md`. The 4a specifics:

### 4.1 Back up

```bash
sudo -u postgres pg_dump leave_management_db > ~/backup_before_phase4a_$(date +%F).sql
```

### 4.2 Pull and install

> **Order matters.** `pip install`, `migrate` and `collectstatic` all
> finish before the restart.

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git fetch origin && sudo -u www-data git checkout upgrade/phase-4a-foundation && sudo -u www-data git pull origin upgrade/phase-4a-foundation
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/pip install -r requirements.txt
```

`requirements.txt` is unchanged this phase — HTMX and Inter are vendored
files, not Python packages — so this is a no-op unless you are also
coming from an older release. `requirements-dev.txt` gained `playwright`,
which is **never installed on the server**.

### 4.3 Migrate, collect, check

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py migrate
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py check --deploy
```

Still exactly two warnings, `security.W005` and `security.W021` — the
deliberate HSTS scope from Phase 1. Anything else is a real problem.

### 4.4 Restart

```bash
sudo systemctl restart leave_management && sudo systemctl status leave_management --no-pager
```

### 4.5 Verify

```bash
curl -sI https://conge.mon-domaine.tn/etoile-formation-conge/login/ | head -1
```

In a browser, confirm the new look loaded rather than unstyled HTML —
the surest sign that `collectstatic` ran. Then:

1. the login page shows the ÉF monogram and the lockout notice;
2. an employee sees the sidebar on a computer and the bottom bar on a
   phone;
3. HR sees a count beside "Accueil" when a request is waiting;
4. « Mon profil » saves a service and a notification preference;
5. « Changer mon mot de passe » works and writes `PASSWORD_CHANGED` to
   `security.log`;
6. deleting a holiday opens the in-page dialog, not the browser's.

```bash
sudo tail -f /var/log/leave_management/security.log
```

### 4.6 Services

The services list starts empty, so every account shows "—" until they are
created. Either add them in the Django admin under « Services », or let
HR set each person's service from « Employés et soldes » → Modifier once
the services exist. Nothing depends on them until 4c.

### 4.7 Rolling back

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git checkout main && sudo -u www-data venv/bin/python manage.py collectstatic --no-input && sudo systemctl restart leave_management
```

`collectstatic` again on the way back, or the old templates will ask for
hashed files that no longer exist. Migration 0008 can stay: the older
code ignores the extra table and the two extra columns.

---

## 5. Looking at the result

```bash
cd v3.0 && make shots
```

53 images into `docs/design/screenshots/4a/`, every page at 375 px and
1280 px for each role, plus an `audit.json` listing horizontal scroll,
elements wider than the viewport, touch targets under 44 px and clipped
text. It drives the system Chromium through `$CHROMIUM`
(default `/bin/chromium`), so there is no browser to download and
`playwright install` is **not** needed.

The audit currently reports **0 findings on all 36 pages**.
