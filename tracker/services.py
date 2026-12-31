"""Business logic for the habit tracker.

Views stay thin: everything that decides *what* happens lives here.
"""
import calendar
import datetime as dt
import zlib

from django.db import transaction
from django.db.models import Max, Prefetch
from django.shortcuts import get_object_or_404

from .models import Check, Habit, Month

# Sunday-first Russian weekday labels, indexed by (date.weekday() + 1) % 7.
RU_WEEKDAYS = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"]
RU_WEEKDAYS_FULL = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"]

RU_MONTHS = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
RU_MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]

WEEK_BLOCKS = [
    ("w1", "Неделя 1", "#3B6FE0"),
    ("w2", "Неделя 2", "#5CC97A"),
    ("w3", "Неделя 3", "#D45AD4"),
    ("w4", "Неделя 4", "#E8A33D"),
]
EXTRA_BLOCK = ("extra", "Доп", "#8A94A6")
BLOCK_SIZE = 7

# Habit colours (style B). Picked by name, so a habit keeps its colour when
# copied into the next month, like the history that also links by name.
HABIT_COLORS = [
    "#6366F1", "#0EA5E9", "#10B981", "#F59E0B",
    "#F43F5E", "#8B5CF6", "#14B8A6", "#F97316",
]

# Game layer (style B): XP per done check and level titles by minimum level.
XP_PER_CHECK = 10
LEVEL_TITLES = [(1, "Новичок"), (2, "Ученик"), (4, "Практик"), (7, "Упорный"), (10, "Мастер привычек"), (15, "Легенда")]

NAME_MAX_LENGTH = 120
EMOJI_MAX_LENGTH = 8

EXAMPLE_HABITS = [
    ("🧊", "Холодный душ с утра"),
    ("📵", "Не открыть Reels в кровати"),
    ("🚫", "День без сахара"),
    ("⏰", "Встать хотя бы со 2-го будильника"),
    ("😴", "8 часов сна"),
    ("💪", "10000 отжиманий"),
    ("🛍", "Без импульсивных покупок"),
    ("🤐", "Ни одной жалобы"),
    ("🙂", "Сделать одно честное внешнее усилие"),
    ("✨", "Попробовать что-то впервые"),
    ("⚡", "Решить сразу"),
    ("📝", "Записать мысль дня"),
]


