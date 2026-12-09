# Gestion des Congés — Design brief (phase 4)

This is the reference for every phase 4 session (4a → 4e). It summarises the approved
redesign plan and the mockups in `docs/design/mockups/`.

The mockups are **visual references only**. They were made in a design tool, use sample data,
and reference a `support.js` that doesn't exist here, so they won't run. Read their inline
styles for exact colors, sizes and spacing, and their `renderVals()` scripts for the
intended behaviour (live day count, refuse requires a reason, etc.).

| Mockup file | Screen | Device |
|---|---|---|
| `HR_Dashboard.html` | HR home: stat cards, "Demandes à traiter" queue, "Chez le DG", alerts, 14-day planning | Computer |
| `CEO_Decisions.html` | CEO home: one card per request, Approuver / Refuser, refuse bottom sheet, "Vue d'ensemble" tab | Phone |
| `Employee_Home_Phone.html` | Employee home: balance card, "Nouvelle demande", next leave, my requests | Phone |
| `Employee_Request_Phone.html` | New request: tap-to-pick calendar, fixed summary + Envoyer, confirmation screen | Phone |
| `Employee_Request.html` | Same form, computer layout | Computer |

## Who uses what

- **Employees** use their **phone** most of the time → their screens are designed phone-first.
- **The CEO** decides from his **phone** → card layout, big buttons, everything needed on the card.
- **HR** works mostly on a **computer** → dense queue + planning, but every page must still work at 375 px.

## Decisions (settled)

| Question | Decision |
|---|---|
| Brand | Deep blue `#1F3A8A` until a logo/colour is provided. Logo placeholder = "ÉF" monogram in a rounded square |
| Employees see the team planning | Yes: names and dates only, never the reason |
| Department field | Yes: `Service` on each user; conflicts count only colleagues of the same service |
| Leave for HR staff / the CEO | HR staff: normal flow (HR → CEO). CEO: recorded by HR, no approval step |
| Bulk approve | No, one by one |
| CEO notifications | Each person chooses in their profile: per request (default) or daily summary at 08:00 |
| Reminder delay | 48 hours |
| Dark mode | Not in phase 4 |
| Charts | Server-drawn SVG, no chart library |

## Technology rules

- Django templates, server-rendered. **No Node build step, no CDN.** Everything self-hosted in `static/`.
- Keep Bootstrap 5 (already vendored) + Bootstrap Icons. Add one theme file `static/css/app.css` with the tokens below as CSS variables.
- HTMX (self-hosted, pinned 2.x) for actions without reload: approve/refuse from a list, live day count, filters, search.
- No inline `style=""` in templates, no `onclick`/`onsubmit` attributes, no emoji anywhere. Icons = Bootstrap Icons.
- The server keeps validating every rule even when the UI already prevents the mistake.
- French wording stays. URL paths and URL names stay.

## Design tokens

```css
:root {
  /* brand */
  --brand: #1F3A8A;  --brand-hover: #172C69;  --brand-soft: #EEF2FF;  --brand-soft-2: #E0E7FF;
  /* surfaces */
  --bg: #F4F6FA;  --surface: #FFFFFF;  --surface-2: #F8FAFC;
  --border: #E5E9F0;  --border-strong: #D8DEE8;  --row-line: #EEF1F5;
  /* text */
  --text: #111827;  --text-2: #374151;  --muted: #5B6478;  --disabled: #B6BDCA;
  /* status (text / background) */
  --pending-fg: #92400E;   --pending-bg: #FEF3C7;   --pending-solid: #B45309;
  --hr-ok-fg: #1D4ED8;     --hr-ok-bg: #DBEAFE;
  --approved-fg: #15803D;  --approved-bg: #DCFCE7;  --approved-solid: #22A05A;
  --rejected-fg: #B91C1C;  --rejected-bg: #FEE2E2;  --rejected-border: #F1B5B5;
  --cancelled-fg: #475569; --cancelled-bg: #F1F5F9;
  --off-day: #E5E9F0;      /* Sundays and public holidays in calendars */
  /* shape */
  --radius-sm: 8px;  --radius-md: 12px;  --radius-lg: 14px;  --radius-pill: 999px;
  /* type */
  --font: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
```

- **Font**: Inter 400/500/600/700, self-hosted woff2 (SIL OFL, include its licence file). Fallback: system stack.
- **Type scale**: page title 26/700 (24 on phone) · section title 17/700 · body 14 (15–16 on phone cards) · small 12–13 · stat number 32/700.
- **Spacing**: multiples of 4. Card padding 18–20 (14–16 on phone). Gaps 12–24.
- **Cards**: white, 1px `--border`, `--radius-md` (phone: `--radius-lg`), no shadows except the phone bottom sheet / fixed summary.
- **Touch**: every interactive element ≥ 44 px tall. Main phone buttons 48–52 px. Phone inputs use 16 px font (prevents iOS zoom).
- **Contrast**: text ≥ 4.5:1. Colour is never the only signal (icon + word on every status).

## Status system (one mapping, used everywhere)

| Status | Label | Colours | Bootstrap icon |
|---|---|---|---|
| `PENDING` | En attente RH | pending | `hourglass-split` |
| `HR_APPROVED` | Chez le DG | hr-ok | `send` |
| `APPROVED` | Approuvé | approved | `check-circle` |
| `REJECTED_BY_HR` | Refusé (RH) | rejected | `x-circle` |
| `REJECTED_BY_CEO` | Refusé (DG) | rejected | `x-circle` |
| `CANCELLED` | Annulé | cancelled | `slash-circle` |

