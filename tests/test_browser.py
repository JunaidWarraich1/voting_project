"""Real browser check. Runs only when BROWSER_TEST=1 (CI sets it)."""

import os
import unittest
from datetime import timedelta

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.utils import timezone

from accounts.models import User
from polls import services

RUN = os.environ.get("BROWSER_TEST") == "1"


@unittest.skipUnless(RUN, "set BROWSER_TEST=1 to run the browser test")
class LiveResultsTests(StaticLiveServerTestCase):
    host = "localhost"

    def test_results_update_without_reload_and_without_console_errors(self):
        from playwright.sync_api import expect, sync_playwright

        owner = User.objects.create_user("owner", "tiger-lamp-river-42")
        poll = services.create_poll(
            owner,
            {
                "title": "Lunch",
                "type": "single",
                "voting_mode": "anonymous",
                "max_picks": 1,
                "closes_at": timezone.now() + timedelta(days=1),
                "options": ["Rice", "Roti"],
            },
        )
        url = f"{self.live_server_url}/polls/{poll.slug}/"

        # Playwright runs an event loop, and Django must still allow database calls.
        old = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"
        self.addCleanup(
            lambda: (
                os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE")
                if old is None
                else os.environ.update(DJANGO_ALLOW_ASYNC_UNSAFE=old)
            )
        )

        errors = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
            first, second = (browser.new_context().new_page() for _ in range(2))
            for page in (first, second):
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                page.get_by_label("Rice").check()
            first.get_by_role("button", name="Vote").click()
            expect(first.get_by_text("Voters: 1")).to_be_visible()
            second.get_by_role("button", name="Vote").click()
            # The first page is not reloaded: HTMX must bring the new count.
            expect(first.get_by_text("Voters: 2")).to_be_visible(timeout=10000)
            # 286 is the answer that tells HTMX to stop asking.
            with first.expect_response(lambda r: r.status == 286, timeout=10000):
                services.close_poll(poll.pk)
                connections.close_all()  # opened inside the event loop
            browser.close()
        self.assertEqual(errors, [])
