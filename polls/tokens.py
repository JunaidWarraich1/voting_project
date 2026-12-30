"""A signed cookie that marks one anonymous voter for one poll."""

import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing

SALT = "polls.anonymous-voter"
MAX_AGE = timedelta(days=365)


def cookie_name(poll):
    return f"voter_{poll.pk}"


def read(request, poll):
    """Return the voter id from a valid cookie for this poll, else None."""
    try:
        data = signing.loads(request.COOKIES.get(cookie_name(poll), ""), salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return None
    return data["v"] if data.get("p") == poll.pk else None


def issue(response, poll):
    value = signing.dumps({"p": poll.pk, "v": secrets.token_hex(16)}, salt=SALT)
    response.set_cookie(
        cookie_name(poll),
        value,
        max_age=MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=not settings.DEBUG,
    )
