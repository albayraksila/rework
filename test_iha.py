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

PAROLALAR = {"uretim1": "uretim-test-1", "teknisyen1": "teknisyen-test-1", "yetkili1": "yetkili-test-1"}


def giris(ad):
    c = app.test_client()
    assert c.post("/giris", json={"kullanici_adi": ad, "parola": PAROLALAR[ad]}).status_code == 200
    return c


class IhaTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()

    def test_girissiz_401(self):
        r = app.test_client().post("/iha", json={"seri_no": "A1", "model": "M"})
        self.assertEqual(r.status_code, 401)

    def test_teknisyen_ve_yetkili_iha_ekleyemez_403(self):
        for ad in ("teknisyen1", "yetkili1"):
            r = giris(ad).post("/iha", json={"seri_no": "X-" + ad, "model": "M"})
            self.assertEqual(r.status_code, 403)

    def test_ekleme_201_ve_gecmis_kaydi(self):
        r = giris("uretim1").post("/iha", json={"seri_no": "QD-26001", "model": "Quadcopter"})
        self.assertEqual(r.status_code, 201)
        conn = db.get_db()
        n = conn.execute(
            "SELECT COUNT(*) FROM olay_gecmisi WHERE kayit_turu='iha' AND kayit_id=?",
            (r.get_json()["id"],),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(n, 1)

    def test_ayni_seri_no_409_ve_ikinci_gecmis_kaydi_yok(self):
        c = giris("uretim1")
        c.post("/iha", json={"seri_no": "QD-26002", "model": "Quadcopter"})
        r = c.post("/iha", json={"seri_no": "QD-26002", "model": "Quadcopter"})
        self.assertEqual(r.status_code, 409)
        conn = db.get_db()
        n = conn.execute("SELECT COUNT(*) FROM iha WHERE seri_no='QD-26002'").fetchone()[0]
        conn.close()
        self.assertEqual(n, 1)

    def test_bos_veya_hatali_girdi_400(self):
        c = giris("uretim1")
        self.assertEqual(c.post("/iha", json={"seri_no": ""}).status_code, 400)
        self.assertEqual(c.post("/iha", json={"seri_no": 5, "model": ["x"]}).status_code, 400)
        self.assertEqual(c.post("/iha", json={"seri_no": "   ", "model": "M"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
