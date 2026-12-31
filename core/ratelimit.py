"""Rate limits counted in the database, so they survive restarts and are shared."""

import hashlib
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from core.models import Attempt

KEEP = timedelta(hours=24)


def client_ip(request):
    # Visitors can fake these headers. Vercel overwrites X-Real-IP, so it is read only there.
    if settings.ON_VERCEL and request.META.get("HTTP_X_REAL_IP"):
        return request.META["HTTP_X_REAL_IP"]
    return request.META.get("REMOTE_ADDR", "")


def allow(parts, limit, window):
    """Count this try and return True, or return False when the limit is used up."""
    key = hashlib.sha256(repr(parts).encode()).hexdigest()
    with transaction.atomic():
        # Requests with the same key wait for each other until this transaction ends.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [key])
        now = timezone.now()
        Attempt.objects.filter(created__lt=now - KEEP).delete()
        if Attempt.objects.filter(key=key, created__gt=now - window).count() >= limit:
            return False
        Attempt.objects.create(key=key, created=now)
    return True
