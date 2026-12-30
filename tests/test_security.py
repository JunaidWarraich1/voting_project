from django.test import TestCase


class SecurityHeaderTests(TestCase):
    def test_content_security_policy(self):
        response = self.client.get("/", headers={"host": "localhost"})
        self.assertEqual(response.status_code, 200)
        policy = response.headers["Content-Security-Policy"]
        directives = {part.strip() for part in policy.split(";")}
        for expected in (
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ):
            self.assertIn(expected, directives)

    def test_page_cannot_be_framed(self):
        response = self.client.get("/", headers={"host": "localhost"})
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")

    def test_large_body_is_refused(self):
        response = self.client.post(
            "/", "a" * (64 * 1024 + 1), content_type="text/plain", headers={"host": "localhost"}
        )
        self.assertEqual(response.status_code, 413)
