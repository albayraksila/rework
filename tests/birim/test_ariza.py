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
        r = self.uretim.post(f"/iha/{self.iha_id}/ariza", json={"parca": "motor", "aciklama": "titresim"})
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


class AcikArizaKuraliTesti(unittest.TestCase):
    """Ayni parcada sonuclanmamis ariza varken yenisi acilamaz; onaylaninca acilabilir."""

    def setUp(self):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        self.uretim, self.tekn, self.yetkili = giris("uretim1"), giris("teknisyen1"), giris("yetkili1")
        self.iha = self.uretim.post("/iha", json={"seri_no": "QD-K-1", "model": "Q"}).get_json()["id"]

    def ac(self, parca, iha=None):
        return self.uretim.post(f"/iha/{iha or self.iha}/ariza", json={"parca": parca, "aciklama": "x"})

    def adet(self, parca):
        conn = db.get_db()
        n = conn.execute("SELECT COUNT(*) FROM ariza WHERE iha_id=? AND parca=?", (self.iha, parca)).fetchone()[0]
        conn.close()
        return n

    def test_acik_arizali_parcaya_ikinci_ariza_409(self):
        self.assertEqual(self.ac("motor").status_code, 201)
        r = self.ac("motor")
        self.assertEqual(r.status_code, 409)
        self.assertIn("sonuçlanmamış", r.get_json()["hata"])
        self.assertEqual(self.adet("motor"), 1)

    def test_409_gecmis_yazmaz(self):
        self.ac("motor")
        conn = db.get_db()
        once = conn.execute("SELECT COUNT(*) FROM olay_gecmisi").fetchone()[0]
        conn.close()
        self.ac("motor")
        conn = db.get_db()
        sonra = conn.execute("SELECT COUNT(*) FROM olay_gecmisi").fetchone()[0]
        conn.close()
        self.assertEqual(once, sonra)

    def test_baska_parca_ve_baska_iha_serbest(self):
        self.ac("motor")
        self.assertEqual(self.ac("kamera").status_code, 201)
        diger_iha = self.uretim.post("/iha", json={"seri_no": "QD-K-2", "model": "Q"}).get_json()["id"]
        self.assertEqual(self.ac("motor", diger_iha).status_code, 201)

    def test_onay_beklerken_ve_rework_iken_hala_kilitli(self):
        a = self.ac("motor").get_json()["id"]
        self.tekn.post(f"/ariza/{a}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "n"})   # onay bekliyor
        self.assertEqual(self.ac("motor").status_code, 409)
        self.yetkili.post(f"/ariza/{a}/karar", json={"karar": "ret", "gerekce": "tekrar"})        # rework
        self.assertEqual(self.ac("motor").status_code, 409)

    def test_onaylaninca_ayni_parcaya_yeni_ariza_acilir(self):
        a = self.ac("motor").get_json()["id"]
        self.tekn.post(f"/ariza/{a}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "n"})
        self.assertEqual(self.yetkili.post(f"/ariza/{a}/karar", json={"karar": "onay"}).status_code, 201)
        self.assertEqual(self.ac("motor").status_code, 201)
        self.assertEqual(self.adet("motor"), 2)       # eski kayit silinmedi

    def test_veritabani_da_ikinciyi_reddeder(self):
        # API kontrolu atlansa bile kismi UNIQUE indeks ikinci acik arizayi engeller.
        import sqlite3
        self.ac("motor")
        conn = db.get_db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO ariza (iha_id, parca, aciklama, acan_id) VALUES (?, 'motor', 'x', 1)", (self.iha,))
        conn.close()


if __name__ == "__main__":
    unittest.main()
