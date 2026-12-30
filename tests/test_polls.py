import threading
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.db import connections
from django.db.models import QuerySet
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from polls import services, tokens, views
from polls.models import Ballot, BallotChoice, Poll
from tests.test_accounts import PASSWORD, together

HOST = {"host": "localhost"}


def make_poll(owner, **changes):
    data = {
        "title": "Lunch",
        "type": "single",
        "voting_mode": "anonymous",
        "max_picks": 1,
        "closes_at": timezone.now() + timedelta(days=1),
        "options": ["Rice", "Roti", "Daal"],
        **changes,
    }
    return services.create_poll(owner, data)


def ids(poll):
    return [str(option.pk) for option in poll.options.all()]


def form_data(**changes):
    closes = timezone.localtime() + timedelta(days=2)
    return {
        "title": "Lunch",
        "options": "Rice\nRoti",
        "type": "single",
        "voting_mode": "anonymous",
        "max_picks": "1",
        "closes_at": closes.strftime("%Y-%m-%dT%H:%M"),
        **changes,
    }


class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", PASSWORD)
        self.poll = make_poll(self.owner)

    def url(self, part="", poll=None):
        return f"/polls/{(poll or self.poll).slug}/{part}"

    def get(self, url, client=None):
        return (client or self.client).get(url, headers=HOST)

    def post(self, url, data=None, client=None):
        return (client or self.client).post(url, data or {}, headers=HOST)

    def voter(self, poll=None):
        client = Client()
        self.get(self.url(poll=poll), client)
        return client

    def vote(self, client, data=None, poll=None):
        poll = poll or self.poll
        data = data if data is not None else {"choice": ids(poll)[0]}
        return self.post(self.url("vote/", poll), data, client)

    def expire(self):
        Poll.objects.filter(pk=self.poll.pk).update(closes_at=timezone.now())


