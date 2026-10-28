"""IHA durumu + liste/detay canli kontrol (QD-26002 ve QD-26003 senaryolari).

Kullanim:  python tests/canli/test_iha_durum_canli.py
Sunucu baska portta ise: set BASE=http://127.0.0.1:5055
"""
import http.cookiejar
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("BASE", "http://127.0.0.1:5000")
BAGLAM = ssl.create_default_context()
BAGLAM.check_hostname = False
BAGLAM.verify_mode = ssl.CERT_NONE
URETIM = ("uretim1", os.environ.get("URETIM_PAROLA", "uretim-test-1"))
TEKNISYEN = ("teknisyen1", os.environ.get("TEKNISYEN_PAROLA", "teknisyen-test-1"))
YETKILI = ("yetkili1", os.environ.get("YETKILI_PAROLA", "yetkili-test-1"))


class Istemci:
    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=BAGLAM),
        )

    def _gonder(self, req):
        try:
            with self.opener.open(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def post(self, yol, govde):
        return self._gonder(urllib.request.Request(
            BASE + yol, data=json.dumps(govde).encode(),
            headers={"Content-Type": "application/json"}, method="POST"))

    def get(self, yol, **sorgu):
        if sorgu:
            yol += "?" + urllib.parse.urlencode(sorgu)
        return self._gonder(urllib.request.Request(BASE + yol, method="GET"))

    def giris(self, kimlik):
        return self.post("/giris", {"kullanici_adi": kimlik[0], "parola": kimlik[1]})


SONUC = []


def kontrol(ad, beklenen, gercek):
    ok = beklenen == gercek
    SONUC.append(ok)
    print(f"[{'OK  ' if ok else 'HATA'}] {ad}: beklenen {beklenen!r}, gelen {gercek!r}")


def main():
    uretim, tekn, yetkili, anonim = Istemci(), Istemci(), Istemci(), Istemci()
    for ad, ist, kim in (("Uretim", uretim, URETIM), ("Teknisyen", tekn, TEKNISYEN),
                         ("Yetkili", yetkili, YETKILI)):
        kod, yanit = ist.giris(kim)
        if kod != 200:
            print(f"{ad} girisi basarisiz ({kod}): {yanit}")
            return

    damga = str(int(time.time()))
    seri_a = "QD-A" + damga   # arizasiz IHA
    seri_b = "QD-B" + damga   # QD-26002: kamera + civata
    for seri in (seri_a, seri_b):
        kod, _ = uretim.post("/iha", {"seri_no": seri, "model": "Quadcopter"})
        if kod != 201:
            print(f"IHA olusturulamadi: {seri} ({kod})")
            return
    ihalar = {i["seri_no"]: i["id"] for i in uretim.get("/iha", ara=damga)[1]["ihalar"]}
    iha_a, iha_b = ihalar[seri_a], ihalar[seri_b]

    def durum(iha_id):
        return uretim.get(f"/iha/{iha_id}")[1].get("durum")

    mud = {"islem_notu": "Islem yapildi", "sonuc": "duzeltildi"}

    print("--- Hic arizasi olmayan IHA ---")
    kontrol("arizasiz IHA", "arizasiz", durum(iha_a))

    print("\n--- QD-26002: kamera + civata ---")
    _, kam = uretim.post(f"/iha/{iha_b}/ariza", {"parca": "kamera", "aciklama": "Goruntu yok"})
    _, civ = uretim.post(f"/iha/{iha_b}/ariza", {"parca": "civata", "aciklama": "Gevsek civata"})
    kontrol("iki ariza acik", "rework", durum(iha_b))

    tekn.post(f"/ariza/{kam['id']}/mudahale", mud)
    kontrol("kamera onayda, civata acik", "rework", durum(iha_b))
    yetkili.post(f"/ariza/{kam['id']}/karar", {"karar": "onay"})
    kontrol("kamera ONAYLANDI ama civata acik: IHA kapanmaz", "rework", durum(iha_b))

    tekn.post(f"/ariza/{civ['id']}/mudahale", mud)
    kontrol("civata onay bekliyor, kamera onayli", "onay_beklemede", durum(iha_b))
    yetkili.post(f"/ariza/{civ['id']}/karar", {"karar": "ret", "gerekce": "Tork degeri hatali"})
    kontrol("civata reddedildi -> geri rework", "rework", durum(iha_b))
    tekn.post(f"/ariza/{civ['id']}/mudahale", mud)
    yetkili.post(f"/ariza/{civ['id']}/karar", {"karar": "onay"})
    kontrol("hepsi onaylandi", "tamamlandi", durum(iha_b))

    print("\n--- Liste: arama ve filtre ---")
    kontrol("arama (kucuk harf)", [seri_b], [i["seri_no"] for i in uretim.get("/iha", ara=seri_b.lower())[1]["ihalar"]])
    kontrol("durum=tamamlandi icinde var", True,
            seri_b in [i["seri_no"] for i in uretim.get("/iha", durum="tamamlandi")[1]["ihalar"]])
    kontrol("durum=arizasiz icinde QD-B yok", False,
            seri_b in [i["seri_no"] for i in uretim.get("/iha", durum="arizasiz")[1]["ihalar"]])
    kontrol("gecersiz durum filtresi", 400, uretim.get("/iha", durum="uydurma")[0])
    kontrol("% joker degil, eslesmez", [], uretim.get("/iha", ara="%")[1]["ihalar"])
    kontrol("SQL enjeksiyonu denemesi zararsiz", 200,
            uretim.get("/iha", ara="x' OR '1'='1")[0])
    kontrol("enjeksiyon her seyi donmez", [], uretim.get("/iha", ara="x' OR '1'='1")[1]["ihalar"])

    print("\n--- Detay ---")
    kod, d = tekn.get(f"/iha/{iha_b}")
    kontrol("teknisyen detay gorebilir", 200, kod)
    kontrol("iki ariza listelenir", 2, len(d["arizalar"]))
    civata = [a for a in d["arizalar"] if a["parca"] == "civata"][0]
    kontrol("civata: iki tur mudahale kayitli", 2, len(civata["mudahaleler"]))
    kontrol("ilk tur: ret ve gerekce korunmus", ("ret", "Tork degeri hatali"),
            (civata["mudahaleler"][0]["karar"], civata["mudahaleler"][0]["gerekce"]))
    kontrol("ikinci tur: onay", "onay", civata["mudahaleler"][1]["karar"])
    kontrol("olmayan IHA", 404, uretim.get("/iha/999999")[0])
    kontrol("girissiz liste", 401, anonim.get("/iha")[0])
    kontrol("girissiz detay", 401, anonim.get(f"/iha/{iha_b}")[0])

    print(f"\n{sum(SONUC)}/{len(SONUC)} kontrol gecti.")


if __name__ == "__main__":
    main()