class ServiceError(Exception):
    """A validation or business-rule error that maps to an HTTP status."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------

def validate_year_month(year, month):
    """Raise ValueError unless (year, month) is a sensible calendar month."""
    if not (1 <= int(month) <= 12):
        raise ValueError(f"month must be 1..12, got {month}")
    if not (1900 <= int(year) <= 2200):
        raise ValueError(f"year must be 1900..2200, got {year}")


def month_bounds(year, month):
    """Return (first_day, last_day) dates of the month."""
    days = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1), dt.date(year, month, days)


def adjacent_month(year, month, delta):
    """Return the (year, month) that is ``delta`` months away."""
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def month_label(year, month):
    """Russian month label, e.g. "Ноябрь 2026"."""
    return f"{RU_MONTHS[month - 1]} {year}"


def ru_weekday(day):
    """Short Russian weekday label for a date (week starts on Sunday)."""
    return RU_WEEKDAYS[(day.weekday() + 1) % 7]


def build_month_grid(year, month):
    """Split a month into fixed 7-day blocks.

    Days 1–7 form "Неделя 1", 8–14 "Неделя 2", 15–21 "Неделя 3",
    22–28 "Неделя 4"; any remaining days (29–31) go to "Доп".
    The "Доп" block is omitted when the month has exactly 28 days.

    Pure function: it touches neither the database nor the clock.

    Returns a dict::

        {
            "year": 2026, "month": 11, "days_in_month": 30,
            "blocks": [
                {"key": "w1", "title": "Неделя 1", "color": "#3B6FE0",
                 "days": [{"date": date, "day": 1, "weekday": "вс",
                           "weekday_index": 0}, ...]},
                ...
            ],
        }

    ``weekday_index`` is Sunday-first: 0 = вс … 6 = сб.
    """
    validate_year_month(year, month)
    days_in_month = calendar.monthrange(year, month)[1]
    specs = WEEK_BLOCKS + [EXTRA_BLOCK]
    blocks = []
    for index, (key, title, color) in enumerate(specs):
        start = index * BLOCK_SIZE + 1
        if start > days_in_month:
            break
        end = days_in_month if key == "extra" else min(start + BLOCK_SIZE - 1, days_in_month)
        days = []
        for day_number in range(start, end + 1):
            day = dt.date(year, month, day_number)
            weekday_index = (day.weekday() + 1) % 7
            days.append({
                "date": day,
                "day": day_number,
                "weekday": RU_WEEKDAYS[weekday_index],
                "weekday_index": weekday_index,
            })
        blocks.append({"key": key, "title": title, "color": color, "days": days})
    return {"year": year, "month": month, "days_in_month": days_in_month, "blocks": blocks}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def month_queryset():
    """Months with habits and their done checks prefetched (3 queries total)."""
    return Month.objects.prefetch_related(
        Prefetch("habits", queryset=Habit.objects.order_by("order", "id")),
        Prefetch("habits__checks", queryset=Check.objects.filter(done=True)),
    )


def get_or_create_month(user, year, month):
    """Fetch (or create) the user's month with all data prefetched."""
    validate_year_month(year, month)
    obj, _ = month_queryset().get_or_create(user=user, year=year, month=month)
    return obj


def load_month(user, month_id):
    """Reload a user's month with prefetched data; 404 if not theirs."""
    return get_object_or_404(month_queryset(), pk=month_id, user=user)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _percent(done, possible):
    """Percentage rounded to one decimal; 0 when there is nothing to count."""
    if possible <= 0:
        return 0.0
    return round(done * 100.0 / possible, 1)


def _counted_until(first, last, today):
    """Number of days of the month that are <= today."""
    if today < first:
        return 0
    if today >= last:
        return (last - first).days + 1
    return (today - first).days + 1


def compute_month_stats(month, today):
    """Compute every number the dashboard shows for one month.

    Only days up to and including ``today`` count towards percentages,
    so future days never lower a score. Any zero denominator yields 0.

    Uses ``month.habits.all()`` and ``habit.checks.all()``, so pass a month
    loaded through :func:`month_queryset` to avoid extra queries.

    Returns a JSON-serialisable dict with:

    - ``per_day_done``: list (one per day) of habits done that day
    - ``per_week_percent``: list of {key, title, color, done, possible, percent}
    - ``cumulative_series``: running completion % per day; ``None`` for
      future days
    - ``per_habit_percent``: list of {id, emoji, name, done, possible, percent}
      in habit order
    - ``top5``: the five best habits by percent, with ``rank`` 1–5
    - ``overall_percent``: month completion % up to today
    - plus ``habit_count``, ``days_in_month``, ``counted_days``,
      ``overall_done`` and ``overall_possible``.
    """
    first, last = month_bounds(month.year, month.month)
    days_in_month = last.day
    counted_days = _counted_until(first, last, today)
    habits = list(month.habits.all())
    habit_count = len(habits)

    per_day_done = [0] * days_in_month
    per_habit = []
    for habit in habits:
        done_days = {
            check.date.day
            for check in habit.checks.all()
            if check.done and first <= check.date <= last
        }
        for day_number in done_days:
            per_day_done[day_number - 1] += 1
        counted_done = sum(1 for d in done_days if d <= counted_days)
        per_habit.append({
            "id": habit.id,
            "emoji": habit.emoji,
            "name": habit.name,
            "done": counted_done,
            "possible": counted_days,
            "percent": _percent(counted_done, counted_days),
        })

    per_week = []
    for block in build_month_grid(month.year, month.month)["blocks"]:
        numbers = [d["day"] for d in block["days"] if d["day"] <= counted_days]
        done = sum(per_day_done[n - 1] for n in numbers)
        possible = habit_count * len(numbers)
        per_week.append({
            "key": block["key"],
            "title": block["title"],
            "color": block["color"],
            "done": done,
            "possible": possible,
            "percent": _percent(done, possible),
        })

    cumulative = []
    running = 0
    for index in range(days_in_month):
        day_number = index + 1
        if day_number > counted_days:
            cumulative.append(None)
            continue
        running += per_day_done[index]
        cumulative.append(_percent(running, habit_count * day_number))

    overall_done = sum(per_day_done[:counted_days])
    overall_possible = habit_count * counted_days

    ranked = sorted(enumerate(per_habit), key=lambda pair: (-pair[1]["percent"], pair[0]))
    top5 = [
        {"rank": rank, **{k: item[k] for k in ("id", "emoji", "name", "percent")}}
        for rank, (_, item) in enumerate(ranked[:5], start=1)
    ]

    return {
        "habit_count": habit_count,
        "days_in_month": days_in_month,
        "counted_days": counted_days,
        "per_day_done": per_day_done,
        "per_week_percent": per_week,
        "cumulative_series": cumulative,
        "per_habit_percent": per_habit,
        "top5": top5,
        "overall_done": overall_done,
        "overall_possible": overall_possible,
        "overall_percent": _percent(overall_done, overall_possible),
    }


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------

