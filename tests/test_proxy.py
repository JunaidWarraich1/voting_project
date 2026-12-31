from django.test import RequestFactory, SimpleTestCase, override_settings

from core.ratelimit import client_ip


class ClientAddressTests(SimpleTestCase):
    def request(self):
        return RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_REAL_IP="203.0.113.7")

    @override_settings(ON_VERCEL=False)
    def test_header_is_ignored_outside_vercel(self):
        self.assertEqual(client_ip(self.request()), "10.0.0.1")

    @override_settings(ON_VERCEL=True)
    def test_header_is_used_on_vercel(self):
        self.assertEqual(client_ip(self.request()), "203.0.113.7")
