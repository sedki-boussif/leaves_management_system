# Phase 4b — the employee screens

Branch: `upgrade/phase-4b-employee`, from `main` once 4a was on it.
Reference: `docs/design/DESIGN_BRIEF.md` and the mockups beside it —
`Employee_Home_Phone.html`, `Employee_Request_Phone.html`,
`Employee_Request.html`, and the planning grid of `HR_Dashboard.html`.

Four screens, designed for the phone first and widened for a computer:
**Accueil**, **Mes demandes**, **Nouvelle demande** and **Planning
d'équipe**. HR and the Directeur Général use the same four for their own
leave.

**789 tests pass with `DEBUG=True` and with `DEBUG=False`** (569 at the
end of 4a). **No migration.** `collectstatic` is required, because
`app.css` changed.

`main` was 9 commits behind at the start of this phase: 4a had not been
merged. It was fast-forwarded before branching.

---

## 1. What changed

### The two decisions from the 4a review

**A superuser is never an employee.** `createsuperuser` leaves the
account with the default role EMPLOYEE, so every
`filter(role=Role.EMPLOYEE)` quietly included the administrator — in the
RH team list, in "Nombre d'employés", in the badge counting negative
balances, in the annual report, and in the planning this phase adds,
always with a 30-day entitlement nobody had granted them.
`services/people.py` now answers that question once, and the figures
that are about the staff leave the administrator's own leave out as
well. **A query filter only: no account and no row is changed.**

**E-mails use the short status labels.** An employee read "Approuvé RH -
En attente CEO" in their inbox and "Chez le DG" on the page, for the
same request. `emails/employee_update.txt` now renders
`STATUS_PRESENTATION`'s label through a `status_label` filter, as does
the one refusal message that quoted a clashing request's status. **The
DB enum labels are unchanged** — they are the stored field's choices and
the Django admin's wording — so there is no migration.

### One working-day rule, one submission check

The calendar, the live summary and the server have to agree exactly,
which they cannot do while each writes its own rule.

| Where | What |
|---|---|
`balance.is_working_day` / `non_working_reason` | whether a day counts, and why it does not. `calculate_leave_days` is written in terms of them, so a template can ask instead of testing `weekday == 6` |
`balance.excluded_days` | "Non comptés : jeu. 17 déc. (Fête de la Révolution), dim. 20 déc." |
`balance.working_days_by_year` | the days a *prospective* range places in each year |
`balance.balances_by_year` | one employee's figures for several years, in two queries |
`workflow.submission_problems` | every reason a request cannot be submitted, worst first, each with a code and the French message |

`submission_problems` has three callers and no fourth: the form raises
the first as a `ValidationError`, the request screen lists them all as
warnings, and `workflow.submit` checks again under the row lock. The
messages and their order are what they were — the rules simply exist in
one place now.

### New pages

| URL | Name | What |
|---|---|---|
`/etoile-formation-conge/mes-demandes/` | `my_requests` | every request as a card, filters, pagination |
`/etoile-formation-conge/mes-demandes/liste/` | `my_requests_list` | the list alone, for HTMX |
`/etoile-formation-conge/submit-request/calendrier/` | `request_picker` | the calendar and the summary, for HTMX |
`/etoile-formation-conge/demande/<id>/envoyee/` | `request_submitted` | « Demande envoyée » |
`/etoile-formation-conge/planning/` | `team_planning` | the team planning, for every role |

**Every existing URL path and name is unchanged.** `employee_dashboard`
and `submit_leave_request` keep their addresses and are redesigned in
place.

### Accueil

The blue balance card, one big "Nouvelle demande", "Prochain congé :
lun. 28 déc. · dans 18 jours", the last three requests with their
timeline and the RH/DG comment, and a link to the whole list. Two
columns from 768 px.

The headline figure is the **available** balance — adjustments included,
days awaiting a decision deducted — so the number on the home page is
the number the submission check enforces. A balance already overspent
reads "2 jours de dépassement" rather than "-2 jours disponibles". A
leave in progress counts as the next one: somebody on leave today was
being told their next was in three months.

### Mes demandes

Every request newest first, twenty per page, with the status badge, the
timeline, the working days and the comments. Year and status filters.
"Annuler" through the shared confirm dialog, which now returns to the
page it was asked from.

The filters and the pagination are HTMX; without JavaScript the same
parameters go to the page itself and the "Filtrer" button applies them.
The page and the fragment are built by one context function, so the swap
and a plain reload cannot show different things. An unknown year or
status is ignored rather than raising.

### Nouvelle demande

