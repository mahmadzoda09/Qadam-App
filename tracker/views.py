"""Pages and JSON API. All logic lives in tracker.services."""
import csv
import datetime as dt
import json
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.csrf import csrf_failure as default_csrf_failure

from . import services
from .services import ServiceError


def csrf_failure(request, reason=""):
    """JSON 403 for the API, Django's default page elsewhere."""
    if request.path.startswith("/api/"):
        return JsonResponse({"error": "CSRF-проверка не пройдена. Обновите страницу."}, status=403)
    return default_csrf_failure(request, reason=reason)


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@login_required
def index(request):
    """Redirect to the current month, creating it if needed."""
    today = timezone.localdate()
    services.get_or_create_month(request.user, today.year, today.month)
    return redirect("tracker:month_detail", year=today.year, month=today.month)


@login_required
def month_detail(request, year, month):
    """The main tracker page."""
    try:
        month_obj = services.get_or_create_month(request.user, year, month)
    except ValueError:
        raise Http404("Нет такого месяца") from None
    today = timezone.localdate()
    urls = {
        "toggle": reverse("tracker:api_toggle"),
        "create": reverse("tracker:api_habit_create"),
        "reorder": reverse("tracker:api_habit_reorder"),
        "update": reverse("tracker:api_habit_update", args=[0]),
        "delete": reverse("tracker:api_habit_delete", args=[0]),
        "habit_page": reverse("tracker:habit_detail", args=[0]),
        "copy": reverse("tracker:api_copy_habits", args=[month_obj.id]),
        "examples": reverse("tracker:api_add_examples", args=[month_obj.id]),
    }
    context = {
        "month": month_obj,
        "label": services.month_label(year, month),
        "pager": _pager(request, "month_detail", year, month),
        "today_label": f"{today.day} {services.RU_MONTHS_GENITIVE[today.month - 1]}",
        "page_data": services.build_page_payload(month_obj, today, urls),
    }
    return render(request, "tracker/month.html", context)


def _month_or_404(user, year, month):
    try:
        return services.get_or_create_month(user, year, month)
    except ValueError:
        raise Http404("Нет такого месяца") from None


# Pages the month switcher can point at (also the whitelist for month_jump).
PAGER_PAGES = {
    "month_detail": "tracker:month_detail",
    "habits": "tracker:habits",
    "report": "tracker:report",
}
MONTHS_PER_PAGE = 12


def _pager(request, page, year, month):
    """Context for templates/tracker/_month_pager.html."""
    name = PAGER_PAGES[page]
    today = timezone.localdate()
    items = services.month_pager(request.user, year, month, today)
    for item in items:
        item["url"] = reverse(name, args=[item["year"], item["month"]])
    radius = services.PAGER_RADIUS
    is_today_month = (year, month) == (today.year, today.month)
    return {
        "items": items,
        "prev_url": items[radius - 1]["url"],
        "next_url": items[radius + 1]["url"],
        "today_url": None if is_today_month else reverse(name, args=[today.year, today.month]),
        "page": page,
        "value": f"{year:04d}-{month:02d}",
    }


@login_required
def month_jump(request):
    """Open the month picked in the switcher (?to=YYYY-MM&page=...); works without JS."""
    name = PAGER_PAGES.get(request.GET.get("page"), "tracker:month_detail")
    try:
        year, month = (int(part) for part in request.GET.get("to", "").split("-"))
        services.validate_year_month(year, month)
    except ValueError:
        return redirect("tracker:index")
    return redirect(name, year=year, month=month)


@login_required
def today_page(request):
    """Phone-first checklist: tap a habit to mark the day. ?date= picks one of the last 7 days."""
    today = timezone.localdate()
    day = today
    if request.GET.get("date"):
        try:
            day = dt.date.fromisoformat(request.GET["date"])
        except ValueError:
            return redirect("tracker:today")
        if not today - dt.timedelta(days=6) <= day <= today:
            return redirect("tracker:today")
    data = services.day_checklist(request.user, day, today)
    month = data["month"]
    game = services.game_profile(request.user, today)
    context = {
        **data,
        "game": game,
        "greeting": services.greeting(timezone.localtime().hour),
        "day": day,
        "is_today": day == today,
        "day_label": services.day_label(day),
        "page_data": {
            "date": day.isoformat(),
            "toggle": reverse("tracker:api_toggle"),
            "copy": reverse("tracker:api_copy_habits", args=[month.id]) if month else None,
            "xp": game["xp"],
            "xp_per_check": game["xp_per_check"],
            "level_titles": services.LEVEL_TITLES,
        },
    }
    return render(request, "tracker/today.html", context)


@login_required
def habits_index(request):
    """Redirect to the habits page of the current month."""
    today = timezone.localdate()
    return redirect("tracker:habits", year=today.year, month=today.month)


@login_required
def habits_page(request, year, month):
    """All habits of a month as cards with %, streaks and a day strip."""
    month_obj = _month_or_404(request.user, year, month)
    context = {
        "month": month_obj,
        "label": services.month_label(year, month),
        "pager": _pager(request, "habits", year, month),
        **services.habits_overview(month_obj, timezone.localdate()),
    }
    return render(request, "tracker/habits.html", context)


