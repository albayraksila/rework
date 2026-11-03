"""Bildirim seridi ucu (/ozet): rol bazli bekleyen isler, limit, girissiz 401."""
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
from app import app, OZET_LIMIT  # noqa: E402

PAROLALAR = {"uretim1": "uretim-test-1", "teknisyen1": "teknisyen-test-1", "yetkili1": "yetkili-test-1"}


def giris(ad):
    c = app.test_client()
    assert c.post("/giris", json={"kullanici_adi": ad, "parola": PAROLALAR[ad]}).status_code == 200
    return c


class OzetTesti(unittest.TestCase):
    def setUp(self):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        self.uretim, self.tekn, self.yetkili = giris("uretim1"), giris("teknisyen1"), giris("yetkili1")

    def iha_ve_ariza(self, seri, parca="motor"):
        iha = self.uretim.post("/iha", json={"seri_no": seri, "model": "Q"}).get_json()["id"]
        ariza = self.uretim.post(f"/iha/{iha}/ariza", json={"parca": parca, "aciklama": "x"}).get_json()["id"]
        return iha, ariza

    def test_girissiz_401(self):
        self.assertEqual(app.test_client().get("/ozet").status_code, 401)

    def test_uretim_icin_bos(self):
        self.iha_ve_ariza("QD-O-1")
        veri = self.uretim.get("/ozet").get_json()
        self.assertEqual((veri["toplam"], veri["bekleyen"]), (0, []))

    def test_teknisyen_acik_arizalari_gorur_onaydakini_gormez(self):
        _, a1 = self.iha_ve_ariza("QD-O-2", "kamera")
        _, a2 = self.iha_ve_ariza("QD-O-3", "fc")
        self.tekn.post(f"/ariza/{a2}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "n"})
        veri = self.tekn.get("/ozet").get_json()
        self.assertEqual([b["ariza_id"] for b in veri["bekleyen"]], [a1])
        self.assertEqual(veri["bekleyen"][0]["seri_no"], "QD-O-2")
        self.assertEqual(veri["bekleyen"][0]["parca"], "kamera")

    def test_yetkili_yalniz_onay_bekleyeni_gorur(self):
        _, a1 = self.iha_ve_ariza("QD-O-4")
        _, a2 = self.iha_ve_ariza("QD-O-5")
        self.tekn.post(f"/ariza/{a2}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "n"})
        self.assertEqual([b["ariza_id"] for b in self.yetkili.get("/ozet").get_json()["bekleyen"]], [a2])

    def test_ret_sonrasi_teknisyen_listesine_doner(self):
        _, a = self.iha_ve_ariza("QD-O-6")
        self.tekn.post(f"/ariza/{a}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "n"})
        self.yetkili.post(f"/ariza/{a}/karar", json={"karar": "ret", "gerekce": "tekrar"})
        self.assertEqual([b["ariza_id"] for b in self.tekn.get("/ozet").get_json()["bekleyen"]], [a])
        self.assertEqual(self.yetkili.get("/ozet").get_json()["toplam"], 0)

    def test_limit_ve_toplam(self):
        for i in range(OZET_LIMIT + 3):
            self.iha_ve_ariza(f"QD-L-{i}")
        veri = self.tekn.get("/ozet").get_json()
        self.assertEqual(veri["toplam"], OZET_LIMIT + 3)
        self.assertEqual(len(veri["bekleyen"]), OZET_LIMIT)


if __name__ == "__main__":
    unittest.main()