A server-rendered month: every day is a real `<button>` with
`aria-pressed` and a full `aria-label` ("jeudi 17 décembre 2026, jour
férié : Fête de la Révolution"), Sundays and holidays shaded, past days
not buttons at all, the employee's own approved and pending leave marked
with a dot and a legend.

**Which day a tap means is decided by the server**: first tap picks the
day, second closes the range, a tap before the start begins again there.
So there is no second implementation in JavaScript to keep in step, and
the page behaves identically without it.

The summary — fixed at the bottom of the screen on a phone, a column on
a computer — gives the range, the working days, the days not counted and
why, the balance before and after, and, when the leave crosses 31
December, the days and the balance of **each year separately**. Its
warnings are `submission_problems`, so "Envoyer" is disabled for exactly
what the server would refuse; the server refuses anyway.

Submitting redirects to the confirmation screen (POST/redirect/GET), so
a reload cannot resubmit.

> **Nothing on this screen travels in a URL — not even the month.**
> The form carries the motif, a motif can be private, and a query string
> is written to the browser's history and to the web server's access
> log. So the calendar posts instead of navigating, and `pick`, `month`
> and `apercu` mark a POST that only re-renders. A `reason` arriving by
> GET is not echoed back into the field either.
> `test_the_motif_never_reaches_a_url` pins all of it.

### Planning d'équipe

A fortnight at a time. On a computer the grid from the RH mockup, one
row per person; on a phone the same fortnight as a list grouped by day,
because fourteen columns do not fit at 375 px. Both are rendered from
the same rows and one is shown by CSS.

**Who may see what is decided in `services/planning.py`, not in the
template.** An employee is handed their colleagues' *approved* leave and
nothing else — no reason, and no request still waiting for a decision.
Their own pending requests appear, striped. The RH and the DG see
approved and pending for everyone. The query returns user ids, statuses
and dates, never a `LeaveRequest`, so a template cannot print what it
was never given; the tests assert on the response content rather than on
a context flag.

Filter by service, defaulting to the viewer's own. Three queries
whatever the size of the team.

**The RH and DG menus do not link to it yet.** The page and its role
check exist; their menu entries arrive with their own redesign in 4c and
4d, which is where the rest of their navigation changes.

### The menus

The employee menu now has the brief's four entries — Accueil · Nouvelle
demande · Mes demandes · Planning d'équipe — and the phone bottom bar
the brief's four: Accueil · Demander · Mes demandes · Planning. The "Mes
congés" section of the RH and DG menus points "Mes demandes" at the new
screen.

### Wording that changed

French wording is unchanged except for these, all deliberate:

| Where | Was | Is |
|---|---|---|
Employee's own request list | "RH :" and "Directeur Général :" above a comment | "Avis RH" and "Décision DG" — the shared card's labels, now used on every screen |
Notification e-mail, "Statut actuel" | `get_status_display()`, e.g. "Approuvé RH - En attente CEO" | the interface's label, "Chez le DG" |
Overlap refusal | the same long label in brackets | the same short one |
« Nouvelle demande » subtitle | "Touchez le premier puis le dernier jour. Les dimanches et les jours fériés ne sont jamais décomptés." | "Touchez le premier puis le dernier jour de votre congé." — at 375 px the header was competing with the calendar, and the legend under it says which days are not counted |

Phase 1's pinned sentence, "Solde disponible : X jours (dont Y en
attente de validation)", is still on the request screen, word for word.

### Behaviour that changed

* Submitting a request redirects to « Demande envoyée » instead of the
  dashboard. Three assertions followed it.
* `cancel_leave_request` accepts an optional `next` in the POST body and
  returns there. Only a path on this site is accepted — an attacker-set
  `next` is an open redirect. With no `next` the redirect is still the
  dashboard, which the rest of the application relies on.

### Two defects the tests found

* `django.utils.dateparse.parse_date` **raises** `ValueError` on a
  well-formed impossible date like `2026-13-45`, which a hand-edited
  form or a confused browser can certainly send. It was a 500; it is now
  "no date".
* Bootstrap gave a disabled `.btn-primary` its own blue rather than the
  brand's — on screen every time the request form was opened, since
  "Envoyer" starts disabled.

---

## 2. Migrations

**None.** `makemigrations --check` reports no model change:

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py makemigrations --check --dry-run
```

The superuser exclusion is a query filter, and the e-mail labels come
from `STATUS_PRESENTATION`, which is Python. Nothing in the database
changes, and 4b can be rolled back by checking out the previous commit.

---

## 3. New static files — `collectstatic` is required

`static/css/app.css` grew the employee screens' styles. The project uses
`CompressedManifestStaticFilesStorage`, so the file is served under a
hash of its contents and **the pages will keep loading the old
stylesheet until `collectstatic` has run**.

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data venv/bin/python manage.py collectstatic --no-input
```

No new fonts, no new scripts: **4b adds no JavaScript at all.** The
calendar, the live summary and the filters are HTMX attributes on
server-rendered markup; `static/js/app.js` is untouched.

Nothing new is needed in `.env`: **Phase 4b adds no configuration.**

---

## 4. Deploying

