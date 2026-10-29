"""Islem gecmisi: okunur metin, tek IHA'nin CSV'si, dosya adi guvenligi, Turkce mesajlar."""
import csv
import io
import os
import re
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


def csv_satirlari(yanit):
    metin = yanit.get_data(as_text=True)
    assert metin.startswith("﻿")
    return list(csv.reader(io.StringIO(metin[1:]), delimiter=";"))


BEKLENEN_METINLER = [
    "İHA kaydedildi",
    "Kamera arızası açıldı",
    "Kamera arızasına müdahale yapıldı: Sorun bulunamadı",
    "Kamera arızası onaya gönderildi",
    "Kamera arızası için karar: Reddedildi. Gerekçe: Kanıt eksik",
    "Kamera arızası reddedildi, yeniden rework aşamasına döndü",
    "Kamera arızasına müdahale yapıldı: Düzeltildi",
    "Kamera arızası onaya gönderildi",
    "Kamera arızası için karar: Onaylandı",
    "Kamera arızası onaylandı",
]


class GecmisTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        uretim, tekn, yetkili = giris("uretim1"), giris("teknisyen1"), giris("yetkili1")
        cls.iha1 = uretim.post("/iha", json={"seri_no": "QD-G-1", "model": "Quadcopter"}).get_json()["id"]
        cls.iha2 = uretim.post("/iha", json={"seri_no": "QD-G-2", "model": "Quadcopter"}).get_json()["id"]
        ariza = uretim.post(f"/iha/{cls.iha1}/ariza", json={"parca": "kamera", "aciklama": "Görüntü yok"}).get_json()["id"]
        tekn.post(f"/ariza/{ariza}/mudahale", json={"sonuc": "sorun_bulunamadi", "islem_notu": "Bulunamadı"})
        yetkili.post(f"/ariza/{ariza}/karar", json={"karar": "ret", "gerekce": "Kanıt eksik"})
        tekn.post(f"/ariza/{ariza}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "Kablo değişti"})
        yetkili.post(f"/ariza/{ariza}/karar", json={"karar": "onay"})

    # ---- ekrandaki gecmis (JSON) ----
    def test_json_metinler_okunur_ve_sirali(self):
        r = giris("uretim1").get(f"/iha/{self.iha1}/gecmis")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([o["metin"] for o in r.get_json()["gecmis"]], BEKLENEN_METINLER)

    def test_ham_kod_ve_numara_gorunmez(self):
        r = giris("uretim1").get(f"/iha/{self.iha1}/gecmis")
        for o in r.get_json()["gecmis"]:
            self.assertNotRegex(o["metin"], r"mudahale|\(|\d|_")

    def test_saklanan_aciklama_degismedi_denetim_izi(self):
        # Okunur metin gosterim aninda uretilir; veritabanindaki kayit oldugu gibi kalir.
        r = giris("uretim1").get(f"/iha/{self.iha1}/gecmis")
        self.assertEqual(r.get_json()["gecmis"][0]["aciklama"], "IHA kaydedildi")

    # ---- tek IHA'nin CSV'si ----
    def test_iha_csv_yalnizca_o_ihanin_olaylari(self):
        yetkili = giris("yetkili1")
        r = yetkili.get(f"/iha/{self.iha1}/gecmis.csv")
        self.assertEqual(r.status_code, 200)
        satirlar = csv_satirlari(r)
        self.assertEqual(satirlar[0], ["Olay no", "Zaman", "Seri no", "Personel", "Açıklama",
                                       "Eski durum", "Yeni durum"])
        self.assertEqual([v[4] for v in satirlar[1:]], BEKLENEN_METINLER)
        self.assertEqual({v[2] for v in satirlar[1:]}, {"QD-G-1"})
        self.assertRegex(satirlar[1][1], r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")
        self.assertIn("islem-gecmisi-QD-G-1-", r.headers["Content-Disposition"])

        diger = csv_satirlari(yetkili.get(f"/iha/{self.iha2}/gecmis.csv"))
        self.assertEqual([v[4] for v in diger[1:]], ["İHA kaydedildi"])

    def test_iha_csv_yetki_ve_404(self):
        yol = f"/iha/{self.iha1}/gecmis.csv"
        self.assertEqual(app.test_client().get(yol).status_code, 401)
        for ad in ("uretim1", "teknisyen1"):
            self.assertEqual(giris(ad).get(yol).status_code, 403, ad)
        r = giris("yetkili1").get("/iha/9999/gecmis.csv")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["hata"], "İHA bulunamadı")

    def test_dosya_adi_seri_no_ile_bozulamaz(self):
        # Seri no kullanici girdisidir; tirnak, ; ve satir sonu dosya adina sizamaz.
        c = giris("uretim1")
        iha = c.post("/iha", json={"seri_no": 'QD"X";Y\\Z', "model": "M"}).get_json()["id"]
        r = giris("yetkili1").get(f"/iha/{iha}/gecmis.csv")
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.headers["Content-Disposition"],
                         r'^attachment; filename="islem-gecmisi-[A-Za-z0-9._-]+-\d{8}-\d{4}\.csv"$')

    # ---- Turkce hata mesajlari ----
    def test_turkce_mesajlar(self):
        self.assertEqual(app.test_client().get("/ben").get_json()["hata"], "Giriş gerekli")
        r = app.test_client().post("/giris", json={"kullanici_adi": "uretim1", "parola": "yanlis"})
        self.assertEqual(r.get_json()["hata"], "Kullanıcı adı veya parola hatalı")
        c = giris("uretim1")
        r = c.post("/iha", json={"seri_no": "qd-g-1", "model": "M"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["hata"], "Bu seri numarası zaten kayıtlı")
        r = c.post(f"/iha/{self.iha1}/ariza", json={"parca": "", "aciklama": "x"})
        self.assertEqual(r.status_code, 400)                              # 'Seçiniz' degeri kabul edilmez
        self.assertEqual(r.get_json()["hata"], "Geçerli bir parça seçin ve açıklama yazın")
        r = c.post("/iha", json={"seri_no": "S" * 40, "model": "M"})
        self.assertEqual(r.get_json()["hata"], "Seri no en fazla 32 karakter olabilir")
        r = giris("teknisyen1").post(f"/ariza/1/karar", json={"karar": "onay"})
        self.assertEqual(r.get_json()["hata"], "Bu işlem için yetkiniz yok")


if __name__ == "__main__":
    unittest.main()
