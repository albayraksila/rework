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


class ArizaTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        cls.uretim = giris("uretim1")
        r = cls.uretim.post("/iha", json={"seri_no": "QD-26002", "model": "Quadcopter"})
        cls.iha_id = r.get_json()["id"]

    def test_gecerli_ariza_201(self):
        r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "kamera", "aciklama": "goruntu yok"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["durum"], "acildi")

    def test_ayni_ihaya_birden_fazla_ariza(self):
        for parca in ("kamera", "civata"):
            r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": parca, "aciklama": "x"})
            self.assertEqual(r.status_code, 201)
        conn = db.get_db()
        n = conn.execute("SELECT COUNT(*) FROM ariza WHERE iha_id = ?", (self.iha_id,)).fetchone()[0]
        conn.close()
        self.assertGreaterEqual(n, 2)

    def test_olmayan_iha_404(self):
        r = self.uretim.post("/iha/999/ariza", json={"parca": "motor", "aciklama": "x"})
        self.assertEqual(r.status_code, 404)

    def test_gecersiz_parca_400(self):
        r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "pervane", "aciklama": "x"})
        self.assertEqual(r.status_code, 400)

    def test_bos_aciklama_400(self):
        r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "motor", "aciklama": "  "})
        self.assertEqual(r.status_code, 400)

    def test_teknisyen_ve_yetkili_403(self):
        for ad in ("teknisyen1", "yetkili1"):
            r = giris(ad).post(f"/iha/{self.iha_id}/ariza", json={"parca": "motor", "aciklama": "x"})
            self.assertEqual(r.status_code, 403)

    def test_girissiz_401(self):
        r = app.test_client().post(f"/iha/{self.iha_id}/ariza", json={"parca": "motor", "aciklama": "x"})
        self.assertEqual(r.status_code, 401)

    def test_gecmis_kaydi_yazilir(self):
        r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "esc", "aciklama": "x"})
        conn = db.get_db()
        n = conn.execute(
            "SELECT COUNT(*) FROM olay_gecmisi WHERE kayit_turu='ariza' AND kayit_id=? AND yeni_durum='acildi'",
            (r.get_json()["id"],),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(n, 1)

    def test_hatali_istek_gecmis_yazmaz(self):
        conn = db.get_db()
        once = conn.execute("SELECT COUNT(*) FROM olay_gecmisi").fetchone()[0]
        conn.close()
        self.uretim.post("/iha/999/ariza", json={"parca": "motor", "aciklama": "x"})
        self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "pervane", "aciklama": "x"})
        conn = db.get_db()
        sonra = conn.execute("SELECT COUNT(*) FROM olay_gecmisi").fetchone()[0]
        conn.close()
        self.assertEqual(once, sonra)


if __name__ == "__main__":
    unittest.main()
