from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User

PASSWORD = "tiger-lamp-river-42"


class UserTests(TestCase):
    def test_database_refuses_same_name_in_other_capitals(self):
        User.objects.create_user("Ali", PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("ALI", PASSWORD)

    def test_validation_gives_a_message_for_a_taken_name(self):
        User.objects.create_user("Ali", PASSWORD)
        with self.assertRaisesMessage(ValidationError, "That username is taken."):
            User(username="ali", password="x").full_clean()

    def test_login_ignores_capitals(self):
        user = User.objects.create_user("Ali", PASSWORD)
        self.assertEqual(authenticate(username="aLI", password=PASSWORD), user)

    def test_there_is_no_email_field(self):
        self.assertNotIn("email", [field.name for field in User._meta.get_fields()])

    def test_password_rules(self):
        for bad in ("short1", "password123", "12345678901", "x7" * 65):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                validate_password(bad)
        validate_password("x7q!" * 32)