def habit_color(name):
    """Stable colour for a habit name (case and surrounding spaces ignored)."""
    key = name.strip().lower().encode("utf-8")
    return HABIT_COLORS[zlib.crc32(key) % len(HABIT_COLORS)]


def serialize_habit(habit):
    """Habit as JSON, with the ISO dates of its done checks."""
    return {
        "id": habit.id,
        "emoji": habit.emoji,
        "name": habit.name,
        "color": habit_color(habit.name),
        "order": habit.order,
        "checks": sorted(c.date.isoformat() for c in habit.checks.all() if c.done),
    }


def build_page_payload(month, today, urls):
    """Everything the tracker page needs, embedded once via json_script."""
    grid = build_month_grid(month.year, month.month)
    blocks = []
    for block in grid["blocks"]:
        blocks.append({
            "key": block["key"],
            "title": block["title"],
            "color": block["color"],
            "days": [
                {
                    "iso": d["date"].isoformat(),
                    "day": d["day"],
                    "weekday": d["weekday"],
                    "is_future": d["date"] > today,
                    "is_today": d["date"] == today,
                }
                for d in block["days"]
            ],
        })
    return {
        "month": {
            "id": month.id,
            "year": month.year,
            "month": month.month,
            "label": month_label(month.year, month.month),
            "genitive": RU_MONTHS_GENITIVE[month.month - 1],
            "title": month.title,
        },
        "today": today.isoformat(),
        "grid": {"days_in_month": grid["days_in_month"], "blocks": blocks},
        "habits": [serialize_habit(h) for h in month.habits.all()],
        "stats": compute_month_stats(month, today),
        "urls": urls,
    }


def month_summaries(user, today):
    """All of a user's months with their overall % (3 queries)."""
    result = []
    for month in month_queryset().filter(user=user).order_by("-year", "-month"):
        stats = compute_month_stats(month, today)
        result.append({
            "month": month,
            "label": month_label(month.year, month.month),
            "habit_count": stats["habit_count"],
            "percent": stats["overall_percent"],
            "is_current": (month.year, month.month) == (today.year, today.month),
        })
    return result


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _to_int(value, field):
    if isinstance(value, bool):
        raise ServiceError(f"Поле {field} должно быть числом.")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise ServiceError(f"Поле {field} должно быть числом.")


