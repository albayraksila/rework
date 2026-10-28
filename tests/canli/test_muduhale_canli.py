"""Mudahale canli kontrol: calisan sunucuya (127.0.0.1:5000) istek atar.

Kullanim:  python tests/canli/test_muduhale_canli.py
Parolalar degistiyse ortam degiskeni ile ver:
  set URETIM_PAROLA=...   set TEKNISYEN_PAROLA=...
Her calistirmada benzersiz seri no kullanir, elle id girmek gerekmez.
"""
import http.cookiejar
import json
import os
import ssl
import time
import urllib.error
import urllib.request

BASE = os.environ.get("BASE", "http://127.0.0.1:5000")
URETIM = ("uretim1", os.environ.get("URETIM_PAROLA", "uretim-test-1"))
TEKNISYEN = ("teknisyen1", os.environ.get("TEKNISYEN_PAROLA", "teknisyen-test-1"))

# Self-signed sertifika icin: yalnizca bu test istemcisinde dogrulama kapali.
BAGLAM = ssl.create_default_context()
BAGLAM.check_hostname = False
BAGLAM.verify_mode = ssl.CERT_NONE


class Istemci:
    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=BAGLAM),
        )

    def istek(self, yol, govde):
        req = urllib.request.Request(
            BASE + yol,
            data=json.dumps(govde).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.opener.open(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def giris(self, kimlik):
        return self.istek("/giris", {"kullanici_adi": kimlik[0], "parola": kimlik[1]})


def kontrol(ad, beklenen, gercek):
    durum = "OK  " if beklenen == gercek else "HATA"
    print(f"[{durum}] {ad}: beklenen {beklenen}, gelen {gercek}")
    return beklenen == gercek


def main():
    uretim, tekn, anonim = Istemci(), Istemci(), Istemci()

    kod, yanit = uretim.giris(URETIM)
    if kod != 200:
        print(f"Uretim girisi basarisiz ({kod}): {yanit}. URETIM_PAROLA dogru mu?")
        return
    kod, yanit = tekn.giris(TEKNISYEN)
    if kod != 200:
        print(f"Teknisyen girisi basarisiz ({kod}): {yanit}")
        return

    seri = "QD-T" + str(time.time_ns())
    kod, iha = uretim.istek("/iha", {"seri_no": seri, "model": "Quadcopter"})
    if kod != 201:
        print(f"IHA olusturulamadi ({kod}): {iha}")
        return

    ariza_ids = []
    for _ in range(2):
        kod, ar = uretim.istek(
            f"/iha/{iha['id']}/ariza",
            {"parca": "motor", "aciklama": "Sag on motorda asiri titresim"},
        )
        if kod != 201:
            print(f"Ariza acilamadi ({kod}): {ar}")
            return
        ariza_ids.append(ar["id"])
    a1, a2 = ariza_ids
    print(f"Hazirlik tamam: IHA {seri} (id {iha['id']}), arizalar {a1} ve {a2}\n")

    gecerli = {"islem_notu": "Motor degistirildi, balans yapildi", "sonuc": "parca_degisti"}
    sonuclar = [
        kontrol("1 teknisyen muduhale ekler", 201, tekn.istek(f"/ariza/{a1}/mudahale", gecerli)[0]),
        kontrol("2 ayni arizaya ikinci mudahale", 409, tekn.istek(f"/ariza/{a1}/mudahale", gecerli)[0]),
        kontrol("3 olmayan ariza", 404, tekn.istek("/ariza/999999/mudahale", gecerli)[0]),
        kontrol("4 gecersiz sonuc", 400,
                tekn.istek(f"/ariza/{a2}/mudahale", {"islem_notu": "x", "sonuc": "gecersiz"})[0]),
        kontrol("5 bos islem_notu", 400,
                tekn.istek(f"/ariza/{a2}/mudahale", {"islem_notu": "  ", "sonuc": "duzeltildi"})[0]),
        kontrol("6 uretim rolu", 403, uretim.istek(f"/ariza/{a2}/mudahale", gecerli)[0]),
        kontrol("7 girissiz", 401, anonim.istek(f"/ariza/{a2}/mudahale", gecerli)[0]),
        # 4-7 hata yollari arizayi degistirmemis olmali: a2 hala 'acildi' ise mudahale kabul edilir
        kontrol("8 hata yollari a2'yi bozmadi (simdi 201)", 201, tekn.istek(f"/ariza/{a2}/mudahale", gecerli)[0]),
    ]
    print(f"\n{sum(sonuclar)}/{len(sonuclar)} kontrol gecti.")


if __name__ == "__main__":
    main()
