"""CSV raporlari: yetki, icerik, filtre, Excel uyumu ve CSV enjeksiyonu."""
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
from app import app, csv_hucre  # noqa: E402

PAROLALAR = {"uretim1": "uretim-test-1", "teknisyen1": "teknisyen-test-1", "yetkili1": "yetkili-test-1"}
ARIZA_RAPORU = "/rapor/arizalar.csv"
GECMIS_RAPORU = "/rapor/gecmis.csv"
ACIKLAMA_UZUN = "Titreşim; yanında \"tırnak\"\nikinci satır"


def giris(ad):
    c = app.test_client()
    assert c.post("/giris", json={"kullanici_adi": ad, "parola": PAROLALAR[ad]}).status_code == 200
    return c


def csv_satirlari(yanit):
    """Yanit govdesini BOM'suz okuyup satir listesine cevirir (ilk satir baslik)."""
    metin = yanit.get_data(as_text=True)
    assert metin.startswith("﻿")
    return list(csv.reader(io.StringIO(metin[1:]), delimiter=";"))


class RaporTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        uretim, tekn, yetkili = giris("uretim1"), giris("teknisyen1"), giris("yetkili1")

        # R1: iki ariza. Motor: mudahale + onay. Kamera: acik (aciklamasi formul gibi basliyor).
        r1 = uretim.post("/iha", json={"seri_no": "QD-R-1", "model": "Quadcopter"}).get_json()["id"]
        motor = uretim.post(f"/iha/{r1}/ariza", json={"parca": "motor", "aciklama": ACIKLAMA_UZUN}).get_json()["id"]
        uretim.post(f"/iha/{r1}/ariza", json={"parca": "kamera", "aciklama": "=1+1"})
        tekn.post(f"/ariza/{motor}/mudahale", json={"sonuc": "duzeltildi", "islem_notu": "Yatak degisti"})
        yetkili.post(f"/ariza/{motor}/karar", json={"karar": "onay"})

        # R2: arizasiz.
        uretim.post("/iha", json={"seri_no": "QD-R-2", "model": "Hexacopter"})

    # ---- yetki ----
    def test_girissiz_401(self):
        for yol in (ARIZA_RAPORU, GECMIS_RAPORU):
            self.assertEqual(app.test_client().get(yol).status_code, 401, yol)

    def test_uretim_ve_teknisyen_403(self):
        for ad in ("uretim1", "teknisyen1"):
            for yol in (ARIZA_RAPORU, GECMIS_RAPORU):
                self.assertEqual(giris(ad).get(yol).status_code, 403, (ad, yol))

    # ---- ariza raporu ----
    def test_yanit_basliklari_ve_excel_uyumu(self):
        r = giris("yetkili1").get(ARIZA_RAPORU)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/csv"))
        self.assertIn("utf-8", r.headers["Content-Type"].lower())
        self.assertTrue(r.headers["Content-Disposition"].startswith('attachment; filename="ariza-raporu-'))
        self.assertTrue(r.get_data(as_text=True).startswith("﻿"))   # Excel icin BOM
        self.assertIn(";", r.get_data(as_text=True).splitlines()[0])      # ayrac ;

    def test_satirlar_arizasiz_iha_dahil_ve_bos_alanlar(self):
        satirlar = csv_satirlari(giris("yetkili1").get(ARIZA_RAPORU))
        self.assertEqual(satirlar[0][:3], ["Seri no", "Model", "İHA durumu"])
        self.assertIn("Personel", satirlar[0])               # 'Açan' degil
        self.assertIn("Açılış", satirlar[0])
        self.assertFalse([b for b in satirlar[0] if "UTC" in b])  # baslikta saat dilimi yazmaz
        veri = satirlar[1:]
        self.assertEqual(len(veri), 3)                      # R2 (arizasiz) + R1'in iki arizasi
        self.assertEqual(veri[0][0], "QD-R-2")              # en yeni IHA once
        self.assertEqual(veri[0][2], "Arızasız")
        self.assertEqual(veri[0][3:], ["", "", "", "", "", ""])  # ariza sutunlari bos, sayi da bos
        self.assertEqual([v[3] for v in veri[1:]], ["Motor", "Kamera"])

    def test_icerik_etiketler_ve_cok_satirli_metin_bozulmaz(self):
        veri = csv_satirlari(giris("yetkili1").get(ARIZA_RAPORU))[1:]
        motor = veri[1]
        self.assertEqual(motor[2], "Rework")                # IHA durumu (kamera acik)
        self.assertEqual(motor[4], "Onaylandı")             # ariza durumu
        self.assertEqual(motor[5], ACIKLAMA_UZUN)           # ; " ve satir sonu tirnaklanip geri okundu
        self.assertEqual(motor[6], "uretim1")
        self.assertEqual(motor[8], "1")                     # mudahale sayisi
        # Zaman Turkiye saatiyle, okunur bicimde: 30.10.2026 01:07
        self.assertRegex(motor[7], r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")

    def test_csv_enjeksiyonu_formul_basi_etkisizlestirilir(self):
        veri = csv_satirlari(giris("yetkili1").get(ARIZA_RAPORU))[1:]
        kamera = veri[2]
        self.assertEqual(kamera[5], "'=1+1")

    def test_csv_hucre_tehlikeli_baslangiclar(self):
        for tehlikeli in ("=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"):
            self.assertEqual(csv_hucre(tehlikeli), "'" + tehlikeli, repr(tehlikeli))
        for guvenli in ("Motor", "2026-10-30 01:00:00", "QD-26001", 3, ""):
            self.assertEqual(csv_hucre(guvenli), str(guvenli))
        self.assertEqual(csv_hucre(None), "")

    def test_filtre_ekrandaki_gibi_uygulanir(self):
        yetkili = giris("yetkili1")
        veri = csv_satirlari(yetkili.get(ARIZA_RAPORU, query_string={"durum": "arizasiz"}))[1:]
        self.assertEqual([v[0] for v in veri], ["QD-R-2"])
        veri = csv_satirlari(yetkili.get(ARIZA_RAPORU, query_string={"ara": "QD-R-1"}))[1:]
        self.assertEqual([v[0] for v in veri], ["QD-R-1", "QD-R-1"])
        veri = csv_satirlari(yetkili.get(ARIZA_RAPORU, query_string={"durum": "rework", "ara": "hexa"}))[1:]
        self.assertEqual(veri, [])

    def test_gecersiz_durum_400(self):
        r = giris("yetkili1").get(ARIZA_RAPORU, query_string={"durum": "uydurma"})
        self.assertEqual(r.status_code, 400)

    # ---- gecmis raporu ----
    def test_gecmis_raporu_tum_olaylari_ve_seri_no_ile(self):
        r = giris("yetkili1").get(GECMIS_RAPORU)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["Content-Disposition"].startswith('attachment; filename="islem-gecmisi-'))
        satirlar = csv_satirlari(r)
        self.assertEqual(satirlar[0], ["Olay no", "Zaman", "Seri no", "Personel", "Açıklama",
                                       "Eski durum", "Yeni durum"])
        veri = satirlar[1:]

        conn = db.get_db()
        n = conn.execute("SELECT COUNT(*) FROM olay_gecmisi").fetchone()[0]
        conn.close()
        self.assertEqual(len(veri), n)                                   # hicbir olay dusmedi
        self.assertEqual([int(v[0]) for v in veri], sorted(int(v[0]) for v in veri))  # olay no artan
        self.assertTrue(all(v[2] for v in veri))                         # her olayin IHA'si bulundu
        aciklamalar = [v[4] for v in veri]
        for beklenen in ("İHA kaydedildi", "Motor arızası açıldı",
                         "Motor arızasına müdahale yapıldı: Düzeltildi",
                         "Motor arızası onaya gönderildi", "Motor arızası için karar: Onaylandı",
                         "Motor arızası onaylandı"):
            self.assertIn(beklenen, aciklamalar)
        self.assertFalse([a for a in aciklamalar if "mudahale" in a or "(" in a])  # ham kod / numara yok
        karar = [v for v in veri if v[4].startswith("Motor arızası için karar")][0]
        self.assertEqual(karar[2], "QD-R-1")                             # karar -> mudahale -> ariza -> IHA zinciri
        self.assertRegex(veri[0][1], r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