def _parse_date(value):
    if not isinstance(value, str):
        raise ServiceError("Дата должна быть строкой в формате ГГГГ-ММ-ДД.")
    try:
        return dt.date.fromisoformat(value.strip())
    except ValueError:
        raise ServiceError("Некорректная дата, ожидается ГГГГ-ММ-ДД.") from None


def clean_name(value):
    """Validate a habit name: non-empty, at most 120 characters."""
    if not isinstance(value, str):
        raise ServiceError("Название должно быть строкой.")
    name = " ".join(value.split())
    if not name:
        raise ServiceError("Название не может быть пустым.")
    if len(name) > NAME_MAX_LENGTH:
        raise ServiceError(f"Название не длиннее {NAME_MAX_LENGTH} символов.")
    return name


def clean_emoji(value):
    """Validate an emoji: optional, at most 8 characters."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ServiceError("Эмодзи должно быть строкой.")
    emoji = value.strip()
    if len(emoji) > EMOJI_MAX_LENGTH:
        raise ServiceError(f"Эмодзи не длиннее {EMOJI_MAX_LENGTH} символов.")
    return emoji


def _next_order(month):
    current = month.habits.aggregate(m=Max("order"))["m"]
    return 0 if current is None else current + 1


# ---------------------------------------------------------------------------
# Commands (called by the JSON API)
# ---------------------------------------------------------------------------

def toggle_check(user, habit_id, date_value, today, done=None):
    """Flip the check of a habit on a date. Returns (done, month_id).

    With ``done`` (True/False) the check is set to that value instead of
    flipped, so a request replayed from the offline queue is idempotent.

    Rules: the habit must belong to ``user`` (else 404), the date must be
    inside the habit's month and not after ``today`` (else 400).
    """
    habit_id = _to_int(habit_id, "habit_id")
    day = _parse_date(date_value)
    if done is not None and not isinstance(done, bool):
        raise ServiceError("Поле done должно быть true или false.")
    habit = get_object_or_404(
        Habit.objects.select_related("month"), pk=habit_id, month__user=user
    )
    first, last = month_bounds(habit.month.year, habit.month.month)
    if not first <= day <= last:
        raise ServiceError("Дата не относится к месяцу этой привычки.")
    if day > today:
        raise ServiceError("Нельзя отмечать будущие дни.")
    with transaction.atomic():
        check, created = Check.objects.select_for_update().get_or_create(
            habit=habit, date=day, defaults={"done": True if done is None else done}
        )
        if not created:
            check.done = (not check.done) if done is None else done
            check.save(update_fields=["done"])
    return check.done, habit.month_id


def create_habit(user, month_id, emoji, name):
    """Append a new habit to the user's month."""
    month_id = _to_int(month_id, "month_id")
    month = get_object_or_404(Month, pk=month_id, user=user)
    habit = Habit.objects.create(
        month=month,
        emoji=clean_emoji(emoji),
        name=clean_name(name),
        order=_next_order(month),
    )
    return habit


def update_habit(user, habit_id, data):
    """Update emoji and/or name of a habit. Missing keys stay unchanged."""
    habit = get_object_or_404(Habit, pk=habit_id, month__user=user)
    fields = []
    if "emoji" in data:
        habit.emoji = clean_emoji(data["emoji"])
        fields.append("emoji")
    if "name" in data:
        habit.name = clean_name(data["name"])
        fields.append("name")
    if not fields:
        raise ServiceError("Нечего обновлять: передайте emoji или name.")
    habit.save(update_fields=fields)
    return habit


def delete_habit(user, habit_id):
    """Delete a habit (and its checks). Returns its month id."""
    habit = get_object_or_404(Habit, pk=habit_id, month__user=user)
    month_id = habit.month_id
    habit.delete()
    return month_id


