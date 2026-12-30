import threading
import time
from datetime import timedelta
from unittest import mock

from django.db import connections
from django.db.models import QuerySet
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from core.models import Attempt
from core.ratelimit import allow

PASSWORD = "tiger-lamp-river-42"
SIGNUP = {"username": "Ali", "password1": PASSWORD, "password2": PASSWORD}


def post(client, url, data, **extra):
    return client.post(url, data, headers={"host": "localhost"}, **extra)


class SignUpTests(TestCase):
    def test_sign_up_logs_in(self):
        response = post(self.client, "/accounts/signup/", SIGNUP)
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.get().pk)

    def test_taken_name_keeps_what_was_typed(self):
        User.objects.create_user("ali", PASSWORD)
        response = post(self.client, "/accounts/signup/", SIGNUP)
        self.assertContains(response, "That username is taken.")
        self.assertContains(response, 'value="Ali"')
        self.assertEqual(User.objects.count(), 1)

    def test_weak_password_is_refused(self):
        data = {"username": "Ali", "password1": "password123", "password2": "password123"}
        post(self.client, "/accounts/signup/", data)
        self.assertEqual(User.objects.count(), 0)

    def test_extra_fields_cannot_make_an_admin(self):
        post(self.client, "/accounts/signup/", {**SIGNUP, "is_staff": "on", "is_superuser": "on"})
        user = User.objects.get()
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_sixth_sign_up_is_refused_and_keeps_the_name(self):
        for number in range(5):
            post(Client(), "/accounts/signup/", {**SIGNUP, "username": f"user{number}"})
        response = post(self.client, "/accounts/signup/", SIGNUP)
        self.assertContains(response, 'value="Ali"', status_code=429)
        self.assertEqual(User.objects.count(), 5)

    def test_hostile_username_is_refused(self):
        for name in ("<script>", "a\x00b", "x" * 151):
            with self.subTest(name=name[:10]):
                response = post(self.client, "/accounts/signup/", {**SIGNUP, "username": name})
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "<script>")
        self.assertEqual(User.objects.count(), 0)


class LoginTests(TestCase):
    def setUp(self):
        User.objects.create_user("Ali", PASSWORD)

    def login(self, username="Ali", password=PASSWORD, client=None, **extra):
        data = {"username": username, "password": password, **extra.pop("data", {})}
        return post(client or self.client, "/accounts/login/", data, **extra)

    def test_login(self):
        self.assertRedirects(self.login(), "/", fetch_redirect_response=False)

    def test_next_to_another_site_is_ignored(self):
        response = self.login(data={"next": "https://evil.example/"})
        self.assertEqual(response.headers["Location"], "/")

    def test_sixth_try_is_refused_even_with_the_right_password(self):
        for name in ("Ali", "ali", "ALI", " Ali ", "aLi"):
            self.login(username=name, password="wrong")
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_faked_forwarded_address_does_not_reset_the_limit(self):
        for number in range(5):
            self.client.post(
                "/accounts/login/",
                {"username": "Ali", "password": "wrong"},
                headers={"host": "localhost", "x-forwarded-for": f"10.0.0.{number}"},
            )
        self.assertEqual(self.login().status_code, 429)

    def test_one_address_cannot_try_many_names_forever(self):
        for number in range(30):
            self.login(username=f"name{number}", password="wrong")
        self.assertEqual(self.login().status_code, 429)

    def test_another_address_is_not_blocked(self):
        for _ in range(5):
            self.login(password="wrong")
        data = {"username": "Ali", "password": PASSWORD}
        response = post(Client(REMOTE_ADDR="10.9.9.9"), "/accounts/login/", data)
        self.assertEqual(response.status_code, 302)

    def test_logout_needs_post(self):
        self.login()
        response = self.client.get("/accounts/logout/", headers={"host": "localhost"})
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)
        post(self.client, "/accounts/logout/", {})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_csrf_token_is_required(self):
        client = Client(enforce_csrf_checks=True)
        for url in ("/accounts/login/", "/accounts/signup/", "/accounts/logout/"):
            with self.subTest(url=url):
                self.assertEqual(post(client, url, SIGNUP).status_code, 403)


class RateLimitRecordTests(TestCase):
    def test_old_records_are_deleted(self):
        Attempt.objects.create(key="old", created=timezone.now() - timedelta(hours=25))
        allow(("x",), 5, timedelta(hours=1))
        self.assertFalse(Attempt.objects.filter(key="old").exists())

    def test_tries_outside_the_window_do_not_count(self):
        allow(("x",), 1, timedelta(hours=1))
        Attempt.objects.update(created=timezone.now() - timedelta(hours=2))
        self.assertTrue(allow(("x",), 1, timedelta(hours=1)))


def together(number, work):
    """Run work(i) in several threads that all start at the same moment."""
    barrier = threading.Barrier(number)
    results = [None] * number

    def run(i):
        try:
            barrier.wait(timeout=10)
            results[i] = work(i)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(number)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


class SimultaneousTests(TransactionTestCase):
    def test_limit_holds_when_tries_arrive_together(self):
        create = QuerySet.create

        def slow_create(queryset, **values):
            time.sleep(0.1)  # widen the gap between counting and saving
            return create(queryset, **values)

        with mock.patch.object(QuerySet, "create", slow_create):
            results = together(20, lambda i: allow(("race",), 5, timedelta(hours=1)))
        self.assertEqual(results.count(True), 5)
        self.assertEqual(results.count(False), 15)

    def test_two_sign_ups_with_one_name_at_once(self):
        both_checked = threading.Barrier(2)
        original = User.save

        def slow_save(user, *args, **kwargs):
            if user.pk is None:  # both forms have passed their checks
                both_checked.wait(timeout=10)
            return original(user, *args, **kwargs)

        User.save = slow_save
        self.addCleanup(setattr, User, "save", original)
        names = ("Ali", "ALI")
        results = together(
            2,
            lambda i: post(Client(), "/accounts/signup/", {**SIGNUP, "username": names[i]}),
        )
        self.assertEqual(sorted(r.status_code for r in results), [200, 302])
        self.assertEqual(User.objects.count(), 1)
