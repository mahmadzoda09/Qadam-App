from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class AccountsTests(TestCase):
    def test_register_logs_in_and_redirects(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newbie",
                "password1": "Sup3r-secret-pass",
                "password2": "Sup3r-secret-pass",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="newbie").exists())
        self.assertEqual(self.client.get(reverse("tracker:index")).status_code, 302)

    def test_login_page_renders(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Войти")

    def test_logout_requires_post_and_logs_out(self):
        User.objects.create_user("u", password="pass12345")
        self.client.login(username="u", password="pass12345")
        response = self.client.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse("tracker:month_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
