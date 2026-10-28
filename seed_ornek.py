"""Vaka belgesindeki ornek senaryolari (QD-26001/2/3) veritabanina yukler.

Kullanim (sirayla):
    python init_db.py
    python seed.py          # test kullanicilari
    python seed_ornek.py    # ornek IHA / ariza / mudahale / karar kayitlari

Kayitlar dogrudan SQL ile degil, uygulamanin kendi API'si uzerinden acilir.
Boylece is kurallari ve olay_gecmisi gercek akistakiyle birebir ayni olur.
Tekrar calistirilirsa QD-26001 varsa hicbir sey yapmaz.
"""
import os

# Yalnizca bu betik icin: oturum cerezi imzalamaya gerek yok ama app import'u anahtar ister.
os.environ.setdefault("SECRET_KEY", "ornek-veri-yukleme")

from app import app  # noqa: E402
from db import get_db  # noqa: E402

PAROLALAR = {
    "uretim1": "uretim-test-1",
    "teknisyen1": "teknisyen-test-1",
    "yetkili1": "yetkili-test-1",
}


def istemci(kullanici_adi):
    c = app.test_client()
    r = c.post("/giris", json={"kullanici_adi": kullanici_adi, "parola": PAROLALAR[kullanici_adi]})
    if r.status_code != 200:
        raise SystemExit(f"HATA: {kullanici_adi} girisi basarisiz ({r.status_code}). Once seed.py calistir.")
    return c


def bekle(r, kod, ne):
    if r.status_code != kod:
        raise SystemExit(f"HATA: {ne}: beklenen {kod}, gelen {r.status_code} {r.get_json()}")
    return r.get_json()


def main():
    conn = get_db()
    var = conn.execute("SELECT 1 FROM iha WHERE seri_no = 'QD-26001'").fetchone()
    conn.close()
    if var:
        print("QD-26001 zaten var, ornek veri atlandi.")
        return

    uretim, tekn, yetkili = istemci("uretim1"), istemci("teknisyen1"), istemci("yetkili1")

    def iha(seri):
        return bekle(uretim.post("/iha", json={"seri_no": seri, "model": "Quadcopter"}), 201, seri)["id"]

    def ariza(iha_id, parca, aciklama):
        return bekle(uretim.post(f"/iha/{iha_id}/ariza", json={"parca": parca, "aciklama": aciklama}),
                     201, aciklama)["id"]

    def mudahale(ariza_id, sonuc, not_):
        bekle(tekn.post(f"/ariza/{ariza_id}/mudahale", json={"sonuc": sonuc, "islem_notu": not_}),
              201, not_)

    def karar(ariza_id, k, gerekce=None):
        govde = {"karar": k}
        if gerekce:
            govde["gerekce"] = gerekce
        bekle(yetkili.post(f"/ariza/{ariza_id}/karar", json=govde), 201, f"karar {k}")

    # QD-26001: motor arizasi -> mudahale -> onay (ariza sonuclanir)
    i1 = iha("QD-26001")
    a = ariza(i1, "motor", "Sağ ön motorda aşırı titreşim")
    mudahale(a, "parca_degisti", "Sağ ön motor yatağı ve pervane değiştirildi, titreşim testi temiz.")
    karar(a, "onay")

    # QD-26002: iki ariza; kamera onaylanir, civata acik kalir -> IHA kapanmaz
    i2 = iha("QD-26002")
    kam = ariza(i2, "kamera", "Kamera görüntüsünde bulanıklık")
    civ = ariza(i2, "civata", "Gövde cıvatalarından biri gevşek")
    mudahale(kam, "duzeltildi", "Lens temizlendi, odak ayarlandı.")
    karar(kam, "onay")
    del civ  # bilerek acik birakildi

    # QD-26003: mudahale -> ret (gerekceli) -> rework asamasina doner, gecmis kalir
    i3 = iha("QD-26003")
    a = ariza(i3, "fc", "Uçuş kontrolcüsü açılmıyor")
    mudahale(a, "duzeltildi", "Güç hattı lehimi yenilendi.")
    karar(a, "ret", "Açılış testi tekrarlanamadı, kayıt kanıtı eksik; yeniden rework.")

    print("Ornek veri yuklendi: QD-26001 (tamamlandi), QD-26002 (kamera onayli, civata acik), "
          "QD-26003 (reddedildi, rework'te).")


if __name__ == "__main__":
    main()