def reorder_habits(user, month_id, ordered_ids):
    """Set habit order. ``ordered_ids`` must list every habit exactly once."""
    month_id = _to_int(month_id, "month_id")
    month = get_object_or_404(Month, pk=month_id, user=user)
    if not isinstance(ordered_ids, list):
        raise ServiceError("ordered_ids должен быть списком.")
    ids = [_to_int(value, "ordered_ids") for value in ordered_ids]
    habits = {h.id: h for h in month.habits.all()}
    if len(ids) != len(set(ids)) or set(ids) != set(habits):
        raise ServiceError("Список должен содержать все привычки месяца ровно один раз.")
    for position, habit_id in enumerate(ids):
        habits[habit_id].order = position
    Habit.objects.bulk_update(habits.values(), ["order"])


def _append_habits(month, items):
    """Create habits from (emoji, name, order|None) skipping existing names."""
    existing = {h.name.casefold() for h in month.habits.all()}
    has_existing = bool(existing)
    next_order = _next_order(month)
    new = []
    for emoji, name, order in items:
        if name.casefold() in existing:
            continue
        existing.add(name.casefold())
        if has_existing or order is None:
            order = next_order
        next_order = max(next_order, order) + 1
        new.append(Habit(month=month, emoji=emoji, name=name, order=order))
    Habit.objects.bulk_create(new)
    return len(new)


def copy_habits_from_previous(user, month_id):
    """Copy habit emoji/name/order from the previous calendar month.

    Checks are never copied. Habits whose name already exists in the
    target month are skipped. Returns the number of habits created.
    """
    month_id = _to_int(month_id, "month_id")
    month = get_object_or_404(Month, pk=month_id, user=user)
    prev_year, prev_month = adjacent_month(month.year, month.month, -1)
    source = (
        Habit.objects.filter(
            month__user=user, month__year=prev_year, month__month=prev_month
        ).order_by("order", "id")
    )
    items = [(h.emoji, h.name, h.order) for h in source]
    if not items:
        raise ServiceError("В прошлом месяце нет привычек для копирования.")
    with transaction.atomic():
        return _append_habits(month, items)


def add_example_habits(user, month_id):
    """Insert the built-in example habits. Returns how many were created."""
    month_id = _to_int(month_id, "month_id")
    month = get_object_or_404(Month, pk=month_id, user=user)
    items = [(emoji, name, None) for emoji, name in EXAMPLE_HABITS]
    with transaction.atomic():
        return _append_habits(month, items)


# ---------------------------------------------------------------------------
# Habits pages
# ---------------------------------------------------------------------------

def _done_days(habit, first, last):
    """Set of day numbers on which the habit was done (uses prefetched checks)."""
    return {
        c.date.day for c in habit.checks.all()
        if c.done and first <= c.date <= last
    }


def _color_by_day(year, month):
    grid = build_month_grid(year, month)
    return {d["day"]: b["color"] for b in grid["blocks"] for d in b["days"]}


def compute_streaks(done_days, counted_days):
    """Return (current, best) streaks of consecutive done days up to ``counted_days``.

    The current streak ends today, or yesterday when today is not ticked
    yet, so a day that is still in progress never resets it.
    """
    best = run = 0
    for day_number in range(1, counted_days + 1):
        run = run + 1 if day_number in done_days else 0
        best = max(best, run)
    current = 0
    day_number = counted_days
    if day_number and day_number not in done_days:
        day_number -= 1
    while day_number >= 1 and day_number in done_days:
        current += 1
        day_number -= 1
    return current, best


def greeting(hour):
    """Greeting by local hour (style C)."""
    if 5 <= hour < 12:
        return "Доброе утро"
    if 12 <= hour < 18:
        return "Добрый день"
    if 18 <= hour < 23:
        return "Добрый вечер"
    return "Доброй ночи"


def day_label(day):
    """Russian label like "среда, 24 декабря"."""
    return f"{RU_WEEKDAYS_FULL[(day.weekday() + 1) % 7]}, {day.day} {RU_MONTHS_GENITIVE[day.month - 1]}"


