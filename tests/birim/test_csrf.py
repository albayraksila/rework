"""CSRF savunmasi: capraz site formunun gonderebilecegi icerik tipleri islem yapamaz.

Baska sitedeki bir HTML formu tarayicinin cerezini otomatik gonderebilir, ama icerik tipini
yalnizca text/plain, application/x-www-form-urlencoded ve multipart/form-data ile sinirlayabilir.
Uygulama yalnizca application/json govdesini kabul eder, yani bu istekler reddedilmelidir.
Ek katman: oturum cerezi SameSite=Lax oldugu icin capraz site POST'unda tarayici cerezi zaten gondermez.
"""
import os
import tempfile
import unittest

os.environ.setdefault("SECRET_KEY", "test-anahtari")

import db  # noqa: E402

_gecici = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_gecici.close()
db.DB_YOLU = _gecici.name

import init_db  # noqa: E402
import seed  # noqa: E402
from app import app  # noqa: E402

JSON_GOVDE = '{"seri_no": "QD-CSRF-1", "model": "Quadcopter"}'


def iha_sayisi():
    conn = db.get_db()
    n = conn.execute("SELECT COUNT(*) FROM iha").fetchone()[0]
    conn.close()
    return n


class CsrfTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()

    def _giris(self):
        c = app.test_client()
        r = c.post("/giris", json={"kullanici_adi": "uretim1", "parola": "uretim-test-1"})
        self.assertEqual(r.status_code, 200)
        return c, r

    def test_text_plain_json_govde_reddedilir(self):
        c, _ = self._giris()
        once = iha_sayisi()
        r = c.post("/iha", data=JSON_GOVDE, content_type="text/plain")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(iha_sayisi(), once)

    def test_form_govdesi_reddedilir(self):
        c, _ = self._giris()
        once = iha_sayisi()
        r = c.post("/iha", data={"seri_no": "QD-CSRF-2", "model": "Quadcopter"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(iha_sayisi(), once)

    def test_gecerli_json_kabul_edilir(self):
        # Karsit kontrol: ayni islem application/json ile calisir, yani test bos gecmiyor.
        c, _ = self._giris()
        once = iha_sayisi()
        r = c.post("/iha", json={"seri_no": "QD-CSRF-3", "model": "Quadcopter"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(iha_sayisi(), once + 1)

    def test_cerez_bayraklari(self):
        _, r = self._giris()
        cerez = r.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cerez)
        self.assertIn("SameSite=Lax", cerez)
        self.assertIn("Secure", cerez)


if __name__ == "__main__":
    unittest.main()
