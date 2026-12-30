"""Start Django in a fresh process to check what the settings accept."""

import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

GOOD = {
    "DJANGO_SETTINGS_MODULE": "config.settings",
    "SECRET_KEY": "k7#Qm2!vXz9@Lp4$Rt8&Wn3*Hs6^Bd1%Fg5+Jc0=Ye-Ua_Io?Tb",
    "DATABASE_URL": "postgresql://voting:s3cretpw@localhost:5432/voting",
    "ALLOWED_HOSTS": "example.com",
    "CSRF_TRUSTED_ORIGINS": "",
    "DEBUG": "",
}

PRINT = (
    "from django.conf import settings as s; "
    "print(s.TESTING, s.DEBUG, s.SECURE_SSL_REDIRECT, s.SESSION_COOKIE_SECURE, "
    "s.CSRF_COOKIE_SECURE, s.SECURE_HSTS_SECONDS)"
)


def load(argv=("manage.py", "runserver"), **changes):
    code = f"import sys; sys.argv = {list(argv)!r}; {PRINT}"
    # An empty value counts as missing, so a local .env file cannot fill it in.
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=settings.BASE_DIR,
        env={**os.environ, **GOOD, **changes},
        capture_output=True,
        text=True,
    )


class SettingsTests(SimpleTestCase):
    def assert_refused(self, name, value):
        result = load(**{name: value})
        self.assertNotEqual(result.returncode, 0, f"{name}={value!r} was accepted")
        self.assertIn(f"ImproperlyConfigured: {name}", result.stderr)

    def test_server_errors_are_logged_without_debug(self):
        code = (
            "import django, logging; django.setup(); "
            "logging.getLogger('django.request').error('error-marker')"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=settings.BASE_DIR,
            env={**os.environ, **GOOD},
            capture_output=True,
            text=True,
        )
        self.assertIn("error-marker", result.stderr)

    def test_safe_by_default(self):
        result = load()
        self.assertEqual(
            result.stdout.split(), ["False", "False", "True", "True", "True", "31536000"]
        )

    def test_missing_values_are_refused(self):
        for name in ("SECRET_KEY", "DATABASE_URL", "ALLOWED_HOSTS"):
            with self.subTest(name=name):
                self.assert_refused(name, "")
        for name in ("SECRET_KEY", "DATABASE_URL"):
            with self.subTest(name=name):
                self.assertIn(f"{name} is not set", load(**{name: ""}).stderr)

    def test_weak_secret_keys_are_refused(self):
        for value in ("short-key", "a" * 60, "CHANGE_ME" + GOOD["SECRET_KEY"]):
            with self.subTest(value=value):
                self.assert_refused("SECRET_KEY", value)

    def test_other_databases_and_placeholders_are_refused(self):
        self.assert_refused("DATABASE_URL", "sqlite:///db.sqlite3")
        self.assert_refused("DATABASE_URL", "postgresql://voting:CHANGE_ME@localhost/voting")

    def test_any_host_is_refused(self):
        self.assert_refused("ALLOWED_HOSTS", "*")

    def test_debug_needs_the_exact_word(self):
        for value in ("true", "1", "False", "yes"):
            with self.subTest(value=value):
                self.assertEqual(load(DEBUG=value).stdout.split()[1], "False")

    def test_the_word_test_elsewhere_does_not_start_test_mode(self):
        result = load(argv=("manage.py", "createsuperuser", "--username", "test"))
        self.assertEqual(result.stdout.split()[:3], ["False", "False", "True"])
