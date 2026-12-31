import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase

from tracker.models import Check, Habit, Month
from tracker.services import compute_month_stats, month_queryset


class ComputeMonthStatsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("stats", password="x12345678")
        self.month = Month.objects.create(user=self.user, year=2026, month=11)

    def load(self):
        return month_queryset().get(pk=self.month.pk)

    def test_zero_habits_is_zero_percent(self):
        stats = compute_month_stats(self.load(), dt.date(2026, 11, 15))
        self.assertEqual(stats["overall_percent"], 0)
        self.assertEqual(stats["habit_count"], 0)
        self.assertEqual(stats["per_day_done"], [0] * 30)
        self.assertEqual(stats["top5"], [])
        self.assertTrue(all(w["percent"] == 0 for w in stats["per_week_percent"]))
        self.assertTrue(all(v in (0, None) for v in stats["cumulative_series"]))

    def test_month_entirely_in_future_has_no_division_error(self):
        Habit.objects.create(month=self.month, name="A", order=0)
        stats = compute_month_stats(self.load(), dt.date(2026, 10, 20))
        self.assertEqual(stats["counted_days"], 0)
        self.assertEqual(stats["overall_percent"], 0)
        self.assertEqual(stats["per_habit_percent"][0]["percent"], 0)
        self.assertEqual(stats["cumulative_series"], [None] * 30)

    def test_future_days_are_excluded(self):
        a = Habit.objects.create(month=self.month, name="A", order=0)
        b = Habit.objects.create(month=self.month, name="B", order=1)
        for day in range(1, 6):
            Check.objects.create(habit=a, date=dt.date(2026, 11, day))
        Check.objects.create(habit=b, date=dt.date(2026, 11, 1))
        Check.objects.create(habit=b, date=dt.date(2026, 11, 2), done=False)

        stats = compute_month_stats(self.load(), dt.date(2026, 11, 5))
        self.assertEqual(stats["counted_days"], 5)
        # 6 done out of 2 habits x 5 days = 60 %, regardless of the 25 future days.
        self.assertEqual(stats["overall_percent"], 60.0)
        self.assertEqual(stats["per_habit_percent"][0]["percent"], 100.0)
        self.assertEqual(stats["per_habit_percent"][1]["percent"], 20.0)
        self.assertEqual(stats["per_day_done"][:5], [2, 1, 1, 1, 1])

        week1 = stats["per_week_percent"][0]
        self.assertEqual((week1["done"], week1["possible"]), (6, 10))
        self.assertEqual(stats["per_week_percent"][1]["percent"], 0)

        self.assertEqual(stats["cumulative_series"][0], 100.0)
        self.assertEqual(stats["cumulative_series"][4], 60.0)
        self.assertTrue(all(v is None for v in stats["cumulative_series"][5:]))

        self.assertEqual([t["name"] for t in stats["top5"]], ["A", "B"])
        self.assertEqual([t["rank"] for t in stats["top5"]], [1, 2])

    def test_past_month_counts_every_day(self):
        habit = Habit.objects.create(month=self.month, name="A", order=0)
        Check.objects.create(habit=habit, date=dt.date(2026, 11, 30))
        stats = compute_month_stats(self.load(), dt.date(2027, 1, 1))
        self.assertEqual(stats["counted_days"], 30)
        self.assertEqual(stats["overall_percent"], round(100 / 30, 1))

    def test_top5_limits_to_five(self):
        for i in range(7):
            Habit.objects.create(month=self.month, name=f"H{i}", order=i)
        stats = compute_month_stats(self.load(), dt.date(2026, 11, 3))
        self.assertEqual(len(stats["top5"]), 5)
        self.assertEqual([t["rank"] for t in stats["top5"]], [1, 2, 3, 4, 5])
