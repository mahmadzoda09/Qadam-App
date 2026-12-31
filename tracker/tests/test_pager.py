"""Month switcher on the tracker/habits/report pages, month jump and the paginated month list."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tracker.models import Habit, Month
from tracker.services import PAGER_RADIUS, adjacent_month, month_pager


class MonthPagerServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pager", password="x12345678")
        self.today = timezone.localdate()

    def test_window_around_the_open_month(self):
        items = month_pager(self.user, 2026, 1, self.today)
        self.assertEqual(len(items), 2 * PAGER_RADIUS + 1)
        self.assertEqual([(i["year"], i["month"]) for i in items[:4]], [(2025, 10), (2025, 11), (2025, 12), (2026, 1)])
        self.assertEqual([i["dist"] for i in items], [3, 2, 1, 0, 1, 2, 3])
        self.assertTrue(items[PAGER_RADIUS]["current"])
        self.assertEqual(items[PAGER_RADIUS]["short"], "Янв")

    def test_marks_months_that_have_habits(self):
        with_habits = Month.objects.create(user=self.user, year=2025, month=12)
        Habit.objects.create(month=with_habits, name="A")
        Month.objects.create(user=self.user, year=2026, month=2)  # exists but empty
        other = User.objects.create_user("other", password="x12345678")
        Habit.objects.create(month=Month.objects.create(user=other, year=2026, month=3), name="B")
        flags = {(i["year"], i["month"]): i["has_habits"] for i in month_pager(self.user, 2026, 1, self.today)}
        self.assertTrue(flags[(2025, 12)])
        self.assertFalse(flags[(2026, 2)])
        self.assertFalse(flags[(2026, 3)])  # another user's habits

    def test_one_query(self):
        with self.assertNumQueries(1):
            month_pager(self.user, 2026, 1, self.today)


class MonthPagerPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pages", password="x12345678")
        self.today = timezone.localdate()
        self.client.force_login(self.user)

    def test_switcher_on_all_month_pages(self):
        y, m = adjacent_month(self.today.year, self.today.month, -2)
        for name in ("tracker:month_detail", "tracker:habits", "tracker:report"):
            response = self.client.get(reverse(name, args=[y, m]))
            self.assertEqual(response.status_code, 200)
            pager = response.context["pager"]
            prev_y, prev_m = adjacent_month(y, m, -1)
            self.assertEqual(pager["prev_url"], reverse(name, args=[prev_y, prev_m]))
            self.assertEqual(pager["today_url"], reverse(name, args=[self.today.year, self.today.month]))
            self.assertContains(response, 'aria-current="page"')
            self.assertContains(response, 'aria-label="Предыдущий месяц"')

    def test_no_today_button_on_the_current_month(self):
        response = self.client.get(reverse("tracker:month_detail", args=[self.today.year, self.today.month]))
        self.assertIsNone(response.context["pager"]["today_url"])

    def test_jump_opens_the_picked_month_on_the_same_page(self):
        url = reverse("tracker:month_jump")
        self.assertRedirects(self.client.get(url, {"to": "2025-03", "page": "report"}),
                             reverse("tracker:report", args=[2025, 3]))
        self.assertRedirects(self.client.get(url, {"to": "2025-03", "page": "habits"}),
                             reverse("tracker:habits", args=[2025, 3]))

    def test_jump_with_bad_input_goes_to_the_current_month(self):
        url = reverse("tracker:month_jump")
        for bad in ("", "2025", "2025-13", "abc-01", "2025-03-01"):
            response = self.client.get(url, {"to": bad})
            self.assertRedirects(response, reverse("tracker:index"), fetch_redirect_response=False)
        # unknown page names fall back to the tracker
        self.assertRedirects(self.client.get(url, {"to": "2025-03", "page": "admin"}),
                             reverse("tracker:month_detail", args=[2025, 3]))


class MonthListPaginationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("lister", password="x12345678")
        for i in range(30):
            y, m = adjacent_month(2024, 1, i)
            Month.objects.create(user=self.user, year=y, month=m)
        self.client.force_login(self.user)

    def test_twelve_months_per_page_newest_first(self):
        response = self.client.get(reverse("tracker:month_list"))
        months = response.context["months"]
        self.assertEqual(len(months), 12)
        self.assertEqual((months[0]["month"].year, months[0]["month"].month), (2026, 6))
        self.assertContains(response, 'aria-label="Следующая страница"')

    def test_last_page_and_out_of_range(self):
        last = self.client.get(reverse("tracker:month_list"), {"page": 3})
        self.assertEqual(len(last.context["months"]), 6)
        self.assertEqual(self.client.get(reverse("tracker:month_list"), {"page": 99}).context["page_obj"].number, 3)
        self.assertEqual(self.client.get(reverse("tracker:month_list"), {"page": "x"}).context["page_obj"].number, 1)

    def test_no_pagination_for_a_short_list(self):
        Month.objects.filter(user=self.user).exclude(year=2024, month__lte=3).delete()
        response = self.client.get(reverse("tracker:month_list"))
        self.assertNotContains(response, 'class="pagination"')