def day_checklist(user, day, today):
    """Habits of the month containing ``day`` with their state on that day.

    For the "Today" screen. ``streak_before`` is the streak not counting
    ``day`` itself, so the page can show ``streak_before + 1`` once ticked.
    The month of ``today`` is created if missing; other months are not.
    """
    if (day.year, day.month) == (today.year, today.month):
        month = get_or_create_month(user, day.year, day.month)
    else:
        month = month_queryset().filter(user=user, year=day.year, month=day.month).first()
    items = []
    if month is not None:
        first, last = month_bounds(day.year, day.month)
        for habit in month.habits.all():
            done_days = _done_days(habit, first, last)
            streak_before, _ = compute_streaks(done_days - {day.day}, day.day)
            items.append({
                "id": habit.id,
                "emoji": habit.emoji,
                "name": habit.name,
                "color": habit_color(habit.name),
                "done": day.day in done_days,
                "streak_before": streak_before,
            })
    week = []
    for offset in range(6, -1, -1):
        d = today - dt.timedelta(days=offset)
        week.append({
            "iso": d.isoformat(),
            "day": d.day,
            "weekday": ru_weekday(d),
            "is_today": d == today,
            "is_selected": d == day,
        })
    return {
        "month": month,
        "items": items,
        "done_count": sum(1 for i in items if i["done"]),
        "week": week,
    }


def level_for_xp(xp):
    """(level, xp into the level, xp needed for the next one).

    Level 1 -> 2 needs 100 XP and every next level needs 50 more.
    Mirrored in static/js/today.js.
    """
    level, need = 1, 100
    while xp >= need:
        xp -= need
        level += 1
        need += 50
    return level, xp, need


def level_title(level):
    return [title for minimum, title in LEVEL_TITLES if level >= minimum][-1]


def game_profile(user, today):
    """Level, XP and badges computed from existing checks (style B)."""
    total = Check.objects.filter(habit__month__user=user, done=True).count()
    xp = total * XP_PER_CHECK
    level, xp_in_level, xp_needed = level_for_xp(xp)

    best_streak = 0
    perfect_day = False
    month = month_queryset().filter(user=user, year=today.year, month=today.month).first()
    if month is not None:
        first, last = month_bounds(today.year, today.month)
        counted = _counted_until(first, last, today)
        habits = list(month.habits.all())
        per_day = [0] * (counted + 1)
        for habit in habits:
            done_days = _done_days(habit, first, last)
            best_streak = max(best_streak, compute_streaks(done_days, counted)[1])
            for n in done_days:
                if n <= counted:
                    per_day[n] += 1
        perfect_day = bool(habits) and any(count == len(habits) for count in per_day[1:])

    badges = [
        {"icon": "✨", "title": "Первая отметка", "hint": "Отметьте любую привычку", "earned": total >= 1},
        {"icon": "🌟", "title": "Идеальный день", "hint": "Все привычки за один день", "earned": perfect_day},
        {"icon": "🔥", "title": "Неделя подряд", "hint": "Серия 7 дней в этом месяце", "earned": best_streak >= 7},
        {"icon": "💯", "title": "100 отметок", "hint": f"Отмечено {min(total, 100)} из 100", "earned": total >= 100},
        {"icon": "🏆", "title": "Месяц подряд", "hint": "Серия 30 дней в этом месяце", "earned": best_streak >= 30},
    ]
    return {
        "level": level,
        "title": level_title(level),
        "xp": xp,
        "xp_in_level": xp_in_level,
        "xp_needed": xp_needed,
        "xp_per_check": XP_PER_CHECK,
        "badges": badges,
        "badges_earned": sum(1 for b in badges if b["earned"]),
    }


