"""Read settings from the environment and refuse unsafe values."""

import os

from django.core.exceptions import ImproperlyConfigured

PLACEHOLDERS = ("change_me", "changeme", "change-me", "replace", "placeholder", "django-insecure")


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"{name} is not set. See the README.")
    if any(word in value.lower() for word in PLACEHOLDERS):
        raise ImproperlyConfigured(f"{name} still has a placeholder value.")
    return value


def secret_key():
    value = required("SECRET_KEY")
    if len(value) < 50 or len(set(value)) < 10:
        raise ImproperlyConfigured("SECRET_KEY is too weak: use 50 or more random characters.")
    return value


def database_url():
    value = required("DATABASE_URL")
    if not value.startswith(("postgres://", "postgresql://")):
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL address.")
    return value


def name_list(name):
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def allowed_hosts():
    hosts = name_list("ALLOWED_HOSTS")
    if not hosts or "*" in hosts:
        raise ImproperlyConfigured("ALLOWED_HOSTS must list your host names, without *.")
    return hosts