Define this mapping **once** (next to `LeaveStatus`), and render it through one template tag.

## Layout

- **≥ 768 px**: left sidebar (logo, role menu with badges, "Mes congés" section, user card at the bottom) + content (max-width ~1180 px, padding 28/32).
- **< 768 px**: no sidebar. Top bar (page title, avatar menu) + **bottom bar** with the role's 3–4 main entries; content padding 14–16; everything single column.
- User menu (avatar): Mon profil · Changer mon mot de passe · Déconnexion (POST).

| Role | Sidebar entries (badge) | Phone bottom bar |
|---|---|---|
| Employee | Accueil · Nouvelle demande · Mes demandes · Planning d'équipe | Accueil · Demander · Mes demandes · Planning |
| HR | Accueil · À traiter (waiting for HR) · Planning d'équipe (off today) · Employés et soldes (negative balances) · Jours fériés · Rapports · Journal d'activité · Mes congés: Nouvelle demande, Mes demandes | Accueil · À traiter · Planning · Employés |
| CEO | Décisions (waiting for CEO) · Vue d'ensemble · Planning d'équipe · Employés et soldes (read only) · Jours fériés · Rapports · Journal d'activité · Mes congés | Décisions · Vue d'ensemble · Planning |
| Superuser | Same as HR | Same as HR |

Badge counts must cost a constant number of queries per page.

## Shared components

| Component | Content |
|---|---|
| Status badge | Pill: icon + label, status colours |
| Stat card | Label (13, muted) · number (32/700) · one short line under it; the whole card is a link |
| Request card | Avatar initials · name · service · period (`lun. 14 → sam. 19 déc.`) · working days · status badge · optional comment block |
| Timeline | Soumis → RH → DG; done steps green, current step as a badge, future steps muted |
| Balance bar | One bar: used / pending / this request / available, with the numbers under it |
| Confirm dialog | One reusable `<dialog>` replacing every browser `confirm()`; optional required text field (used for refusals) |
| Toasts | Django messages shown as toasts (`aria-live="polite"`), auto-hide after 5 s except errors |
| Empty state | One sentence + the next useful action ("Tout est traité. Prochaine absence : …") |
| Page header | Title, one-line subtitle, actions on the right (wrap on phone) |

## Formats (template filters)

- Dates in lists: `lun. 15 déc.`; ranges: `lun. 14 → sam. 19 déc.` (add the year only if it differs from the current one). Dates in forms: `15/12/2026`.
- Waiting time: `depuis 5 h`, `depuis 1 jour`, `depuis 3 jours`. Red from 48 h.
- Day counts always with the unit: `5 j ouvrables`, `Restera : 13 j`.
- Use `timezone.localdate()` for "today".

## Screens (what each session builds)

**4b Employee (phone first)** — Home: blue balance card ("18 jours disponibles", bar, Pris / En attente / Droit), big "Nouvelle demande" button, "Prochain congé … dans N jours", my requests as cards with timeline and the HR/CEO comment, "Annuler" with the confirm dialog. Request form: month calendar to tap first then last day (Sundays shaded, holidays and existing approved leave marked with a dot, past days disabled); summary fixed at the bottom on phone (range, working days, days not counted, balance after) updated live by an HTMX endpoint; warnings for overlap / insufficient balance / past dates; Envoyer disabled until valid; confirmation screen with timeline.

**4c HR (computer first)** — Home: 4 stat cards (À traiter with count >48 h, Chez le DG with oldest wait, Absents aujourd'hui with names, Alertes); "Demandes à traiter" queue oldest first (employee + service, period + working days, waiting time red after 48 h, balance after (red + "Solde insuffisant" if negative), conflict badge "1 collègue (Formation)", Voir / Approuver / Refuser — Approuver asks an optional note for the CEO, Refuser requires a reason, row disappears + toast, no reload); "Chez le DG" with wait time and "Relancer"; alerts (negative balance, waiting >48 h, >10 unused days after 1 Oct); 14-day planning grid (row per employee, approved = solid green, pending = amber stripes, Sundays/holidays grey). Review page: two columns (request + timeline + balance bar + last 5 leaves + mini planning of the period | sticky decision panel with quick phrases). "Employés et soldes" page: search, filters, sort, balance bar per person, actions Ajuster / Modifier le droit / Historique, Excel export. "Journal d'activité" from the audit log with filters.

**4d CEO (phone first)** — "Décisions": one card per request oldest first (name, service, period, working days, **HR opinion in full** with who and when, Restera, Absents en même temps, Refuser outline red + Approuver green 48 px, refuse opens a bottom sheet with a required reason, card disappears + toast, empty state "Tout est traité"). "Vue d'ensemble": 3 numbers (en attente, jours approuvés ce mois, taux d'absence), absents aujourd'hui with return date, server-drawn SVG bar chart of leave days per month, read-only planning, recent decisions. Email deep links that survive login (`?next=`), 48 h reminders, per-request vs daily-summary preference.

**4e Polish** — every page at 375 px and 1280 px for each role, keyboard navigation, contrast, query-count tests for new pages, upgrade notes.
