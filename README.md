# Qadam — Monthly Habit Tracker

A dark, gamified habit tracker. Each month is a grid of habits × days. Ticking a box
instantly updates the daily bar chart, week progress bars, cumulative area chart,
top‑5 list, donut and the per‑habit % table, all without reloading the page.

Stack: Python 3.12+ · Django 5.2 · SQLite (PostgreSQL via `DATABASE_URL`) · Django
templates + vanilla JS · Chart.js 4.4.1 (cdnjs) · Montserrat.

## Project layout

```
.
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── habitgame/            # settings, urls, wsgi, asgi
├── accounts/             # register / login / logout (built-in User)
│   ├── forms.py  views.py  urls.py  tests.py
├── tracker/
│   ├── models.py         # Month, Habit, Check
│   ├── services.py       # ALL business logic: build_month_grid, compute_month_stats, commands
│   ├── views.py          # thin pages + JSON API
│   ├── urls.py  admin.py
│   ├── management/commands/seed_demo.py
│   ├── migrations/0001_initial.py
│   └── tests/            # test_grid.py, test_stats.py, test_api.py
├── templates/
│   ├── base.html
│   ├── accounts/  login.html  register.html  _form_fields.html
│   └── tracker/   month.html  months.html
└── static/
    ├── css/app.css
    └── js/tracker.js
```

## Setup

```bash
# 1. virtualenv
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

# 2. dependencies
pip install -r requirements.txt

# 3. environment
cp .env.example .env          # Windows: copy .env.example .env
# edit SECRET_KEY; keep DEBUG=True for local development

# 4. database
python manage.py migrate

# 5. demo data (user demo / demo12345 with example habits and random checks)
python manage.py seed_demo

# 6. run
python manage.py runserver
```

Open http://127.0.0.1:8000/ and log in as **demo / demo12345**, or register.
Optional admin: `python manage.py createsuperuser`, then `/admin/`.

### Environment variables (`.env`)

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | insecure dev key | **Set it** in production |
| `DEBUG` | `False` | `True` for local dev (static files are only served by `runserver` with DEBUG on) |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | comma separated |
| `TIME_ZONE` | `Asia/Dushanbe` | "today" = `timezone.localdate()` in this zone |
| `DATABASE_URL` | empty → SQLite `db.sqlite3` | e.g. `postgres://user:pass@host:5432/habitgame` (install `psycopg[binary]`) |
| `CSRF_TRUSTED_ORIGINS` | empty | for HTTPS deployments |

## Tests

```bash
python manage.py test
```

The suite covers:
- `build_month_grid` for Feb 2024, Feb 2026, Apr 2026 and Mar 2026
- `compute_month_stats`
- the JSON API: toggle, validation, 404 for other users' objects, CSRF
- copy‑habits
- page query counts (≤ 5)

## Pages & API

| URL | |
|---|---|
| `/` | redirect to the current month (created if missing) |
| `/today/` (`?date=` one of the last 7 days) | phone checklist: tap a habit to mark the day; start page of the installed app |
| `/month/<year>/<month>/` | tracker page (month created on first visit) |
| `/months/` | all your months with completion % |
| `/habits/<year>/<month>/` | habit cards: %, rank, current/best streak, day strip |
| `/habit/<id>/` | one habit: tickable calendar, streaks, week blocks, history across months (matched by name) |
| `/reports/<year>/<month>/` | report: KPIs, Δ vs previous month, 6‑month trend, weekday analysis, per‑habit table with history |
| `/reports/<year>/<month>/csv/` | CSV export (UTF‑8 BOM, `;` separator, so it opens correctly in Excel) |
| `/accounts/register/`, `/accounts/login/`, `/accounts/logout/` (POST) | auth |

All API endpoints are `POST`, JSON, CSRF‑protected and login‑required. Errors come back as
`{"error": "..."}` with status 400/403/404.

| Endpoint | Body | Response |
|---|---|---|
| `/api/check/toggle/` | `{habit_id, date, done?, skip?}` — without `done` it flips, with `done: true/false` it sets that value; `skip: true/false` marks/unmarks an excused day | `{done, skipped, stats, habit}` |
| `/api/habit/create/` | `{month_id, emoji, name}` | `{habit, stats}` (201) |
| `/api/habit/<id>/update/` | `{emoji?, name?, schedule?, weekdays?, per_week?}` — `schedule` is `daily`, `weekdays` (bit mask, bit 0 = вс … bit 6 = сб) or `weekly` (`per_week` 1–7) | `{habit, stats}` |
| `/api/habit/<id>/delete/` | – | `{stats}` |
| `/api/habit/reorder/` | `{month_id, ordered_ids[]}` | `{ok}` |
| `/api/month/<id>/copy-habits/` | – | `{habits, copied, stats}` |
| `/api/month/<id>/add-examples/` | – | `{habits, added, stats}` |

`stats` always comes from `tracker.services.compute_month_stats(month, today)`. The page's
first render embeds the same object via `json_script`, so there is a single source of truth.

## Phone app (PWA)

The site installs on a phone like an app: icon on the home screen, opens full screen on `/today/`.

- `/manifest.webmanifest`, `/sw.js` (service worker, served from the root so it covers every page),
  `/offline/` — see `habitgame/pwa.py`. Icons are in `static/icons/`.
