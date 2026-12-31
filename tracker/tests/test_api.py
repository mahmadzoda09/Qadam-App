import datetime as dt
import json

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from tracker.models import Check, Habit, Month
from tracker.services import EXAMPLE_HABITS, adjacent_month


class ApiTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user("alice", password="pass12345")
        self.other = User.objects.create_user("bob", password="pass12345")
        self.month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)
        self.habit = Habit.objects.create(month=self.month, emoji="🧊", name="Холодный душ", order=0)
        self.client.force_login(self.user)

    def post(self, url, payload=None):
        return self.client.post(url, data=json.dumps(payload or {}), content_type="application/json")


class ToggleApiTests(ApiTestCase):
    url = reverse("tracker:api_toggle")

    def test_toggle_creates_then_unchecks(self):
        iso = self.today.isoformat()
        response = self.post(self.url, {"habit_id": self.habit.id, "date": iso})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["done"])
        self.assertEqual(body["stats"]["per_day_done"][self.today.day - 1], 1)
        self.assertTrue(Check.objects.get(habit=self.habit, date=self.today).done)

        response = self.post(self.url, {"habit_id": self.habit.id, "date": iso})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["done"])
        self.assertFalse(Check.objects.get(habit=self.habit, date=self.today).done)
        self.assertEqual(response.json()["stats"]["overall_percent"], 0)

    def test_future_date_is_rejected(self):
        next_year, next_month = adjacent_month(self.today.year, self.today.month, 1)
        future_month = Month.objects.create(user=self.user, year=next_year, month=next_month)
        future_habit = Habit.objects.create(month=future_month, name="Будущее", order=0)
        response = self.post(self.url, {
            "habit_id": future_habit.id,
            "date": dt.date(next_year, next_month, 1).isoformat(),
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        self.assertFalse(Check.objects.exists())

    def test_date_outside_habit_month_is_rejected(self):
        prev_year, prev_month = adjacent_month(self.today.year, self.today.month, -1)
        response = self.post(self.url, {
            "habit_id": self.habit.id,
            "date": dt.date(prev_year, prev_month, 1).isoformat(),
        })
        self.assertEqual(response.status_code, 400)

    def test_other_users_habit_is_404(self):
        foreign_month = Month.objects.create(user=self.other, year=self.today.year, month=self.today.month)
        foreign = Habit.objects.create(month=foreign_month, name="Чужая", order=0)
        response = self.post(self.url, {"habit_id": foreign.id, "date": self.today.isoformat()})
        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.json())
        self.assertFalse(Check.objects.exists())

    def test_bad_payload_is_400(self):
        self.assertEqual(self.post(self.url, {"habit_id": "x", "date": "2026-01-01"}).status_code, 400)
        self.assertEqual(self.post(self.url, {"habit_id": self.habit.id, "date": "nope"}).status_code, 400)
        response = self.client.post(self.url, data="{broken", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_anonymous_is_rejected(self):
        self.client.logout()
        response = self.post(self.url, {"habit_id": self.habit.id, "date": self.today.isoformat()})
        self.assertEqual(response.status_code, 403)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            self.url,
            data=json.dumps({"habit_id": self.habit.id, "date": self.today.isoformat()}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("error", response.json())


class HabitApiTests(ApiTestCase):
    def test_create_validates_name(self):
        url = reverse("tracker:api_habit_create")
        self.assertEqual(self.post(url, {"month_id": self.month.id, "name": "  "}).status_code, 400)
        self.assertEqual(self.post(url, {"month_id": self.month.id, "name": "x" * 121}).status_code, 400)
        response = self.post(url, {"month_id": self.month.id, "emoji": "😴", "name": "8 часов сна"})
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["habit"]["name"], "8 часов сна")
        self.assertEqual(body["habit"]["order"], 1)
        self.assertEqual(body["stats"]["habit_count"], 2)

    def test_create_in_foreign_month_is_404(self):
        foreign_month = Month.objects.create(user=self.other, year=2020, month=1)
        response = self.post(reverse("tracker:api_habit_create"), {"month_id": foreign_month.id, "name": "x"})
        self.assertEqual(response.status_code, 404)

    def test_update_and_delete(self):
        url = reverse("tracker:api_habit_update", args=[self.habit.id])
        response = self.post(url, {"name": "Ледяной душ"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["habit"]["name"], "Ледяной душ")
        self.assertEqual(response.json()["habit"]["emoji"], "🧊")
        self.assertEqual(self.post(url, {"name": ""}).status_code, 400)

        response = self.post(reverse("tracker:api_habit_delete", args=[self.habit.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["stats"]["habit_count"], 0)
        self.assertFalse(Habit.objects.filter(pk=self.habit.id).exists())

    def test_foreign_habit_update_is_404(self):
        foreign_month = Month.objects.create(user=self.other, year=2020, month=1)
        foreign = Habit.objects.create(month=foreign_month, name="Чужая", order=0)
        url = reverse("tracker:api_habit_update", args=[foreign.id])
        self.assertEqual(self.post(url, {"name": "hack"}).status_code, 404)
        url = reverse("tracker:api_habit_delete", args=[foreign.id])
        self.assertEqual(self.post(url).status_code, 404)

    def test_reorder(self):
        second = Habit.objects.create(month=self.month, name="B", order=1)
        url = reverse("tracker:api_habit_reorder")
        response = self.post(url, {"month_id": self.month.id, "ordered_ids": [second.id, self.habit.id]})
        self.assertEqual(response.json(), {"ok": True})
        self.assertEqual(list(self.month.habits.values_list("id", flat=True)), [second.id, self.habit.id])
        bad = self.post(url, {"month_id": self.month.id, "ordered_ids": [second.id]})
        self.assertEqual(bad.status_code, 400)

    def test_add_examples(self):
        url = reverse("tracker:api_add_examples", args=[self.month.id])
        response = self.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["added"], len(EXAMPLE_HABITS))
        self.assertEqual(len(response.json()["habits"]), len(EXAMPLE_HABITS) + 1)
        self.assertEqual(self.post(url).json()["added"], 0)


class CopyHabitsTests(ApiTestCase):
    def test_copy_copies_names_emoji_order_but_not_checks(self):
        next_year, next_month = adjacent_month(self.today.year, self.today.month, 1)
        target = Month.objects.create(user=self.user, year=next_year, month=next_month)
        Habit.objects.create(month=self.month, emoji="😴", name="Сон", order=1)
        Habit.objects.create(month=self.month, emoji="📝", name="Мысль дня", order=2)
        Check.objects.create(habit=self.habit, date=self.today)

        response = self.post(reverse("tracker:api_copy_habits", args=[target.id]))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["copied"], 3)

        source = list(self.month.habits.values_list("emoji", "name", "order"))
        copied = list(target.habits.values_list("emoji", "name", "order"))
        self.assertEqual(copied, source)
        self.assertFalse(Check.objects.filter(habit__month=target).exists())
        self.assertTrue(all(h["checks"] == [] for h in body["habits"]))
        self.assertEqual(body["stats"]["overall_percent"], 0)

    def test_copy_without_previous_month_is_400(self):
        response = self.post(reverse("tracker:api_copy_habits", args=[self.month.id]))
        self.assertEqual(response.status_code, 400)

    def test_copy_into_foreign_month_is_404(self):
        foreign = Month.objects.create(user=self.other, year=2030, month=1)
        response = self.post(reverse("tracker:api_copy_habits", args=[foreign.id]))
        self.assertEqual(response.status_code, 404)


class PageTests(ApiTestCase):
    def test_index_redirects_to_current_month(self):
        response = self.client.get(reverse("tracker:index"))
        self.assertRedirects(
            response, reverse("tracker:month_detail", args=[self.today.year, self.today.month])
        )

    def test_month_page_creates_missing_month(self):
        response = self.client.get(reverse("tracker:month_detail", args=[2031, 2]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Month.objects.filter(user=self.user, year=2031, month=2).exists())
        self.assertContains(response, "Февраль 2031")

    def test_invalid_month_is_404(self):
        self.assertEqual(self.client.get("/month/2026/13/").status_code, 404)

    def test_month_page_uses_at_most_six_queries(self):
        for i in range(5):
            habit = Habit.objects.create(month=self.month, name=f"H{i}", order=i + 1)
            Check.objects.create(habit=habit, date=self.today.replace(day=1))
        url = reverse("tracker:month_detail", args=[self.today.year, self.today.month])
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        # Constant, whatever the number of habits: 5 for the page + 1 for the month switcher.
        self.assertLessEqual(len(ctx.captured_queries), 6)
        self.assertContains(response, 'id="page-data"')

    def test_months_list(self):
        Month.objects.create(user=self.other, year=2020, month=5)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(reverse("tracker:month_list"))
        self.assertEqual(response.status_code, 200)
        # Constant, whatever the number of months: 5 for the page + 1 COUNT for pagination.
        self.assertLessEqual(len(ctx.captured_queries), 6)
        self.assertEqual(len(response.context["months"]), 1)

    def test_pages_require_login(self):
        self.client.logout()
        response = self.client.get(reverse("tracker:month_list"))
        self.assertEqual(response.status_code, 302)
