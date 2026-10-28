import os
import unittest

os.environ.setdefault("SECRET_KEY", "test-anahtari")

from app import app  # noqa: E402


class BaslikTesti(unittest.TestCase):
    def test_api_yaniti_onbelleklenmez_ve_nosniff(self):
        r = app.test_client().get("/ben")  # girissiz 401 yaniti da basliklari tasimali
        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")

    def test_statik_dosyada_nosniff_var_no_store_yok(self):
        r = app.test_client().get("/static/index.html")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertNotEqual(r.headers.get("Cache-Control"), "no-store")


if __name__ == "__main__":
    unittest.main()
