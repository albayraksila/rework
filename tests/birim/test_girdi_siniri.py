"""Girdi uzunluk sinirlari: asiri uzun metin 400, asiri buyuk govde 413 ile reddedilir.

Reddedilen istek veritabaninda iz birakmamali (durum degismez, satir eklenmez).
Sinirda (tam SINIR karakter) olan deger ise kabul edilmelidir; yoksa test bos gecer.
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
from app import SINIRLAR, app  # noqa: E402

PAROLALAR = {"uretim1": "uretim-test-1", "teknisyen1": "teknisyen-test-1", "yetkili1": "yetkili-test-1"}


def giris(ad):
    c = app.test_client()
    assert c.post("/giris", json={"kullanici_adi": ad, "parola": PAROLALAR[ad]}).status_code == 200
    return c


def ariza_durumu(ariza_id):
    conn = db.get_db()
    d = conn.execute("SELECT durum FROM ariza WHERE id = ?", (ariza_id,)).fetchone()[0]
    conn.close()
    return d


class GirdiSiniriTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()

    def _iha_ve_ariza(self):
        uretim = giris("uretim1")
        iha = uretim.post("/iha", json={"seri_no": "QD-SINIR-" + str(os.urandom(4).hex()), "model": "M"})
        self.assertEqual(iha.status_code, 201)
        ariza = uretim.post(f"/iha/{iha.get_json()['id']}/ariza", json={"parca": "motor", "aciklama": "x"})
        self.assertEqual(ariza.status_code, 201)
        return uretim, ariza.get_json()["id"]

    def test_seri_no_siniri(self):
        c = giris("uretim1")
        tam = "S" * SINIRLAR["seri_no"]
        self.assertEqual(c.post("/iha", json={"seri_no": tam, "model": "M"}).status_code, 201)
        r = c.post("/iha", json={"seri_no": tam + "S", "model": "M"})
        self.assertEqual(r.status_code, 400)

    def test_model_siniri(self):
        c = giris("uretim1")
        r = c.post("/iha", json={"seri_no": "QD-MODEL-1", "model": "M" * (SINIRLAR["model"] + 1)})
        self.assertEqual(r.status_code, 400)

    def test_ariza_aciklama_siniri(self):
        uretim, _ = self._iha_ve_ariza()
        conn = db.get_db()
        iha_id = conn.execute("SELECT MAX(id) FROM iha").fetchone()[0]
        conn.close()
        tam = "a" * SINIRLAR["aciklama"]
        self.assertEqual(uretim.post(f"/iha/{iha_id}/ariza", json={"parca": "kamera", "aciklama": tam}).status_code, 201)
        r = uretim.post(f"/iha/{iha_id}/ariza", json={"parca": "kamera", "aciklama": tam + "a"})
        self.assertEqual(r.status_code, 400)

    def test_islem_notu_siniri_ve_durum_degismez(self):
        _, ariza_id = self._iha_ve_ariza()
        tekn = giris("teknisyen1")
        r = tekn.post(f"/ariza/{ariza_id}/mudahale",
                      json={"sonuc": "duzeltildi", "islem_notu": "n" * (SINIRLAR["islem_notu"] + 1)})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(ariza_durumu(ariza_id), "acildi")

    def test_gerekce_siniri_ve_durum_degismez(self):
        _, ariza_id = self._iha_ve_ariza()
        r = giris("teknisyen1").post(f"/ariza/{ariza_id}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "ok"})
        self.assertEqual(r.status_code, 201)
        r = giris("yetkili1").post(f"/ariza/{ariza_id}/karar",
                                   json={"karar": "ret", "gerekce": "g" * (SINIRLAR["gerekce"] + 1)})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(ariza_durumu(ariza_id), "onay_beklemede")

    def test_giris_alanlari_siniri(self):
        c = app.test_client()
        r = c.post("/giris", json={"kullanici_adi": "uretim1", "parola": "p" * (SINIRLAR["parola"] + 1)})
        self.assertEqual(r.status_code, 400)
        r = c.post("/giris", json={"kullanici_adi": "u" * (SINIRLAR["kullanici_adi"] + 1), "parola": "x"})
        self.assertEqual(r.status_code, 400)

    def test_asiri_buyuk_govde_413(self):
        c = giris("uretim1")
        govde = '{"seri_no": "QD-BUYUK", "model": "' + "x" * (40 * 1024) + '"}'
        r = c.post("/iha", data=govde, content_type="application/json")
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.get_json()["hata"], "İstek gövdesi çok büyük")


if __name__ == "__main__":
    unittest.main()