class CreateTests(Base):
    def test_login_needed_and_owner_is_not_taken_from_the_form(self):
        self.assertEqual(self.post("/polls/new/", form_data()).status_code, 302)
        self.assertEqual(Poll.objects.count(), 1)
        other = User.objects.create_user("other", PASSWORD)
        self.client.force_login(other)
        self.post("/polls/new/", form_data(title="Mine", owner=self.owner.pk))
        self.assertEqual(Poll.objects.get(title="Mine").owner, other)

    def test_bad_input_is_refused(self):
        self.client.force_login(self.owner)
        past = (timezone.localtime() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        far = (timezone.localtime() + timedelta(days=400)).strftime("%Y-%m-%dT%H:%M")
        bad = [
            {"title": "x" * 201},
            {"title": "a\x00b"},
            {"options": "only one"},
            {"options": "\n".join(str(n) for n in range(11))},
            {"options": "same\nSAME"},
            {"options": "x" * 101 + "\nb"},
            {"options": "a\x00\nb"},
            {"type": "multiple", "max_picks": "3"},
            {"closes_at": past},
            {"closes_at": far},
        ]
        for changes in bad:
            with self.subTest(changes=str(changes)[:30]):
                response = self.post("/polls/new/", form_data(**changes))
                self.assertEqual(response.status_code, 200)
        self.assertEqual(Poll.objects.count(), 1)

    def test_slugs_and_escaping(self):
        for title in ("C++", "C#", "دوپہر", "!!!", "<script>x</script>"):
            poll = make_poll(self.owner, title=title)
            self.assertRegex(poll.slug, r"^[a-z0-9-]*[0-9a-f]{12}$")
            response = self.get(self.url(poll=poll))
            self.assertNotContains(response, "<script>x")
        self.assertNotEqual(make_poll(self.owner).slug, self.poll.slug)

    def test_creation_limit(self):
        self.client.force_login(self.owner)
        for _ in range(10):
            self.post("/polls/new/", form_data())
        self.assertEqual(self.post("/polls/new/", form_data()).status_code, 429)
        self.assertEqual(Poll.objects.count(), 11)

    def test_half_a_poll_is_not_saved(self):
        with mock.patch.object(services, "_save_options", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                make_poll(self.owner, title="Broken")
        self.assertFalse(Poll.objects.filter(title="Broken").exists())


class VoteTests(Base):
    def test_vote_once(self):
        client = self.voter()
        self.assertEqual(self.vote(client).status_code, 302)
        self.get(self.url(), client)  # reload keeps the same voter
        self.assertContains(self.vote(client), "already voted", status_code=400)
        self.assertEqual(Ballot.objects.count(), 1)

    def test_bad_tokens(self):
        other = make_poll(self.owner)
        name = tokens.cookie_name(self.poll)
        other_value = self.voter(other).cookies[tokens.cookie_name(other)].value
        expired_at = timezone.now().timestamp() - 366 * 86400
        with mock.patch("time.time", return_value=expired_at):
            expired = signing.dumps({"p": self.poll.pk, "v": "x"}, salt=tokens.SALT)
        for value in (None, "tampered", expired, other_value):
            client = Client()
            if value:
                client.cookies[name] = value
            self.assertEqual(self.vote(client).status_code, 403)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_login_mode_and_anonymous_mode_privacy(self):
        private = make_poll(self.owner, voting_mode="authenticated")
        self.assertEqual(self.vote(Client(), poll=private).status_code, 403)
        client = Client()
        client.force_login(self.owner)
        self.get(self.url(), client)
        self.vote(client)
        self.assertIsNone(Ballot.objects.get().user)
        self.vote(client, poll=private)
        self.assertEqual(Ballot.objects.get(poll=private).user, self.owner)

    def test_invalid_picks(self):
        other = make_poll(self.owner)
        a, b, c = ids(self.poll)
        ranked = make_poll(self.owner, type="ranked")
        x, y, z = ids(ranked)
        many = make_poll(self.owner, type="multiple", max_picks=2)
        cases = [
            (self.poll, {}),
            (self.poll, {"choice": [a, b]}),
            (self.poll, {"choice": ids(other)[0]}),
            (self.poll, {"choice": "²"}),
            (self.poll, {"choice": "9" * 40}),
            (many, {"choice": ids(many)}),
            (many, {"choice": [ids(many)[0]] * 2}),
            (ranked, {f"rank_{x}": "1", f"rank_{y}": "2"}),
            (ranked, {f"rank_{x}": "1", f"rank_{y}": "1", f"rank_{z}": "2"}),
            (ranked, {f"rank_{x}": "1", f"rank_{y}": "2", f"rank_{a}": "3"}),
        ]
        for poll, data in cases:
            with self.subTest(data=str(data)[:40]):
                self.assertEqual(self.vote(self.voter(poll), data, poll).status_code, 400)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_closed_poll_refuses_votes(self):
        client = self.voter()
        self.expire()
        self.assertContains(self.vote(client), "closed", status_code=400)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_vote_limit(self):
        client = self.voter()
        for _ in range(60):
            self.vote(client, {})
        self.assertEqual(self.vote(client).status_code, 429)

    def test_half_a_ballot_is_not_saved(self):
        client = self.voter()
        with mock.patch.object(BallotChoice.objects.__class__, "bulk_create", side_effect=OSError):
            with self.assertRaises(OSError):
                self.vote(client)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_get_does_not_vote_and_csrf_is_required(self):
        self.assertEqual(self.get(self.url("vote/")).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.vote(client).status_code, 403)


class ResultTests(Base):
    def test_borda_and_tie(self):
        poll = make_poll(self.owner, type="ranked")
        a, b, c = ids(poll)
        for order in ((a, b, c), (b, a, c)):
            data = {f"rank_{pk}": str(n) for n, pk in enumerate(order, 1)}
            self.vote(self.voter(poll), data, poll)
        rows = services.results(poll)["rows"]
        self.assertEqual([r["score"] for r in rows], [5, 5, 2])
        self.assertEqual([r["tie"] for r in rows], [True, True, False])

    def test_multiple_percent_is_share_of_voters(self):
        poll = make_poll(self.owner, type="multiple", max_picks=2)
        self.assertEqual(services.results(poll)["rows"][0]["percent"], 0)
        self.vote(self.voter(poll), {"choice": ids(poll)[:2]}, poll)
        self.assertEqual([r["percent"] for r in services.results(poll)["rows"]], [100, 100, 0])

    def test_hidden_until_voted(self):
        client = self.voter()
        self.assertNotContains(self.get(self.url(), client), "Voters:")
        self.assertEqual(self.get(self.url("results/"), client).status_code, 403)
        self.vote(client)
        self.assertContains(self.get(self.url(), client), "every 3s")
        self.assertEqual(self.get(self.url("results/"), client).status_code, 200)

    def test_closed_results_are_frozen(self):
        client = Client()
        client.force_login(self.owner)
        private = make_poll(self.owner, voting_mode="authenticated")
        self.vote(client, poll=private)
        Poll.objects.filter(pk=private.pk).update(closes_at=timezone.now())
        response = self.get(self.url("results/", private))
        self.assertContains(response, "Voters: 1", status_code=286)
        Ballot.objects.all().delete()
        response = self.get(self.url("results/", private))
        self.assertContains(response, "Voters: 1", status_code=286)

    def test_embed(self):
        response = self.get(self.url("embed/"))
        self.assertContains(response, 'rel="noopener"')
        self.assertNotContains(response, "Voters:")
        self.assertNotContains(response, "<form")
        self.assertFalse(response.cookies)
        self.assertNotIn("X-Frame-Options", response.headers)
        self.assertIn("frame-ancestors *", response.headers["Content-Security-Policy"])
        normal = self.get(self.url())
        self.assertEqual(normal.headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", normal.headers["Content-Security-Policy"])
        self.expire()
        self.assertContains(self.get(self.url("embed/")), "Voters: 0")


class OwnerTests(Base):
    def test_other_users_and_visitors_are_refused(self):
        client = Client()
        client.force_login(User.objects.create_user("other", PASSWORD))
        for part in ("edit/", "close/", "delete/"):
            self.assertEqual(self.post(self.url(part), form_data(), client).status_code, 403)
            self.assertEqual(self.post(self.url(part)).status_code, 302)
        self.poll.refresh_from_db()
        self.assertIsNone(self.poll.closed_at)

    def test_get_never_closes_or_deletes(self):
        self.client.force_login(self.owner)
        self.get(self.url("close/"))
        self.get(self.url("delete/"))
        self.poll.refresh_from_db()
        self.assertIsNone(self.poll.closed_at)
        self.post(self.url("close/"))
        self.poll.refresh_from_db()
        self.assertIsNotNone(self.poll.frozen_results)
        self.assertEqual(self.post(self.url("edit/"), form_data()).status_code, 400)
        self.post(self.url("delete/"))
        self.assertEqual(Poll.objects.count(), 0)

    def test_closing_again_does_not_recount(self):
        self.vote(self.voter())
        services.close_poll(self.poll.pk)
        Ballot.objects.all().delete()
        services.close_poll(self.poll.pk)
        self.poll.refresh_from_db()
        self.assertEqual(self.poll.frozen_results["voters"], 1)

    def test_after_a_vote_only_the_title_changes(self):
        self.vote(self.voter())
        self.client.force_login(self.owner)
        before = ids(self.poll)
        data = form_data(title="New", type="ranked", options="x\ny", voting_mode="authenticated")
        self.assertEqual(self.post(self.url("edit/"), data).status_code, 302)
        self.poll.refresh_from_db()
        self.assertEqual((self.poll.title, self.poll.type), ("New", "single"))
        self.assertEqual(self.poll.voting_mode, "anonymous")
        self.assertEqual(ids(self.poll), before)

    def test_edit_page_locks_fields_after_a_vote(self):
        self.client.force_login(self.owner)
        self.assertNotContains(self.get(self.url("edit/")), "disabled")
        self.vote(self.voter())
        response = self.get(self.url("edit/"))
        fields = response.context["form"].fields
        self.assertEqual([n for n, f in fields.items() if not f.disabled], ["title"])

    def test_late_edit_cannot_replace_voted_options(self):
        self.vote(self.voter())
        data = {**form_data(), "options": ["x", "y"], "max_picks": 1}
        data["closes_at"] = self.poll.closes_at
        services.update_poll(self.poll.pk, data)
        self.assertEqual(BallotChoice.objects.count(), 1)


class RaceTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", PASSWORD)
        self.poll = make_poll(self.owner)

    def test_ten_votes_at_once_from_one_voter(self):
        post = mock.Mock()
        post.getlist.return_value = [ids(self.poll)[0]]

        def one(_):
            try:
                services.cast_vote(self.poll.pk, "a:same", None, post)
                return True
            except services.VoteError:
                return False

        self.assertEqual(together(10, one).count(True), 1)
        self.assertEqual(Ballot.objects.count(), 1)

    def test_close_waits_for_a_vote_in_progress(self):
        post = mock.Mock()
        post.getlist.return_value = [ids(self.poll)[0]]
        voting, go_on, closed = threading.Event(), threading.Event(), threading.Event()
        create = QuerySet.create

        def slow_create(queryset, **values):
            if queryset.model is Ballot:
                voting.set()
                go_on.wait(timeout=10)
            return create(queryset, **values)

        def run(work, done=None):
            try:
                work()
                if done:
                    done.set()
            finally:
                connections.close_all()

        with mock.patch.object(QuerySet, "create", slow_create):
            voter = threading.Thread(
                target=run, args=(lambda: services.cast_vote(self.poll.pk, "a:1", None, post),)
            )
            voter.start()
            self.assertTrue(voting.wait(timeout=10))
            closer = threading.Thread(
                target=run, args=(lambda: services.close_poll(self.poll.pk), closed)
            )
            closer.start()
            early = closed.wait(timeout=1)
            go_on.set()
            voter.join()
            closer.join()
        self.assertFalse(early)
        self.poll.refresh_from_db()
        self.assertEqual(self.poll.frozen_results["voters"], 1)


class FreezeTests(Base):
    def test_closing_again_keeps_the_saved_results(self):
        self.vote(self.voter())
        services.close_poll(self.poll.pk)
        Ballot.objects.all().delete()
        services.close_poll(self.poll.pk)
        self.poll.refresh_from_db()
        self.assertEqual(self.poll.frozen_results["voters"], 1)


class DeletedMeanwhileTests(Base):
    def test_poll_deleted_during_an_action_gives_404(self):
        self.client.force_login(self.owner)
        real = views.get_poll

        def deleted_just_after_reading(slug):
            poll = real(slug)
            Poll.objects.filter(pk=poll.pk).delete()
            return poll

        for part in ("vote/", "close/", "delete/", "edit/"):
            with self.subTest(part=part):
                self.poll = make_poll(self.owner)
                client = self.voter() if part == "vote/" else self.client
                data = {"choice": ids(self.poll)[0]} if part == "vote/" else form_data()
                with mock.patch.object(views, "get_poll", deleted_just_after_reading):
                    response = self.post(self.url(part), data, client)
                self.assertEqual(response.status_code, 404)
