import datetime as dt
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tracker.models import Check, Habit, Month


class TodayPageTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user("alice", password="pass12345")
        self.month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)
        self.habit = Habit.objects.create(month=self.month, emoji="🧊", name="Холодный душ", order=0)
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("tracker:today"))
        self.assertEqual(response.status_code, 302)

    def test_lists_habits_with_state_and_streak(self):
        Check.objects.create(habit=self.habit, date=self.today, done=True)
        response = self.client.get(reverse("tracker:today"))
        self.assertEqual(response.status_code, 200)
        item = response.context["items"][0]
        self.assertEqual(item["name"], "Холодный душ")
        self.assertTrue(item["done"])
        self.assertEqual(item["streak_before"], 0)
        self.assertEqual(response.context["done_count"], 1)
        self.assertEqual(len(response.context["week"]), 7)
        self.assertContains(response, 'aria-pressed="true"')

    def test_creates_current_month_when_missing(self):
        self.month.delete()
        response = self.client.get(reverse("tracker:today"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Month.objects.filter(user=self.user, year=self.today.year, month=self.today.month).exists())

    def test_past_day_within_week(self):
        day = self.today - dt.timedelta(days=3)
        response = self.client.get(reverse("tracker:today"), {"date": day.isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["day"], day)
        self.assertFalse(response.context["is_today"])

    def test_bad_or_far_dates_redirect_to_today(self):
        for value in ["nope", (self.today + dt.timedelta(days=1)).isoformat(),
                      (self.today - dt.timedelta(days=7)).isoformat()]:
            response = self.client.get(reverse("tracker:today"), {"date": value})
            self.assertRedirects(response, reverse("tracker:today"))

    def test_other_users_habits_hidden(self):
        bob = User.objects.create_user("bob", password="pass12345")
        self.client.force_login(bob)
        response = self.client.get(reverse("tracker:today"))
        self.assertEqual(response.context["items"], [])


class ToggleDoneParamTests(TestCase):
    """The offline queue replays ticks with an explicit value."""

    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user("alice", password="pass12345")
        month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)
        self.habit = Habit.objects.create(month=month, name="Чтение", order=0)
        self.client.force_login(self.user)

    def post(self, payload):
        return self.client.post(reverse("tracker:api_toggle"), data=json.dumps(payload),
                                content_type="application/json")

    def test_done_true_is_idempotent(self):
        payload = {"habit_id": self.habit.id, "date": self.today.isoformat(), "done": True}
        self.assertTrue(self.post(payload).json()["done"])
        self.assertTrue(self.post(payload).json()["done"])
        self.assertTrue(Check.objects.get(habit=self.habit, date=self.today).done)

    def test_done_false_unchecks(self):
        Check.objects.create(habit=self.habit, date=self.today, done=True)
        payload = {"habit_id": self.habit.id, "date": self.today.isoformat(), "done": False}
        self.assertFalse(self.post(payload).json()["done"])
        self.assertFalse(self.post(payload).json()["done"])

    def test_done_must_be_boolean(self):
        response = self.post({"habit_id": self.habit.id, "date": self.today.isoformat(), "done": "yes"})
        self.assertEqual(response.status_code, 400)


class PwaEndpointTests(TestCase):
    def test_manifest(self):
        response = self.client.get(reverse("manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        data = response.json()
        self.assertEqual(data["start_url"], reverse("tracker:today"))
        self.assertEqual(data["display"], "standalone")
        self.assertIn("maskable", [icon["purpose"] for icon in data["icons"]])

    def test_service_worker_served_from_root(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/javascript")
        self.assertIn("no-cache", response["Cache-Control"])
        self.assertContains(response, "/static/css/app.css")
        self.assertContains(response, reverse("offline"))

    def test_offline_page_is_public(self):
        response = self.client.get(reverse("offline"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Нет подключения")

    def test_pages_link_manifest(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, reverse("manifest"))
        self.assertContains(response, "apple-touch-icon")


class GameLayerTests(TestCase):
    """Style B: colours, levels and badges computed from existing checks."""

    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user("alice", password="pass12345")
        self.month = Month.objects.create(user=self.user, year=self.today.year, month=self.today.month)

    def test_level_thresholds(self):
        from tracker.services import level_for_xp
        self.assertEqual(level_for_xp(0), (1, 0, 100))
        self.assertEqual(level_for_xp(99), (1, 99, 100))
        self.assertEqual(level_for_xp(100), (2, 0, 150))
        self.assertEqual(level_for_xp(260), (3, 10, 200))

    def test_color_is_stable_by_name(self):
        from tracker.services import HABIT_COLORS, habit_color
        self.assertIn(habit_color("Чтение"), HABIT_COLORS)
        self.assertEqual(habit_color("Чтение"), habit_color("  чтение "))

    def test_profile_counts_checks_and_perfect_day(self):
        from tracker.services import game_profile
        habit = Habit.objects.create(month=self.month, name="Чтение", order=0)
        Check.objects.create(habit=habit, date=self.today, done=True)
        profile = game_profile(self.user, self.today)
        self.assertEqual(profile["xp"], 10)
        earned = {b["title"] for b in profile["badges"] if b["earned"]}
        self.assertIn("Первая отметка", earned)
        self.assertIn("Идеальный день", earned)
        self.assertNotIn("Неделя подряд", earned)

    def test_profile_ignores_other_users(self):
        from tracker.services import game_profile
        bob = User.objects.create_user("bob", password="pass12345")
        other = Month.objects.create(user=bob, year=self.today.year, month=self.today.month)
        habit = Habit.objects.create(month=other, name="Бег", order=0)
        Check.objects.create(habit=habit, date=self.today, done=True)
        self.assertEqual(game_profile(self.user, self.today)["xp"], 0)

    def test_greeting_by_hour(self):
        from tracker.services import greeting
        self.assertEqual(greeting(7), "Доброе утро")
        self.assertEqual(greeting(13), "Добрый день")
        self.assertEqual(greeting(20), "Добрый вечер")
        self.assertEqual(greeting(2), "Доброй ночи")
