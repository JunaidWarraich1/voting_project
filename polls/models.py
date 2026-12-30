import secrets

from autoslug import AutoSlugField
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


def slug_source(poll):
    """Readable part (empty for Urdu or "!!!") plus a random ending nobody can guess."""
    words = slugify(poll.title)[:60].strip("-")
    ending = secrets.token_hex(6)
    return f"{words}-{ending}" if words else ending


class Poll(models.Model):
    class Type(models.TextChoices):
        SINGLE = "single", "Pick one"
        MULTIPLE = "multiple", "Pick several"
        RANKED = "ranked", "Rank all"

    class Mode(models.TextChoices):
        ANONYMOUS = "anonymous", "Anyone with the link"
        AUTHENTICATED = "authenticated", "Logged-in users only"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    slug = AutoSlugField(populate_from=slug_source, unique=True, max_length=80, editable=False)
    type = models.CharField(max_length=10, choices=Type.choices)
    voting_mode = models.CharField(max_length=15, choices=Mode.choices)
    max_picks = models.PositiveSmallIntegerField(default=1)
    closes_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    frozen_results = models.JSONField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    @property
    def is_closed(self):
        return self.closed_at is not None or timezone.now() >= self.closes_at


class Option(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=100)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["poll", "text"], name="option_once")]


class Ballot(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="ballots")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    voter_key = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "voter_key"], name="one_ballot")]


class BallotChoice(models.Model):
    ballot = models.ForeignKey(Ballot, on_delete=models.CASCADE, related_name="choices")
    option = models.ForeignKey(Option, on_delete=models.CASCADE)
    rank = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ballot", "option"], name="choice_once"),
            models.UniqueConstraint(fields=["ballot", "rank"], name="rank_once"),
        ]
