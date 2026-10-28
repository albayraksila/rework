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

PAROLALAR = {
    "uretim1": "uretim-test-1",
    "teknisyen1": "teknisyen-test-1",
    "yetkili1": "yetkili-test-1",
}


def giris(kullanici_adi):
    c = app.test_client()
    r = c.post("/giris", json={"kullanici_adi": kullanici_adi, "parola": PAROLALAR[kullanici_adi]})
    assert r.status_code == 200
    return c


class YetkiTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()

    # Yetkili-only gercek uc: POST /ariza/<id>/karar. Rol kontrolu varlik/govde
    # kontrolunden once calisir; yetkili icin 401/403 disindaki her sonuc "gecti" demektir.
    URL = "/ariza/999999/karar"

    def _karar(self, c):
        return c.post(self.URL, json={}).status_code

    def test_girissiz_401(self):
        self.assertEqual(self._karar(app.test_client()), 401)

    def test_uretim_403(self):
        self.assertEqual(self._karar(giris("uretim1")), 403)

    def test_teknisyen_403(self):
        self.assertEqual(self._karar(giris("teknisyen1")), 403)

    def test_yetkili_200(self):
        self.assertNotIn(self._karar(giris("yetkili1")), (401, 403))

    def test_rol_dusurulunce_aninda_etkili(self):
        c = giris("yetkili1")
        self.assertNotIn(self._karar(c), (401, 403))
        conn = db.get_db()
        conn.execute("UPDATE kullanici SET rol = 'uretim' WHERE kullanici_adi = 'yetkili1'")
        conn.commit()
        conn.close()
        try:
            self.assertEqual(self._karar(c), 403)
        finally:
            conn = db.get_db()
            conn.execute("UPDATE kullanici SET rol = 'yetkili' WHERE kullanici_adi = 'yetkili1'")
            conn.commit()
            conn.close()

    def test_ben_korumali(self):
        self.assertEqual(app.test_client().get("/ben").status_code, 401)


if __name__ == "__main__":
    unittest.main()
