import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from server import local_tts_server as app


class HttpTest(unittest.TestCase):
    def setUp(self):
        self.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.LearnJapaneseHandler)
        self.server.access = app.Access("local")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def status(self, path, method="GET", **headers):
        client = HTTPConnection(*self.server.server_address, timeout=10)
        try:
            client.request(method, path, headers=headers)
            response = client.getresponse()
            response.read()
            return response.status
        finally:
            client.close()

    def test_public_resources(self):
        for url in ("/", "/assets/article.js?v=1", "/data/video-quizzes.json",
                    "/publish.html", "/data/article-navigation.json",
                    "/" + next(app.PROJECT_DIR.glob("20*.html")).name):
            self.assertEqual(self.status(url), 200, url)

    def test_file_boundary(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(app, "PROJECT_DIR", Path(temp)):
            root = Path(temp)
            (root / "assets").mkdir()
            (root / "private").write_text("fixture")
            (root / "assets/link.js").symlink_to(root / "private")
            for method in ["GET", "HEAD"]:
                for url in ("/private", "/assets/", "/assets/link.js",
                            "/assets/%2e%2e/private", "/%70rivate"):
                    self.assertEqual(self.status(url, method), 404, url)

    def test_local_origin(self):
        self.assertEqual(self.status("/", Host="invalid.test"), 403)
        self.assertEqual(self.status("/api/articles", "POST", Origin="https://invalid.test"), 403)

    def test_identity_required(self):
        with patch.dict(os.environ, ACCESS_TEAM="example", ACCESS_AUD="example",
                        ACCESS_EMAIL="a@example.org", ACCESS_ORIGIN="https://example.org"):
            self.server.access = app.Access("cloudflare")
        for method in ["GET", "HEAD", "POST", "DELETE"]:
            self.assertEqual(self.status("/api/articles", method), 403)
        self.assertEqual(self.status("/assets/article.js"), 403)

    def test_signed_owner(self):
        import jwt
        import time
        from cryptography.hazmat.primitives.asymmetric import rsa

        with patch.dict(os.environ, ACCESS_TEAM="example", ACCESS_AUD="example",
                        ACCESS_EMAIL="a@example.org", ACCESS_ORIGIN="https://example.org"):
            access = self.server.access = app.Access("cloudflare")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        claims = dict(iss=access.issuer, aud="example", sub="reader", iat=int(time.time()),
                      exp=int(time.time()) + 120, email="a@example.org")
        with patch.object(access.keys, "get_signing_key_from_jwt") as lookup:
            lookup.return_value.key = key.public_key()
            for overrides, expected in [({}, 200), (dict(email="b@example.org"), 403),
                                        (dict(aud="unrelated"), 403), (dict(exp=0), 403)]:
                token = jwt.encode(claims | overrides, key, algorithm="RS256")
                self.assertEqual(self.status("/assets/theme.js",
                                             **{"Cf-Access-Jwt-Assertion": token}), expected)
