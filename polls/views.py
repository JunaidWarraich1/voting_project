from datetime import timedelta

from csp.decorators import csp_replace
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.ratelimit import allow, client_ip
from polls import services, tokens
from polls.forms import PollForm
from polls.models import Poll

VOTE_LIMIT = 60  # per address and poll
CREATE_LIMIT = 10  # per user
WINDOW = timedelta(hours=1)


def get_poll(slug):
    return get_object_or_404(Poll, slug=slug)


def own_poll(request, slug):
    poll = get_poll(slug)
    if poll.owner_id != request.user.pk:
        raise PermissionDenied
    return poll


def voter_key(request, poll):
    if poll.voting_mode == Poll.Mode.AUTHENTICATED:
        return f"u:{request.user.pk}" if request.user.is_authenticated else None
    token = tokens.read(request, poll)
    return f"a:{token}" if token else None


def has_voted(request, poll):
    key = voter_key(request, poll)
    return bool(key) and poll.ballots.filter(voter_key=key).exists()


def may_see_results(request, poll):
    return poll.is_closed or poll.owner_id == request.user.pk or has_voted(request, poll)


def poll_page(request, poll, error="", status=200):
    voted = has_voted(request, poll)
    options = list(poll.options.all())
    chosen = request.POST.getlist("choice")
    for option in options:
        option.checked = str(option.pk) in chosen
        option.rank = request.POST.get(f"rank_{option.pk}", "")
    context = {
        "poll": poll,
        "options": options,
        "ranks": [str(n) for n in range(1, len(options) + 1)],
        "error": error,
        "voted": voted,
        "needs_login": poll.voting_mode == Poll.Mode.AUTHENTICATED
        and not request.user.is_authenticated,
        "results": services.results(poll) if may_see_results(request, poll) else None,
        "share_url": request.build_absolute_uri(f"/polls/{poll.slug}/"),
        "embed_url": request.build_absolute_uri(f"/polls/{poll.slug}/embed/"),
    }
    return render(request, "polls/detail.html", context, status=status)


@never_cache
@require_safe
def detail(request, slug):
    poll = get_poll(slug)
    response = poll_page(request, poll)
    needs_token = poll.voting_mode == Poll.Mode.ANONYMOUS and not poll.is_closed
    if needs_token and not tokens.read(request, poll):
        tokens.issue(response, poll)
    return response


@never_cache
@require_POST
def vote(request, slug):
    poll = get_poll(slug)
    if not allow(("vote", client_ip(request), poll.pk), VOTE_LIMIT, WINDOW):
        return poll_page(request, poll, "Too many tries. Wait an hour.", 429)
    key = voter_key(request, poll)
    if not key:
        error = "Open the poll page first, with cookies allowed."
        if poll.voting_mode == Poll.Mode.AUTHENTICATED:
            error = "Log in to vote."
        return poll_page(request, poll, error, 403)
    user = request.user if request.user.is_authenticated else None
    try:
        services.cast_vote(poll.pk, key, user, request.POST)
    except services.VoteError as problem:
        return poll_page(request, get_poll(slug), str(problem), 400)
    messages.success(request, "Your vote is saved.")
    return redirect("poll-detail", slug=slug)


@never_cache
@require_safe
def live_results(request, slug):
    poll = get_poll(slug)
    if not may_see_results(request, poll):
        raise PermissionDenied
    context = {"poll": poll, "results": services.results(poll)}
    # 286 tells HTMX to stop asking.
    status = 286 if poll.is_closed else 200
    return render(request, "polls/results.html", context, status=status)


@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def create(request):
    form = PollForm(request.POST or None)
    status = 200
    if request.method == "POST":
        if not allow(("create", request.user.pk), CREATE_LIMIT, WINDOW):
            form.add_error(None, "Too many new polls. Wait an hour.")
            status = 429
        elif form.is_valid():
            poll = services.create_poll(request.user, form.cleaned_data)
            return redirect("poll-detail", slug=poll.slug)
    context = {"form": form, "heading": "Create a poll"}
    return render(request, "polls/form.html", context, status=status)


@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit(request, slug):
    poll = own_poll(request, slug)
    if poll.is_closed:
        return HttpResponse("A closed poll cannot be changed.", status=400)
    initial = {
        name: getattr(poll, name)
        for name in ("title", "type", "voting_mode", "max_picks", "closes_at")
    }
    initial["options"] = "\n".join(option.text for option in poll.options.all())
    form = PollForm(request.POST or None, initial=initial)
    has_votes = poll.ballots.exists()
    if has_votes:
        for name, field in form.fields.items():
            field.disabled = name != "title"
    if request.method == "POST" and form.is_valid():
        if not services.update_poll(poll.pk, form.cleaned_data):
            return HttpResponse("A closed poll cannot be changed.", status=400)
        return redirect("poll-detail", slug=slug)
    heading = "Edit poll (only the title, because people voted)" if has_votes else "Edit poll"
    return render(request, "polls/form.html", {"form": form, "heading": heading})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def close(request, slug):
    poll = own_poll(request, slug)
    if request.method == "POST":
        services.close_poll(poll.pk)
        return redirect("poll-detail", slug=slug)
    return render(request, "polls/confirm.html", {"poll": poll, "action": "Close"})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def delete(request, slug):
    poll = own_poll(request, slug)
    if request.method == "POST":
        services.delete_poll(poll.pk)
        return redirect("home")
    return render(request, "polls/confirm.html", {"poll": poll, "action": "Delete"})


@xframe_options_exempt
@csp_replace({"frame-ancestors": ["*"]})
@never_cache
@require_safe
def embed(request, slug):
    """Read only. No cookies and no forms, so it is safe inside another website."""
    poll = get_poll(slug)
    context = {"poll": poll, "results": services.results(poll) if poll.is_closed else None}
    return render(request, "polls/embed.html", context)