The full procedure is `docs/DEPLOY_VPS.md`. The 4b specifics:

### 4.1 Back up

```bash
sudo -u postgres pg_dump leave_management_db > ~/backup_before_phase4b_$(date +%F).sql
```

### 4.2 Pull

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git fetch origin && sudo -u www-data git checkout upgrade/phase-4b-employee && sudo -u www-data git pull origin upgrade/phase-4b-employee
```

`requirements.txt` is unchanged, so `pip install` is a no-op unless you
are also coming from an older release.

### 4.3 Collect and check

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

As an employee, on a phone if you can:

1. **Accueil** shows the blue card with the available balance, the big
   "Nouvelle demande", the next leave and the last three requests;
2. **Nouvelle demande**: tapping two days fills the summary, and the
   day count excludes Sundays and any public holiday in the range;
3. ask for dates that overlap an existing request — the warning appears
   and "Envoyer" is disabled;
4. send a valid request: the confirmation screen appears, and reloading
   it does not create a second request;
5. **Mes demandes**: filter by year and by status, cancel a pending
   request and check the toast;
6. **Planning**: your own service is selected, colleagues' approved
   leave is listed, and no reason is anywhere on the page.

Then, signed in as **the RH**, open `/etoile-formation-conge/planning/`
and confirm that requests still awaiting a decision appear striped —
they must not for an employee.

```bash
sudo tail -f /var/log/leave_management/app.log
```

### 4.6 Rolling back

```bash
cd /var/www/leave_management/v3.0 && sudo -u www-data git checkout main && sudo -u www-data venv/bin/python manage.py collectstatic --no-input && sudo systemctl restart leave_management
```

`collectstatic` again on the way back, or the old templates will ask for
hashed files that no longer exist. There is no migration to reverse.

---

## 5. Looking at the result

```bash
cd v3.0 && make shots
```

62 images into `docs/design/screenshots/4b/`, every page at 375 px and
1280 px for each role — including the request form **after two days have
been tapped**, because a picture of it untouched shows none of what this
phase built. The audit reports **0 findings on all 62**: no page scrolls
sideways, nothing is wider than its viewport, no touch target is under
44 px, no text is clipped.

Four defects were found by looking at them and fixed in `1d235ac`: the
timeline's bars stretching the width of a wide card, the current step
being coloured text instead of the badge the brief asks for, a single
filter taking the whole width of a screen, and the home page's empty
state repeating the button above it.

---

## 6. To do in 4c

Three things about public holidays, found while building the calendar.
None is a 4b regression — the calendar shows exactly the days the leave
calculation uses, which is the point — but all three mean the data is
wrong, and the calendar now puts that in front of every employee.

**1. A recurring holiday only recurs where a row exists.** `Holiday` has
`is_recurring`, `month` and `day`, and nothing ever expands them:
`balance.holidays_in_range` filters on `date`, so a holiday marked
recurring is a single dated row like any other.
`populate_tunisia_holidays` papers over it by writing three years of
rows at once, which means the fourth year silently has no holidays at
all. Either expand recurrence when reading, or have the command (and a
reminder) keep the rows topped up — and say which in one place, because
today the field suggests something the code does not do.

**2. "Jour de la Révolution" is on the wrong date.**
`populate_tunisia_holidays` has it at **14 January**; since 2021 Tunisia
observes the Revolution and Youth day on **17 December**. Check what is
actually in `holidays` in production and correct it — the rows already
created are what the day counts use, so fixing the command alone changes
nothing for the years already populated.

**3. The Islamic holidays are not there at all.** Aïd el-Fitr, Aïd
el-Idha, Ras el Am el Hejri and the Mouled move every year against the
Gregorian calendar, so they cannot be a fixed list and are absent from
the command. Today the RH must remember to add four holidays by hand
each year, with nothing to remind them — and an employee whose leave
covers one of those days is charged for it. 4c should make adding a
year's Islamic holidays quick (a dated list to confirm, rather than four
separate forms) and should warn the RH when the coming year has none on
file.

---

## 7. For the brief, before 4c

* **"Mes demandes" is a sidebar entry twice over** for the RH and the
  DG: once in their own menu and once under "Mes congés". The brief's
  layout table has both. It is harmless but reads oddly on a computer;
  worth deciding when 4c builds their menu.
* **The brief does not say who appears in the planning.** It says
  employees see the team planning; this phase lists everyone who takes
  leave — the employees, the RH and the DG — and excludes superusers. An
  employee can therefore see which days the Directeur Général is away,
  which seems right (dates only, like anyone else) but was a decision,
  not something the brief settled.
* **The phone summary had to lose two lines.** With the balance sentence
  and the "part aux RH, puis au DG" note inside it, the fixed sheet was
  374 px tall on an 812 px screen and covered half the calendar. Both
  now sit in the scrolling card. If 4d adds anything to that sheet, it
  needs the same arithmetic done first.