def habits_overview(month, today):
    """Per-habit cards for the habits page: %, rank, streaks and a day strip."""
    first, last = month_bounds(month.year, month.month)
    counted = _counted_until(first, last, today)
    stats = compute_month_stats(month, today)
    info_by_id = {h["id"]: h for h in stats["per_habit_percent"]}
    rank_by_id = {
        item["id"]: rank
        for rank, item in enumerate(
            sorted(stats["per_habit_percent"], key=lambda h: -h["percent"]), start=1
        )
    }
    colors = _color_by_day(month.year, month.month)
    cards = []
    for habit in month.habits.all():
        done_days = _done_days(habit, first, last)
        current, best = compute_streaks(done_days, counted)
        info = info_by_id[habit.id]
        cards.append({
            "habit": habit,
            "color": habit_color(habit.name),
            "percent": info["percent"],
            "done": info["done"],
            "possible": info["possible"],
            "rank": rank_by_id[habit.id],
            "current_streak": current,
            "best_streak": best,
            "strip": [
                {"day": n, "color": colors[n], "done": n in done_days, "future": n > counted}
                for n in range(1, last.day + 1)
            ],
        })
    return {"cards": cards, "stats": stats}


def habit_detail(user, habit_id, today):
    """Everything for one habit's page: stats, calendar, blocks, history by name."""
    habit = get_object_or_404(
        Habit.objects.select_related("month").prefetch_related(
            Prefetch("checks", queryset=Check.objects.filter(done=True))
        ),
        pk=habit_id,
        month__user=user,
    )
    month = habit.month
    first, last = month_bounds(month.year, month.month)
    counted = _counted_until(first, last, today)
    done_days = _done_days(habit, first, last)
    current, best = compute_streaks(done_days, counted)
    counted_done = sum(1 for d in done_days if d <= counted)
    colors = _color_by_day(month.year, month.month)

    lead = (first.weekday() + 1) % 7  # Sunday-first column of day 1
    cells = [None] * lead
    for n in range(1, last.day + 1):
        day = first.replace(day=n)
        cells.append({
            "day": n,
            "iso": day.isoformat(),
            "color": colors[n],
            "done": n in done_days,
            "future": day > today,
            "today": day == today,
            "aria": f"{habit.name} — {n} {RU_MONTHS_GENITIVE[month.month - 1]}",
        })
    while len(cells) % 7:
        cells.append(None)
    weeks = [cells[i:i + 7] for i in range(0, len(cells), 7)]

    blocks = []
    for block in build_month_grid(month.year, month.month)["blocks"]:
        numbers = [d["day"] for d in block["days"] if d["day"] <= counted]
        done = sum(1 for n in numbers if n in done_days)
        blocks.append({
            "title": block["title"],
            "color": block["color"],
            "done": done,
            "possible": len(numbers),
            "percent": _percent(done, len(numbers)),
        })

    history = []
    same_name = (
        Habit.objects.filter(month__user=user, name__iexact=habit.name)
        .select_related("month")
        .prefetch_related(Prefetch("checks", queryset=Check.objects.filter(done=True)))
        .order_by("month__year", "month__month")
    )
    for other in same_name:
        o_first, o_last = month_bounds(other.month.year, other.month.month)
        o_counted = _counted_until(o_first, o_last, today)
        o_done = sum(1 for d in _done_days(other, o_first, o_last) if d <= o_counted)
        history.append({
            "label": month_label(other.month.year, other.month.month),
            "habit_id": other.id,
            "percent": _percent(o_done, o_counted),
            "is_current": other.id == habit.id,
        })

    return {
        "habit": habit,
        "habit_color": habit_color(habit.name),
        "month": month,
        "month_label": month_label(month.year, month.month),
        "percent": _percent(counted_done, counted),
        "done": counted_done,
        "possible": counted,
        "current_streak": current,
        "best_streak": best,
        "weekdays": RU_WEEKDAYS,
        "weeks": weeks,
        "blocks": blocks,
        "history": history,
    }


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

REPORT_MONTHS = 6


