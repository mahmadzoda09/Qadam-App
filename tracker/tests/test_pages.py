import datetime as dt

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from tracker.models import Check, Habit, Month
from tracker.services import adjacent_month, build_report, compute_streaks


class StreakTests(SimpleTestCase):
    def test_streaks(self):
        self.assertEqual(compute_streaks(set(), 0), (0, 0))
        self.assertEqual(compute_streaks({1, 2, 3, 5, 6}, 6), (2, 3))
        # Today (7) not ticked yet: current streak continues from yesterday.
        self.assertEqual(compute_streaks({5, 6}, 7), (2, 2))
        # Missed yesterday: current streak is broken.
        self.assertEqual(compute_streaks({1, 2, 3}, 5), (0, 3))
        # Future ticks beyond counted days are ignored.
        self.assertEqual(compute_streaks({1, 9}, 3), (0, 1))


class HabitAndReportPagesTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user("alice", password="pass12345")
        self.other = User.objects.create_user("bob", password="pass12345")
        self.month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)
        self.habit = Habit.objects.create(
            month=self.month, emoji="🧊", name="Очень длинное название привычки " * 3, order=0
        )
        Check.objects.create(habit=self.habit, date=self.today)
        self.client.force_login(self.user)

    def test_habits_index_redirects(self):
        response = self.client.get(reverse("tracker:habits_index"))
        self.assertRedirects(response, reverse("tracker:habits", args=[self.today.year, self.today.month]))

    def test_habits_page_shows_full_name(self):
        response = self.client.get(reverse("tracker:habits", args=[self.today.year, self.today.month]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.habit.name)
        self.assertEqual(response.context["cards"][0]["percent"], round(100 / self.today.day, 1))

    def test_habit_detail(self):
        response = self.client.get(reverse("tracker:habit_detail", args=[self.habit.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["done"], 1)
        self.assertEqual(response.context["current_streak"], 1)
        self.assertEqual(len(response.context["history"]), 1)
        self.assertContains(response, 'type="checkbox"')

    def test_habit_detail_of_other_user_is_404(self):
        foreign_month = Month.objects.create(user=self.other, year=2020, month=1)
        foreign = Habit.objects.create(month=foreign_month, name="Чужая", order=0)
        response = self.client.get(reverse("tracker:habit_detail", args=[foreign.id]))
        self.assertEqual(response.status_code, 404)

    def test_report_page_and_comparison(self):
        prev_y, prev_m = adjacent_month(self.today.year, self.today.month, -1)
        prev = Month.objects.create(user=self.user, year=prev_y, month=prev_m)
        prev_habit = Habit.objects.create(month=prev, emoji="🧊", name=self.habit.name, order=0)
        Check.objects.create(habit=prev_habit, date=dt.date(prev_y, prev_m, 1))

        response = self.client.get(reverse("tracker:report", args=[self.today.year, self.today.month]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Отчёт")
        report = build_report(self.user, self.today.year, self.today.month, self.today)
        self.assertEqual(len(report["trend"]), 6)
        self.assertIsNotNone(report["prev_percent"])
        self.assertIsNotNone(report["delta"])
        history = report["habits"][0]["history"]
        self.assertEqual(len(history), 6)
        self.assertIsNotNone(history[-2])
        self.assertEqual(sum(report["weekday_percent"]) > 0, True)

    def test_report_for_empty_month(self):
        # A month before any habits: nothing to carry over, so it stays empty.
        response = self.client.get(reverse("tracker:report", args=[2020, 1]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "отчёт пока пуст")

    def test_report_csv(self):
        url = reverse("tracker:report_csv", args=[self.today.year, self.today.month])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        text = response.content.decode("utf-8-sig")
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("Привычка", lines[0])
        self.assertIn(self.habit.name.strip(), lines[1])

    def test_invalid_report_month_is_404(self):
        self.assertEqual(self.client.get("/reports/2026/13/").status_code, 404)