- Offline: static files and every page you opened are kept on the phone; a page never opened shows `/offline/`.
- Ticks without network are queued in `localStorage` (`static/js/pwa.js`, `window.PendingChecks`) and sent
  with `done: true/false` when the phone is back online, so a resend never flips a tick twice.
- Login/logout pages clear the cached pages, so the next user on the device doesn't see them.
- After changing `templates/pwa/sw.js` or the precached files, bump `SW_VERSION` in `habitgame/pwa.py`.

**Service workers only run on HTTPS** (or `localhost`). Opening `http://192.168.x.x:8000` from a phone shows
the site but won't install it. For a test on a real phone use an HTTPS tunnel, e.g.
`cloudflared tunnel --url http://localhost:8000`, add the tunnel host to `ALLOWED_HOSTS` and
`CSRF_TRUSTED_ORIGINS`, open the `https://…` link on the phone and choose "Install app" / "Add to Home Screen".

## Decisions on ambiguous points

- **Weeks.** Blocks are fixed 7‑day chunks: days 1–7 = "Неделя 1", 8–14, 15–21, 22–28, and
  29–31 = "Доп". "Weeks start on Sunday" only sets the weekday labels (вс пн вт ср чт пт сб).
  A 28‑day February has no "Доп" block.
- **Percentages** count only days ≤ today, as done ÷ possible summed over habits (habits
  have no start date). Values are rounded to 0.1 in the API and to whole numbers in the UI.
  A zero denominator gives 0.
- **Schedules.** A *daily* habit can be done every day; a *weekdays* habit only on its
  planned weekdays (ticks on other days show in the grid but do not count). A *weekly* habit
  ("N times a week") needs `round(N × usable days ÷ 7)` ticks per 7‑day block; extra ticks
  are capped, and a block still in progress only counts a miss once the target can no
  longer be met.
- **Skipped days** (`Check.skipped`, set by right click / long press) are left out of every
  percentage, shrink a weekly target, and neither extend nor break a streak. Days a habit is
  not planned are neutral for streaks too. Skips may be set ahead of time; ticks may not.
- **Cumulative series:** on day *d* it is done ÷ possible as of day *d*.
  Future days are `null` (not drawn).
- **Week %:** done ÷ possible within the block up to today. A block that is entirely in
  the future shows 0%.
- **Toggling** flips `Check.done` on an existing row, or creates a row with `done=True`.
  Ticking a skipped day clears the skip. Only `done=True` rows count as done.
- **Future dates** are rejected with 400 (except `skip`). A date outside the habit's month is also 400.
  Another user's habit or month gives 404. Anonymous API calls get a JSON 403.
- **Carry‑over.** The first time a month is opened empty, it gets the habits (with their
  schedules) of the latest earlier month that has any. `Month.carry_checked` makes this a
  one‑time step, so a month emptied on purpose stays empty.
- **Copy habits** copies emoji, name, order and schedule from the latest earlier month that
  has habits, never checks. Habits whose name already exists in the target month are skipped. If the
  target is empty, the original `order` values are kept; otherwise copies are appended.
  If the previous month has no habits, the API returns 400 with a message (shown as a toast).
- **"Добавить примеры"** needed an endpoint that the spec didn't list:
  `/api/month/<id>/add-examples/`. It inserts the 10 example habits and skips existing names.
- **Visiting any `/month/<y>/<m>/`** creates that month, so ← / → always work. Valid ranges
  are years 1900–2200 and months 1–12; anything else is 404.
- **Reordering** works by dragging the ⋮⋮ handle (pointer events, so mouse and touch both
  work), or by focusing the handle and pressing ↑ / ↓.
- **Editing** works by double‑clicking the name, or with the ✎ button (useful on touch
  screens). Enter saves, Esc cancels, and clicking away saves.
- **Grid size:** the toolbar above the grid switches cell size (S/M/L) and changes the
  "Привычки" column width (− ⟲ +). You can also drag the column's right edge (double‑click
  resets it). Both settings are saved in the browser (localStorage). Habit names always wrap
  in full and are never truncated.
- **Streaks:** the current streak ends today, or yesterday if today isn't ticked yet.
- **Delete** uses an in‑page modal. There are no `alert`/`confirm` calls anywhere.
- **Layout ≥ 1200px:** the dashboard (column chart + area chart) and the grid sit in the
  main column, and the right panel is a third column beside them. Below 1200px the right
  panel moves under the grid. At ≤ 600px everything stacks with a 16px gutter, and only the
  grid scrolls horizontally.
- **Python:** written for 3.12+. Also verified on Python 3.14 with Django 5.2.19.

## Acceptance checklist

- [x] Fresh clone runs with no errors: `migrate`, `seed_demo` and `check` all succeed.
- [x] Ticking a box updates the bars, week %, area chart, top‑5, donut and % table without a
      page reload. The UI is optimistic; on failure it rolls back and shows a toast.
- [x] The grid is correct for 28/29/30/31‑day months, and days 29–31 go into "Доп"
      (unit tested).
- [x] Future days are disabled and today's column is highlighted.
- [x] Works at 390px width with no page‑level horizontal scroll. Verified in a 390px
      viewport: `scrollWidth == clientWidth == 390`.
- [x] No browser `alert`/`confirm` dialogs anywhere.
- [x] All tests pass (`python manage.py test`).
