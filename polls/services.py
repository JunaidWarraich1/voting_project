"""Every change locks the poll row first, so votes, edits and closing happen one at a time."""

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from polls.models import Ballot, BallotChoice, Option, Poll


class VoteError(Exception):
    pass


def locked(poll_id):
    # The poll may have been deleted a moment ago: answer 404, not a server error.
    return get_object_or_404(Poll.objects.select_for_update(), pk=poll_id)


def _save_options(poll, texts):
    Option.objects.bulk_create(
        Option(poll=poll, text=text, position=number) for number, text in enumerate(texts)
    )


@transaction.atomic
def create_poll(owner, data):
    fields = {k: data[k] for k in ("title", "type", "voting_mode", "max_picks", "closes_at")}
    poll = Poll.objects.create(owner=owner, **fields)
    _save_options(poll, data["options"])
    return poll


@transaction.atomic
def update_poll(poll_id, data):
    """Return False when the poll is closed. After a vote only the title may change."""
    poll = locked(poll_id)
    if poll.is_closed:
        return False
    poll.title = data["title"]
    if not poll.ballots.exists():
        for name in ("type", "voting_mode", "max_picks", "closes_at"):
            setattr(poll, name, data[name])
        poll.options.all().delete()
        _save_options(poll, data["options"])
    poll.save()
    return True


def _number(value):
    if not (value.isascii() and value.isdigit() and len(value) <= 18):
        raise VoteError("That vote is not valid.")
    return int(value)


def read_choices(poll, post):
    """Return a list of (option id, rank) or raise VoteError."""
    valid = {option.pk for option in poll.options.all()}
    if poll.type == Poll.Type.RANKED:
        picks = [
            (_number(name[5:]), _number(value))
            for name, value in post.items()
            if name.startswith("rank_") and value
        ]
        ranks = sorted(rank for _, rank in picks)
        if {pk for pk, _ in picks} != valid or ranks != list(range(1, len(valid) + 1)):
            raise VoteError("Give every option a different rank.")
        return picks
    chosen = [_number(value) for value in post.getlist("choice")]
    if len(set(chosen)) != len(chosen) or not set(chosen) <= valid:
        raise VoteError("That vote is not valid.")
    most = 1 if poll.type == Poll.Type.SINGLE else poll.max_picks
    if not 1 <= len(chosen) <= most:
        raise VoteError(f"Pick {'one option' if most == 1 else f'1 to {most} options'}.")
    return [(pk, None) for pk in chosen]


def cast_vote(poll_id, voter_key, user, post):
    try:
        with transaction.atomic():
            poll = locked(poll_id)
            if poll.is_closed:
                raise VoteError("This poll is closed.")
            if poll.voting_mode == Poll.Mode.ANONYMOUS:
                user = None
            elif user is None:
                raise VoteError("Log in to vote.")
            picks = read_choices(poll, post)
            # The one_ballot constraint refuses a second vote.
            ballot = Ballot.objects.create(poll=poll, user=user, voter_key=voter_key)
            BallotChoice.objects.bulk_create(
                BallotChoice(ballot=ballot, option_id=pk, rank=rank) for pk, rank in picks
            )
    except IntegrityError:
        raise VoteError("You have already voted.") from None


def count(poll):
    options = list(poll.options.all())
    voters = poll.ballots.count()
    scores = {option.pk: 0 for option in options}
    ranked = poll.type == Poll.Type.RANKED
    for pk, rank in BallotChoice.objects.filter(ballot__poll=poll).values_list("option", "rank"):
        # Borda count: with N options, 1st place gets N points and last place gets 1.
        scores[pk] += len(options) - rank + 1 if ranked else 1
    most = voters * len(options) if ranked else voters
    totals = list(scores.values())
    rows = [
        {
            "text": option.text,
            "score": scores[option.pk],
            "percent": round(100 * scores[option.pk] / most) if most else 0,
            "tie": bool(voters) and totals.count(scores[option.pk]) > 1,
        }
        for option in options
    ]
    rows.sort(key=lambda row: -row["score"])
    return {"voters": voters, "rows": rows}


def _freeze(poll):
    if poll.frozen_results is None:
        poll.closed_at = poll.closed_at or min(timezone.now(), poll.closes_at)
        poll.frozen_results = count(poll)
        poll.save(update_fields=["closed_at", "frozen_results"])


def results(poll):
    """Live counts while open. A closed poll is counted once and then never again."""
    if not poll.is_closed:
        return count(poll)
    if poll.frozen_results is None:
        with transaction.atomic():
            fresh = locked(poll.pk)
            _freeze(fresh)
        poll.closed_at, poll.frozen_results = fresh.closed_at, fresh.frozen_results
    return poll.frozen_results


@transaction.atomic
def close_poll(poll_id):
    poll = locked(poll_id)
    poll.closed_at = poll.closed_at or min(timezone.now(), poll.closes_at)
    _freeze(poll)


@transaction.atomic
def delete_poll(poll_id):
    locked(poll_id).delete()
