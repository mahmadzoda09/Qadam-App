"""Habit schedules (daily / weekdays / N per week), excused days and carrying habits over."""
import datetime as dt
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from tracker.models import Check, Habit, Month
from tracker.services import (
    WORKDAYS_MASK,
    compute_month_stats,
    compute_streaks,
    get_or_create_month,
    month_queryset,
    schedule_label,
)

# November 2026 starts on a Sunday: block 1 is days 1–7 (вс … сб).
NOV = (2026, 11)


def day(n):
    return dt.date(*NOV, n)


class ScheduleStatsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sched", password="x12345678")
        self.month = Month.objects.create(user=self.user, year=NOV[0], month=NOV[1])

    def stats(self, today):
        return compute_month_stats(month_queryset().get(pk=self.month.pk), today)

    def tick(self, habit, *days, skipped=False):
        for n in days:
            Check.objects.create(habit=habit, date=day(n), done=not skipped, skipped=skipped)

    def test_weekday_habit_counts_only_planned_days(self):
        habit = Habit.objects.create(month=self.month, name="Работа", schedule=Habit.WEEKDAYS, weekdays=WORKDAYS_MASK)
        self.tick(habit, 2, 3, 4, 5, 6)  # пн–пт of week 1
        item = self.stats(day(7))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"], item["percent"]), (5, 5, 100.0))

    def test_ticks_on_unplanned_days_do_not_count(self):
        habit = Habit.objects.create(month=self.month, name="Работа", schedule=Habit.WEEKDAYS, weekdays=WORKDAYS_MASK)
        self.tick(habit, 1)  # Sunday
        item = self.stats(day(1))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"]), (0, 0))
        self.assertEqual(self.stats(day(1))["per_day_done"][0], 1)  # still shown in the grid

    def test_weekly_habit_meets_its_target(self):
        habit = Habit.objects.create(month=self.month, name="Зал", schedule=Habit.WEEKLY, per_week=3)
        self.tick(habit, 2, 4, 6)
        stats = self.stats(day(7))
        self.assertEqual(stats["per_habit_percent"][0]["percent"], 100.0)
        self.assertEqual(stats["per_week_percent"][0]["percent"], 100.0)

    def test_weekly_habit_extra_ticks_are_capped(self):
        habit = Habit.objects.create(month=self.month, name="Зал", schedule=Habit.WEEKLY, per_week=3)
        self.tick(habit, 1, 2, 3, 4, 5)
        item = self.stats(day(7))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"]), (3, 3))

    def test_week_in_progress_is_not_a_failure_while_reachable(self):
        habit = Habit.objects.create(month=self.month, name="Зал", schedule=Habit.WEEKLY, per_week=3)
        self.tick(habit, 2)
        # Day 3: one tick, two needed, four days left: nothing missed yet.
        self.assertEqual(self.stats(day(3))["per_habit_percent"][0]["percent"], 100.0)
        # Day 6: still one tick, one day left: one tick can no longer happen.
        item = self.stats(day(6))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"]), (1, 2))

    def test_skipped_days_leave_the_percentage(self):
        habit = Habit.objects.create(month=self.month, name="Сон")
        self.tick(habit, 1, 2, 3)
        self.tick(habit, 4, 5, skipped=True)
        item = self.stats(day(5))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"], item["percent"], item["skipped"]), (3, 3, 100.0, 2))
        self.assertEqual(self.stats(day(5))["per_day_goal"][3], 0)

    def test_skipped_days_shrink_the_weekly_target(self):
        habit = Habit.objects.create(month=self.month, name="Зал", schedule=Habit.WEEKLY, per_week=3)
        self.tick(habit, 1, 2, 3, 4, skipped=True)  # 3 usable days left -> target round(9/7) = 1
        self.tick(habit, 5)
        item = self.stats(day(7))["per_habit_percent"][0]
        self.assertEqual((item["done"], item["possible"]), (1, 1))

    def test_overall_percent_uses_possible_days(self):
        daily = Habit.objects.create(month=self.month, name="A", order=0)
        weekly = Habit.objects.create(month=self.month, name="B", order=1, schedule=Habit.WEEKLY, per_week=2)
        self.tick(daily, 1, 2, 3, 4, 5, 6, 7)
        self.tick(weekly, 3, 5)
        stats = self.stats(day(7))
        self.assertEqual((stats["overall_done"], stats["overall_possible"]), (9, 9))
        self.assertEqual(stats["cumulative_series"][6], 100.0)


class StreakTests(TestCase):
    def test_neutral_days_neither_break_nor_extend(self):
        self.assertEqual(compute_streaks({1, 2, 4, 5}, 5, neutral_days={3}), (4, 4))
        self.assertEqual(compute_streaks({1, 2}, 4, neutral_days={3, 4}), (2, 2))
        self.assertEqual(compute_streaks({1, 2, 5}, 5, neutral_days={3}), (1, 2))

    def test_skip_keeps_the_streak_on_the_habit_page(self):
        user = User.objects.create_user("streak", password="x12345678")
        month = Month.objects.create(user=user, year=NOV[0], month=NOV[1])
        habit = Habit.objects.create(month=month, name="Сон")
        for n in (1, 2, 4, 5):
            Check.objects.create(habit=habit, date=day(n))
        Check.objects.create(habit=habit, date=day(3), done=False, skipped=True)
        self.client.force_login(user)
        context = self.client.get(reverse("tracker:habit_detail", args=[habit.id])).context
        self.assertEqual(context["best_streak"], 4)  # 1, 2, (skip), 4, 5
        self.assertEqual(context["skipped"], 1)