def build_report(user, year, month, today):
    """Monthly report: summary, weekday analysis, comparison and 6-month trend.

    Habits of other months are matched to this month's habits by name.
    """
    validate_year_month(year, month)
    start_year, _ = adjacent_month(year, month, -(REPORT_MONTHS - 1))
    months = {
        (m.year, m.month): m
        for m in month_queryset().filter(user=user, year__gte=start_year, year__lte=year)
    }
    current = months.get((year, month))
    if current is None:
        current = get_or_create_month(user, year, month)
        months[(year, month)] = current

    stats = compute_month_stats(current, today)
    first, last = month_bounds(year, month)
    counted = stats["counted_days"]

    # Completion % per weekday (Sunday-first), only for days up to today.
    weekday_done = [0] * 7
    weekday_days = [0] * 7
    for n in range(1, counted + 1):
        idx = (first.replace(day=n).weekday() + 1) % 7
        weekday_done[idx] += stats["per_day_done"][n - 1]
        weekday_days[idx] += 1
    weekday_percent = [
        _percent(weekday_done[i], weekday_days[i] * stats["habit_count"]) for i in range(7)
    ]

    best_day = None
    if counted and stats["habit_count"]:
        values = stats["per_day_done"][:counted]
        top = max(values)
        n = values.index(top) + 1
        best_day = {"done": top, "label": f"{n} {RU_MONTHS_GENITIVE[month - 1]}"}

    habits = []
    for habit in current.habits.all():
        done_days = _done_days(habit, first, last)
        cur, best = compute_streaks(done_days, counted)
        done = sum(1 for d in done_days if d <= counted)
        habits.append({
            "id": habit.id,
            "emoji": habit.emoji,
            "name": habit.name,
            "done": done,
            "possible": counted,
            "percent": _percent(done, counted),
            "current_streak": cur,
            "best_streak": best,
        })
    ranked = sorted(habits, key=lambda h: -h["percent"])

    trend = []
    names = {h["name"].casefold() for h in habits}
    history = {name: [] for name in names}
    for offset in range(REPORT_MONTHS - 1, -1, -1):
        y, m = adjacent_month(year, month, -offset)
        obj = months.get((y, m))
        m_stats = compute_month_stats(obj, today) if obj else None
        trend.append({
            "label": month_label(y, m),
            "short": f"{RU_MONTHS[m - 1][:3]} {str(y)[2:]}",
            "percent": m_stats["overall_percent"] if m_stats and m_stats["habit_count"] else None,
        })
        by_name = {}
        if m_stats:
            by_name = {h["name"].casefold(): h["percent"] for h in m_stats["per_habit_percent"]}
        for name in names:
            history[name].append(by_name.get(name))
    for item in habits:
        item["history"] = history[item["name"].casefold()]

    prev = trend[-2]["percent"]
    delta = None if prev is None else round(stats["overall_percent"] - prev, 1)

    return {
        "month": current,
        "label": month_label(year, month),
        "stats": stats,
        "habits": habits,
        "best_habit": ranked[0] if ranked else None,
        "worst_habit": ranked[-1] if len(ranked) > 1 else None,
        "best_day": best_day,
        "weekday_labels": RU_WEEKDAYS,
        "weekday_percent": weekday_percent,
        "prev_percent": prev,
        "delta": delta,
        "trend": trend,
    }


def report_csv_rows(month, today):
    """Rows for the CSV export of a month, header first."""
    first, last = month_bounds(month.year, month.month)
    counted = _counted_until(first, last, today)
    header = ["Эмодзи", "Привычка", "Выполнено", "Возможно", "%", "Лучшая серия"]
    header += [str(n) for n in range(1, last.day + 1)]
    rows = [header]
    for habit in month.habits.all():
        done_days = _done_days(habit, first, last)
        done = sum(1 for d in done_days if d <= counted)
        _, best = compute_streaks(done_days, counted)
        row = [habit.emoji, habit.name, done, counted, _percent(done, counted), best]
        row += [1 if n in done_days else 0 for n in range(1, last.day + 1)]
        rows.append(row)
    return rows
