from django.db import models


class Attempt(models.Model):
    """One counted try, used for rate limits. The key is a hash, not a name or address."""

    key = models.CharField(max_length=64)
    created = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["key", "created"]), models.Index(fields=["created"])]
