"""Karar akisi canli kontrol (mudahale + onay/ret): calisan sunucuya istek atar (varsayilan 127.0.0.1:5000).

Kullanim:  python tests/canli/test_karar_akisi_canli.py
Her calistirmada benzersiz seri no kullanir, elle id girmek gerekmez.
Parolalar farkliysa: set URETIM_PAROLA=... TEKNISYEN_PAROLA=... YETKILI_PAROLA=...
Sunucu baska portta ise: set BASE=http://127.0.0.1:5055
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
YETKILI = ("yetkili1", os.environ.get("YETKILI_PAROLA", "yetkili-test-1"))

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


SONUC = []


def kontrol(ad, beklenen, gercek):
    ok = beklenen == gercek
    SONUC.append(ok)
    print(f"[{'OK  ' if ok else 'HATA'}] {ad}: beklenen {beklenen}, gelen {gercek}")


def main():
    uretim, tekn, yetkili, anonim = Istemci(), Istemci(), Istemci(), Istemci()
    for ad, ist, kim in (("Uretim", uretim, URETIM), ("Teknisyen", tekn, TEKNISYEN),
                         ("Yetkili", yetkili, YETKILI)):
        kod, yanit = ist.giris(kim)
        if kod != 200:
            print(f"{ad} girisi basarisiz ({kod}): {yanit}")
            return

    seri = "QD-T" + str(time.time_ns())
    kod, iha = uretim.istek("/iha", {"seri_no": seri, "model": "Quadcopter"})
    if kod != 201:
        print(f"IHA olusturulamadi ({kod}): {iha}")
        return
    ids = []
    for parca in ("motor", "fc", "kamera"):
        kod, ar = uretim.istek(f"/iha/{iha['id']}/ariza",
                               {"parca": parca, "aciklama": "Test arizasi"})
        if kod != 201:
            print(f"Ariza acilamadi ({kod}): {ar}")
            return
        ids.append(ar["id"])
    a1, a2, a3 = ids
    print(f"Hazirlik: IHA {seri} (id {iha['id']}), arizalar {a1} (onay), {a2} (ret dongusu), {a3} (bos)\n")

    mud = {"islem_notu": "Parca degistirildi", "sonuc": "parca_degisti"}
    onay = {"karar": "onay"}

    print("--- Yanlis durum / yetki (a3 'acildi' durumunda) ---")
    kontrol("a3 acildi iken karar", 409, yetkili.istek(f"/ariza/{a3}/karar", onay)[0])
    kontrol("olmayan arizaya karar", 404, yetkili.istek("/ariza/999999/karar", onay)[0])
    kontrol("yetkili mudahale ekleyemez", 403, yetkili.istek(f"/ariza/{a3}/mudahale", mud)[0])

    print("\n--- a1: QD-26001 akisi (mudahale -> onay) ---")
    kod, m1 = tekn.istek(f"/ariza/{a1}/mudahale", mud)
    kontrol("a1 mudahale", 201, kod)
    kontrol("teknisyen karar veremez", 403, tekn.istek(f"/ariza/{a1}/karar", onay)[0])
    kontrol("uretim karar veremez", 403, uretim.istek(f"/ariza/{a1}/karar", onay)[0])
    kontrol("girissiz karar", 401, anonim.istek(f"/ariza/{a1}/karar", onay)[0])
    kontrol("gecersiz karar degeri", 400, yetkili.istek(f"/ariza/{a1}/karar", {"karar": "belki"})[0])
    kontrol("gerekcesiz ret", 400, yetkili.istek(f"/ariza/{a1}/karar", {"karar": "ret"})[0])
    kontrol("bosluk gerekceli ret", 400,
            yetkili.istek(f"/ariza/{a1}/karar", {"karar": "ret", "gerekce": "   "})[0])
    kontrol("gerekce metin degil", 400,
            yetkili.istek(f"/ariza/{a1}/karar", {"karar": "onay", "gerekce": 5})[0])
    kod, k1 = yetkili.istek(f"/ariza/{a1}/karar", onay)
    kontrol("yetkili onaylar", 201, kod)
    kontrol("durum onaylandi", "onaylandi", k1.get("durum"))
    kontrol("karar dogru mudahaleye bagli", m1.get("id"), k1.get("mudahale_id"))
    kontrol("ikinci karar", 409, yetkili.istek(f"/ariza/{a1}/karar", onay)[0])
    kontrol("onaylanmis arizaya mudahale", 409, tekn.istek(f"/ariza/{a1}/mudahale", mud)[0])

    print("\n--- a2: QD-26003 akisi (ret -> rework -> yeni mudahale -> onay) ---")
    kod, m2a = tekn.istek(f"/ariza/{a2}/mudahale", mud)
    kontrol("a2 ilk mudahale", 201, kod)
    kod, k2a = yetkili.istek(f"/ariza/{a2}/karar", {"karar": "ret", "gerekce": "Balans hala hatali"})
    kontrol("gerekceli ret", 201, kod)
    kontrol("durum rework", "rework", k2a.get("durum"))
    kontrol("ret ilk mudahaleye bagli", m2a.get("id"), k2a.get("mudahale_id"))
    kontrol("rework iken karar", 409, yetkili.istek(f"/ariza/{a2}/karar", onay)[0])
    kod, m2b = tekn.istek(f"/ariza/{a2}/mudahale", mud)
    kontrol("rework'te yeni mudahale", 201, kod)
    kontrol("yeni mudahale farkli satir", True, m2b.get("id") != m2a.get("id"))
    kod, k2b = yetkili.istek(f"/ariza/{a2}/karar", onay)
    kontrol("ikinci turda onay", 201, kod)
    kontrol("onay SON mudahaleye bagli", m2b.get("id"), k2b.get("mudahale_id"))
    kontrol("durum onaylandi", "onaylandi", k2b.get("durum"))

    print(f"\n{sum(SONUC)}/{len(SONUC)} kontrol gecti.")


if __name__ == "__main__":
    main()