class ScheduleLabelTests(TestCase):
    def test_labels(self):
        self.assertEqual(schedule_label(Habit(schedule=Habit.DAILY)), "каждый день")
        self.assertEqual(schedule_label(Habit(schedule=Habit.WEEKLY, per_week=3)), "3× в неделю")
        self.assertEqual(schedule_label(Habit(schedule=Habit.WEEKDAYS, weekdays=WORKDAYS_MASK)), "по будням")
        self.assertEqual(schedule_label(Habit(schedule=Habit.WEEKDAYS, weekdays=0b0101010)), "пн, ср, пт")


class SkipApiTests(TestCase):
    url = reverse("tracker:api_toggle")

    def setUp(self):
        from django.utils import timezone

        self.today = timezone.localdate()
        self.user = User.objects.create_user("skipper", password="x12345678")
        self.month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)
        self.habit = Habit.objects.create(month=self.month, name="Сон")
        self.client.force_login(self.user)

    def post(self, payload):
        return self.client.post(self.url, data=json.dumps(payload), content_type="application/json")

    def test_skip_then_tick_clears_the_skip(self):
        iso = self.today.isoformat()
        body = self.post({"habit_id": self.habit.id, "date": iso, "skip": True}).json()
        self.assertEqual((body["done"], body["skipped"]), (False, True))
        self.assertEqual(body["habit"]["skipped"], 1)
        body = self.post({"habit_id": self.habit.id, "date": iso}).json()
        self.assertEqual((body["done"], body["skipped"]), (True, False))
        check = Check.objects.get(habit=self.habit, date=self.today)
        self.assertEqual((check.done, check.skipped), (True, False))

    def test_skip_can_be_planned_ahead_but_ticks_cannot(self):
        future = self.today + dt.timedelta(days=1)
        if future.month != self.today.month:
            self.skipTest("today is the last day of the month")
        iso = future.isoformat()
        self.assertEqual(self.post({"habit_id": self.habit.id, "date": iso, "skip": True}).status_code, 200)
        self.assertEqual(self.post({"habit_id": self.habit.id, "date": iso}).status_code, 400)

    def test_skip_must_be_boolean(self):
        response = self.post({"habit_id": self.habit.id, "date": self.today.isoformat(), "skip": "yes"})
        self.assertEqual(response.status_code, 400)


class ScheduleApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("editor", password="x12345678")
        self.month = Month.objects.create(user=self.user, year=NOV[0], month=NOV[1])
        self.habit = Habit.objects.create(month=self.month, name="Зал")
        self.client.force_login(self.user)

    def update(self, payload):
        url = reverse("tracker:api_habit_update", args=[self.habit.id])
        return self.client.post(url, data=json.dumps(payload), content_type="application/json")

    def test_set_weekly_schedule(self):
        response = self.update({"schedule": "weekly", "per_week": 3})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["habit"]["schedule_label"], "3× в неделю")
        self.assertIn("stats", body)

    def test_rejects_bad_schedule_values(self):
        self.assertEqual(self.update({"schedule": "monthly"}).status_code, 400)
        self.assertEqual(self.update({"weekdays": 0}).status_code, 400)
        self.assertEqual(self.update({"weekdays": 128}).status_code, 400)
        self.assertEqual(self.update({"per_week": 8}).status_code, 400)
        self.assertEqual(self.update({"per_week": True}).status_code, 400)


class CarryOverTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("carry", password="x12345678")
        self.nov = Month.objects.create(user=self.user, year=2026, month=11)
        Habit.objects.create(month=self.nov, emoji="🏋", name="Зал", order=0, schedule=Habit.WEEKLY, per_week=3)
        Habit.objects.create(month=self.nov, emoji="😴", name="Сон", order=1)
        Check.objects.create(habit=self.nov.habits.first(), date=dt.date(2026, 11, 2))

    def test_new_month_starts_with_previous_habits_and_schedules(self):
        dec = get_or_create_month(self.user, 2026, 12)
        habits = list(dec.habits.all())
        self.assertEqual([(h.name, h.order) for h in habits], [("Зал", 0), ("Сон", 1)])
        self.assertEqual((habits[0].schedule, habits[0].per_week), (Habit.WEEKLY, 3))
        self.assertFalse(Check.objects.filter(habit__month=dec).exists())

    def test_months_without_habits_are_passed_over(self):
        Month.objects.create(user=self.user, year=2026, month=12)  # opened, left empty
        jan = get_or_create_month(self.user, 2027, 1)
        self.assertEqual(jan.habits.count(), 2)

    def test_existing_empty_month_is_filled_once(self):
        # e.g. opened before this feature existed: still empty, never checked
        Month.objects.create(user=self.user, year=2026, month=12, carry_checked=False)
        dec = get_or_create_month(self.user, 2026, 12)
        self.assertEqual(dec.habits.count(), 2)
        # the user removes every habit on purpose: they must not come back
        dec.habits.all().delete()
        self.assertEqual(get_or_create_month(self.user, 2026, 12).habits.count(), 0)

    def test_checked_month_is_left_alone(self):
        Month.objects.create(user=self.user, year=2026, month=12)  # carry_checked defaults to True
        self.assertEqual(get_or_create_month(self.user, 2026, 12).habits.count(), 0)

    def test_other_users_habits_are_never_carried(self):
        other = User.objects.create_user("other", password="x12345678")
        self.assertEqual(get_or_create_month(other, 2026, 12).habits.count(), 0)