@login_required
def habit_page(request, habit_id):
    """One habit: calendar you can tick, streaks, week blocks, history."""
    data = services.habit_detail(request.user, habit_id, timezone.localdate())
    data["page_data"] = {"toggle": reverse("tracker:api_toggle")}
    return render(request, "tracker/habit_detail.html", data)


@login_required
def reports_index(request):
    """Redirect to the report of the current month."""
    today = timezone.localdate()
    return redirect("tracker:report", year=today.year, month=today.month)


@login_required
def report_page(request, year, month):
    """Monthly report with comparison and trends."""
    try:
        report = services.build_report(request.user, year, month, timezone.localdate())
    except ValueError:
        raise Http404("Нет такого месяца") from None
    chart_data = {
        "trend": report["trend"],
        "weekday_labels": report["weekday_labels"],
        "weekday_percent": report["weekday_percent"],
        "per_day_done": report["stats"]["per_day_done"],
        "counted_days": report["stats"]["counted_days"],
        "habit_count": report["stats"]["habit_count"],
    }
    context = {
        **report,
        "pager": _pager(request, "report", year, month),
        "csv_url": reverse("tracker:report_csv", args=[year, month]),
        "chart_data": chart_data,
    }
    return render(request, "tracker/report.html", context)


@login_required
def report_csv(request, year, month):
    """Download the month as CSV (UTF-8 with BOM, ';' separated for Excel)."""
    month_obj = _month_or_404(request.user, year, month)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="habits-{year}-{month:02d}.csv"'
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerows(services.report_csv_rows(month_obj, timezone.localdate()))
    return response


@login_required
def month_list(request):
    """All months of the user with completion %, 12 per page (?page=N)."""
    today = timezone.localdate()
    queryset = services.month_queryset().filter(user=request.user).order_by("-year", "-month")
    paginator = Paginator(queryset, MONTHS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "months": services.month_summaries(request.user, today, page_obj.object_list),
        "page_obj": page_obj,
        "page_range": paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1),
        "current_url": reverse("tracker:index"),
    }
    return render(request, "tracker/months.html", context)


# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------

def json_api(view):
    """Require login + POST, parse a JSON object body, map errors to JSON."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Требуется вход в систему."}, status=403)
        if request.method != "POST":
            return JsonResponse({"error": "Разрешён только POST."}, status=405)
        try:
            payload = json.loads(request.body or b"{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"error": "Некорректный JSON."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"error": "Ожидается JSON-объект."}, status=400)
        try:
            return view(request, payload, *args, **kwargs)
        except Http404:
            return JsonResponse({"error": "Не найдено."}, status=404)
        except ServiceError as exc:
            return JsonResponse({"error": exc.message}, status=exc.status)

    return wrapper


def _stats(request, month_id):
    month = services.load_month(request.user, month_id)
    return month, services.compute_month_stats(month, timezone.localdate())


@json_api
def api_toggle(request, data):
    """Tick/untick a day ("done" sets it exactly), or mark it excused with "skip"."""
    today = timezone.localdate()
    check, month_id = services.toggle_check(
        request.user, data.get("habit_id"), data.get("date"), today, data.get("done"), data.get("skip")
    )
    month = services.load_month(request.user, month_id)
    stats = services.compute_month_stats(month, today)
    habit = next(h for h in month.habits.all() if h.id == check.habit_id)
    grid = services.build_month_grid(month.year, month.month)
    summary = services.habit_summary(habit, grid, stats["counted_days"])
    return JsonResponse({
        "done": check.done,
        "skipped": check.skipped,
        "stats": stats,
        "habit": services.summary_payload(summary),
    })


@json_api
def api_habit_create(request, data):
    habit = services.create_habit(
        request.user, data.get("month_id"), data.get("emoji", ""), data.get("name")
    )
    _, stats = _stats(request, habit.month_id)
    return JsonResponse({"habit": services.serialize_habit(habit), "stats": stats}, status=201)


@json_api
def api_habit_update(request, data, habit_id):
    habit = services.update_habit(request.user, habit_id, data)
    month, stats = _stats(request, habit.month_id)
    habit = next(h for h in month.habits.all() if h.id == habit.id)
    return JsonResponse({"habit": services.serialize_habit(habit), "stats": stats})


@json_api
def api_habit_delete(request, data, habit_id):
    month_id = services.delete_habit(request.user, habit_id)
    _, stats = _stats(request, month_id)
    return JsonResponse({"stats": stats})


@json_api
def api_habit_reorder(request, data):
    services.reorder_habits(request.user, data.get("month_id"), data.get("ordered_ids"))
    return JsonResponse({"ok": True})


@json_api
def api_copy_habits(request, data, month_id):
    copied = services.copy_habits_from_previous(request.user, month_id)
    month, stats = _stats(request, month_id)
    habits = [services.serialize_habit(h) for h in month.habits.all()]
    return JsonResponse({"habits": habits, "copied": copied, "stats": stats})


@json_api
def api_add_examples(request, data, month_id):
    added = services.add_example_habits(request.user, month_id)
    month, stats = _stats(request, month_id)
    habits = [services.serialize_habit(h) for h in month.habits.all()]
    return JsonResponse({"habits": habits, "added": added, "stats": stats})
