import csv
import hashlib
import io
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, Response, g, request, session, jsonify, redirect
from werkzeug.security import check_password_hash

from db import get_db

app = Flask(__name__)
# Gizli anahtar ortam degiskeninden okunur, kaynak koda yazilmaz.
# Tanimli degilse uygulama bilerek baslamaz.
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,   # JavaScript cerezi okuyamaz (XSS'e karsi)
    SESSION_COOKIE_SAMESITE="Lax",  # Baska sitelerden gelen POST'larda cerez gitmez (CSRF'e karsi)
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") != "0",  # Cerez yalnizca HTTPS uzerinden gonderilir. Duz HTTP ile denemek icin COOKIE_SECURE=0.
    MAX_CONTENT_LENGTH=32 * 1024,   # Istek govdesi en fazla 32 KB; fazlasi islenmeden 413 ile reddedilir
)

# Alan basina en fazla karakter sayisi. Sinirsiz metin kabul etmek veritabanini sisirmeye acik kapi birakir.
SINIRLAR = {
    "kullanici_adi": 64,
    "parola": 256,
    "seri_no": 32,
    "model": 64,
    "aciklama": 1000,
    "islem_notu": 2000,
    "gerekce": 1000,
}


def uzun_alan(**alanlar):
    """Siniri asan ilk alanin adini dondurur, yoksa None. Degerler str olmali."""
    for ad, deger in alanlar.items():
        if len(deger) > SINIRLAR[ad]:
            return ad
    return None


ALAN_ADLARI = {
    "kullanici_adi": "Kullanıcı adı", "parola": "Parola", "seri_no": "Seri no", "model": "Model",
    "aciklama": "Açıklama", "islem_notu": "İşlem notu", "gerekce": "Gerekçe",
}


def uzunluk_hatasi(ad):
    return jsonify(hata=f"{ALAN_ADLARI[ad]} en fazla {SINIRLAR[ad]} karakter olabilir"), 400


@app.errorhandler(413)
def govde_cok_buyuk(_hata):
    return jsonify(hata="İstek gövdesi çok büyük"), 413


@app.after_request
def guvenlik_basliklari(yanit):
    # Tarayici icerik tipini tahmin etmesin (JSON'u HTML sanip calistirmasin).
    yanit.headers["X-Content-Type-Options"] = "nosniff"
    # API yanitlari (oturuma ozel veri) tarayicida/aradaki onbellekte saklanmasin.
    if not request.path.startswith("/static/"):
        yanit.headers["Cache-Control"] = "no-store"
    return yanit


def jeton_ozeti(jeton):
    """Jetonun SHA-256 ozeti. Veritabaninda jetonun kendisi degil bu saklanir."""
    return hashlib.sha256(jeton.encode()).hexdigest()


def mevcut_kullanici():
    """Gecerli oturumun sahibini dondurur; oturum yoksa/suresi dolduysa None.

    Rol cerezden degil, her istekte veritabanindan okunur.
    """
    jeton = session.get("jeton")
    if not jeton:
        return None
    conn = get_db()
    satir = conn.execute(
        """
        SELECT k.id, k.kullanici_adi, k.rol
        FROM oturum o
        JOIN kullanici k ON k.id = o.kullanici_id
        WHERE o.jeton_hash = ? AND o.bitis_zamani > CURRENT_TIMESTAMP
        """,
        (jeton_ozeti(jeton),),
    ).fetchone()
    conn.close()
    return satir


def giris_gerekli(f):
    """Oturum yoksa 401 doner; varsa kullaniciyi g.kullanici icine koyar."""
    @wraps(f)
    def sarmal(*args, **kwargs):
        kullanici = mevcut_kullanici()
        if kullanici is None:
            return jsonify(hata="Giriş gerekli"), 401
        g.kullanici = kullanici
        return f(*args, **kwargs)
    return sarmal


def rol_gerekli(*roller):
    """Rol izinli degilse 403 doner. Onunla birlikte giris kontrolu de yapilir.

    Kullanim: @app.post(...) her zaman EN USTTE, @rol_gerekli(...) onun altinda.
    """
    def dekorator(f):
        @wraps(f)
        def kontrol(*args, **kwargs):
            if g.kullanici["rol"] not in roller:
                return jsonify(hata="Bu işlem için yetkiniz yok"), 403
            return f(*args, **kwargs)
        return giris_gerekli(kontrol)
    return dekorator


@app.post("/giris")
def giris():
    veri = request.get_json(silent=True) or {}
    kullanici_adi = veri.get("kullanici_adi", "")
    parola = veri.get("parola", "")

    if not isinstance(kullanici_adi, str) or not isinstance(parola, str):
        return jsonify(hata="Geçersiz istek"), 400
    if not kullanici_adi or not parola:
        return jsonify(hata="Kullanıcı adı ve parola gerekli"), 400
    ad = uzun_alan(kullanici_adi=kullanici_adi, parola=parola)
    if ad:
        return uzunluk_hatasi(ad)

    conn = get_db()
    satir = conn.execute(
        "SELECT id, parola_hash, rol FROM kullanici WHERE kullanici_adi = ?",
        (kullanici_adi,),
    ).fetchone()

    # Kullanici yoksa da parola yanlissa da ayni mesaj: kullanici sayimini onler.
    if satir is None or not check_password_hash(satir["parola_hash"], parola):
        conn.close()
        return jsonify(hata="Kullanıcı adı veya parola hatalı"), 401

    jeton = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO oturum (jeton_hash, kullanici_id, bitis_zamani) "
        "VALUES (?, ?, datetime('now', '+8 hours'))",
        (jeton_ozeti(jeton), satir["id"]),
    )
    conn.commit()
    conn.close()

    session.clear()
    session["jeton"] = jeton
    return jsonify(mesaj="Giriş başarılı", rol=satir["rol"])


@app.post("/cikis")
def cikis():
    jeton = session.get("jeton")
    if jeton:
        conn = get_db()
        conn.execute("DELETE FROM oturum WHERE jeton_hash = ?", (jeton_ozeti(jeton),))
        conn.commit()
        conn.close()
    session.clear()
    return jsonify(mesaj="Çıkış yapıldı")


@app.get("/")
def anasayfa():
    # Arayuz statik dosya; kok adres ona yonlendirir. Veri sunmaz, oturum gerekmez.
    return redirect("/static/index.html")


@app.get("/ben")
@giris_gerekli
def ben():
    return jsonify(
        id=g.kullanici["id"],
        kullanici_adi=g.kullanici["kullanici_adi"],
        rol=g.kullanici["rol"],
    )


@app.post("/iha")
@rol_gerekli("uretim")
def iha_ekle():
    veri = request.get_json(silent=True) or {}
    seri_no = veri.get("seri_no", "")
    model = veri.get("model", "")

    if (not isinstance(seri_no, str) or not isinstance(model, str)
            or not seri_no.strip() or not model.strip()):
        return jsonify(hata="Seri no ve model gerekli"), 400
    # Seri no buyuk harfe cevrilir: 'qd-26001' ile 'QD-26001' ayni IHA'dir.
    # (Veritabaninda da UNIQUE ... COLLATE NOCASE var; asil garanti orasi.)
    seri_no = seri_no.strip().upper()
    model = model.strip()
    ad = uzun_alan(seri_no=seri_no, model=model)
    if ad:
        return uzunluk_hatasi(ad)

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO iha (seri_no, model, olusturan_id) VALUES (?, ?, ?)",
            (seri_no, model, g.kullanici["id"]),
        )
        iha_id = cur.lastrowid
        # IHA kaydi ve gecmis kaydi atomik: ya ikisi birden yazilir, ya hicbiri.
        conn.execute(
            "INSERT INTO olay_gecmisi (kullanici_id, kayit_turu, kayit_id, yeni_durum, aciklama) "
            "VALUES (?, 'iha', ?, 'kayitli', 'IHA kaydedildi')",
            (g.kullanici["id"], iha_id),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return jsonify(hata="Bu seri numarası zaten kayıtlı"), 409
    finally:
        conn.close()

    return jsonify(id=iha_id, seri_no=seri_no, model=model), 201


PARCALAR = ("motor", "govde", "civata", "kamera", "fc", "esc", "diger")


ACIK_ARIZA_MESAJI = "Bu parça için henüz sonuçlanmamış bir arıza var; yenisi açılamaz"


@app.post("/iha/<int:iha_id>/ariza")
@rol_gerekli("uretim")
def ariza_ac(iha_id):
    veri = request.get_json(silent=True) or {}
    parca = veri.get("parca", "")
    aciklama = veri.get("aciklama", "")

    if parca not in PARCALAR or not isinstance(aciklama, str) or not aciklama.strip():
        return jsonify(hata="Geçerli bir parça seçin ve açıklama yazın"), 400
    if uzun_alan(aciklama=aciklama.strip()):
        return uzunluk_hatasi("aciklama")

    conn = get_db()
    try:
        iha = conn.execute("SELECT id FROM iha WHERE id = ?", (iha_id,)).fetchone()
        if iha is None:
            return jsonify(hata="İHA bulunamadı"), 404

        # Ayni parcada henuz sonuclanmamis (onaylanmamis) ariza varken yenisi acilamaz.
        # Asil garanti schema.sql'deki kismi UNIQUE indeks (yarisa dayanikli); bu kontrol
        # hem anlasilir mesaj verir hem eski kurulmus veritabanlarinda da calisir.
        acik = conn.execute(
            "SELECT 1 FROM ariza WHERE iha_id = ? AND parca = ? AND durum <> 'onaylandi'",
            (iha_id, parca),
        ).fetchone()
        if acik is not None:
            return jsonify(hata=ACIK_ARIZA_MESAJI), 409

        try:
            cur = conn.execute(
                "INSERT INTO ariza (iha_id, parca, aciklama, acan_id) VALUES (?, ?, ?, ?)",
                (iha_id, parca, aciklama.strip(), g.kullanici["id"]),
            )
        except sqlite3.IntegrityError:
            return jsonify(hata=ACIK_ARIZA_MESAJI), 409
        ariza_id = cur.lastrowid
        conn.execute(
            "INSERT INTO olay_gecmisi (kullanici_id, kayit_turu, kayit_id, yeni_durum, aciklama) "
            "VALUES (?, 'ariza', ?, 'acildi', ?)",
            (g.kullanici["id"], ariza_id, f"Ariza acildi: {parca}"),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify(id=ariza_id, iha_id=iha_id, parca=parca, durum="acildi"), 201


SONUCLAR = ("duzeltildi", "parca_degisti", "sorun_bulunamadi", "duzeltilemedi")
MUDAHALE_ACIK_DURUMLAR = ("acildi", "rework")


@app.post("/ariza/<int:ariza_id>/mudahale")
@rol_gerekli("teknisyen")
def mudahale_ekle(ariza_id):
    veri = request.get_json(silent=True) or {}
    islem_notu = veri.get("islem_notu", "")
    sonuc = veri.get("sonuc", "")

    if (sonuc not in SONUCLAR or not isinstance(islem_notu, str)
            or not islem_notu.strip()):
        return jsonify(hata="Geçerli bir sonuç seçin ve işlem notu yazın"), 400
    if uzun_alan(islem_notu=islem_notu.strip()):
        return uzunluk_hatasi("islem_notu")

    conn = get_db()
    try:
        ariza = conn.execute(
            "SELECT id, durum FROM ariza WHERE id = ?", (ariza_id,)
        ).fetchone()
        if ariza is None:
            return jsonify(hata="Arıza bulunamadı"), 404

        eski_durum = ariza["durum"]
        if eski_durum not in MUDAHALE_ACIK_DURUMLAR:
            return jsonify(hata=f"Bu arıza şu an '{etiket(eski_durum)}' durumunda, müdahale eklenemez"), 409

        # Kosullu UPDATE: durum hala okudugumuz durumsa gecis yapilir.
        cur = conn.execute(
            "UPDATE ariza SET durum = 'onay_beklemede' WHERE id = ? AND durum = ?",
            (ariza_id, eski_durum),
        )
        if cur.rowcount == 0:
            conn.rollback()
            return jsonify(hata="Arıza durumu bu arada değişti"), 409

        cur = conn.execute(
            "INSERT INTO mudahale (ariza_id, teknisyen_id, islem_notu, sonuc) "
            "VALUES (?, ?, ?, ?)",
            (ariza_id, g.kullanici["id"], islem_notu.strip(), sonuc),
        )
        mudahale_id = cur.lastrowid

        # Gecmis iki satir: olayin kendisi (mudahale) ve arizanin durum gecisi (ariza).
        conn.execute(
            "INSERT INTO olay_gecmisi (kullanici_id, kayit_turu, kayit_id, aciklama) "
            "VALUES (?, 'mudahale', ?, ?)",
            (g.kullanici["id"], mudahale_id, f"Mudahale: {sonuc}"),
        )
        conn.execute(
            "INSERT INTO olay_gecmisi "
            "(kullanici_id, kayit_turu, kayit_id, eski_durum, yeni_durum, aciklama) "
            "VALUES (?, 'ariza', ?, ?, 'onay_beklemede', ?)",
            (g.kullanici["id"], ariza_id, eski_durum,
             f"Onaya gonderildi (mudahale {mudahale_id})"),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify(id=mudahale_id, ariza_id=ariza_id, durum="onay_beklemede"), 201


KARARLAR = ("onay", "ret")


@app.post("/ariza/<int:ariza_id>/karar")
@rol_gerekli("yetkili")
def karar_ver(ariza_id):
    veri = request.get_json(silent=True) or {}
    karar = veri.get("karar", "")
    gerekce = veri.get("gerekce")

    if karar not in KARARLAR:
        return jsonify(hata="Karar 'onay' veya 'ret' olmalı"), 400
    if gerekce is not None and not isinstance(gerekce, str):
        return jsonify(hata="Gerekçe metin olmalı"), 400
    if isinstance(gerekce, str):
        gerekce = gerekce.strip() or None
    if karar == "ret" and gerekce is None:
        return jsonify(hata="Ret için gerekçe zorunlu"), 400
    if gerekce is not None and uzun_alan(gerekce=gerekce):
        return uzunluk_hatasi("gerekce")

    conn = get_db()
    try:
        ariza = conn.execute(
            "SELECT id, durum FROM ariza WHERE id = ?", (ariza_id,)
        ).fetchone()
        if ariza is None:
            return jsonify(hata="Arıza bulunamadı"), 404
        if ariza["durum"] != "onay_beklemede":
            return jsonify(hata=f"Bu arıza şu an '{etiket(ariza['durum'])}' durumunda, karar verilemez"), 409

        # Karar, istemciden gelen bir id'ye degil, arizanin EN SON mudahalesine baglanir.
        # onay_beklemede durumu bu mudahalenin karari henuz verilmedigini garanti eder.
        mudahale = conn.execute(
            "SELECT id FROM mudahale WHERE ariza_id = ? ORDER BY id DESC LIMIT 1",
            (ariza_id,),
        ).fetchone()
        if mudahale is None:
            return jsonify(hata="Karar verilecek müdahale bulunamadı"), 409
        mudahale_id = mudahale["id"]

        yeni_durum = "onaylandi" if karar == "onay" else "rework"

        cur = conn.execute(
            "UPDATE ariza SET durum = ? WHERE id = ? AND durum = 'onay_beklemede'",
            (yeni_durum, ariza_id),
        )
        if cur.rowcount == 0:
            conn.rollback()
            return jsonify(hata="Arıza durumu bu arada değişti"), 409

        try:
            cur = conn.execute(
                "INSERT INTO karar (mudahale_id, yetkili_id, karar, gerekce) "
                "VALUES (?, ?, ?, ?)",
                (mudahale_id, g.kullanici["id"], karar, gerekce),
            )
        except sqlite3.IntegrityError:
            conn.rollback()
            return jsonify(hata="Bu müdahale için karar zaten verilmiş"), 409
        karar_id = cur.lastrowid

        aciklama = f"Karar: {karar} (mudahale {mudahale_id})"
        if gerekce:
            aciklama += f", Gerekce: {gerekce}"

        conn.execute(
            "INSERT INTO olay_gecmisi (kullanici_id, kayit_turu, kayit_id, aciklama) "
            "VALUES (?, 'karar', ?, ?)",
            (g.kullanici["id"], karar_id, aciklama),
        )
        conn.execute(
            "INSERT INTO olay_gecmisi "
            "(kullanici_id, kayit_turu, kayit_id, eski_durum, yeni_durum, aciklama) "
            "VALUES (?, 'ariza', ?, 'onay_beklemede', ?, ?)",
            (g.kullanici["id"], ariza_id, yeni_durum,
             f"Karar {karar_id}: {karar}"),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify(id=karar_id, ariza_id=ariza_id, mudahale_id=mudahale_id,
                   durum=yeni_durum), 201




@app.get("/iha/<int:iha_id>")
@giris_gerekli
def iha_detay(iha_id):
    conn = get_db()
    try:
        iha = conn.execute(
            "SELECT id, seri_no, model, olusturulma_zamani, durum "
            "FROM iha_durum_v WHERE id = ?",
            (iha_id,),
        ).fetchone()
        if iha is None:
            return jsonify(hata="İHA bulunamadı"), 404

        arizalar = conn.execute(
            "SELECT a.id, a.parca, a.aciklama, a.durum, a.acilis_zamani, "
            "       u.kullanici_adi AS acan "
            "FROM ariza a JOIN kullanici u ON u.id = a.acan_id "
            "WHERE a.iha_id = ? ORDER BY a.id",
            (iha_id,),
        ).fetchall()

        # Her mudahale kendi kararıyla (varsa) gelir; reddedilen turlar da listede kalir.
        mudahaleler = conn.execute(
            "SELECT m.id, m.ariza_id, m.islem_notu, m.sonuc, m.zaman, "
            "       t.kullanici_adi AS teknisyen, "
            "       k.karar, k.gerekce, k.zaman AS karar_zamani, "
            "       y.kullanici_adi AS yetkili "
            "FROM mudahale m "
            "JOIN ariza a ON a.id = m.ariza_id "
            "JOIN kullanici t ON t.id = m.teknisyen_id "
            "LEFT JOIN karar k ON k.mudahale_id = m.id "
            "LEFT JOIN kullanici y ON y.id = k.yetkili_id "
            "WHERE a.iha_id = ? ORDER BY m.id",
            (iha_id,),
        ).fetchall()
    finally:
        conn.close()

    sonuc = dict(iha)
    sonuc["arizalar"] = []
    for a in arizalar:
        kayit = dict(a)
        kayit["mudahaleler"] = [dict(m) for m in mudahaleler if m["ariza_id"] == a["id"]]
        sonuc["arizalar"].append(kayit)
    return jsonify(sonuc)

IHA_DURUMLARI = ("arizasiz", "rework", "onay_beklemede", "tamamlandi")


def iha_filtresi(ara, durum):
    """Liste ve CSV raporu ayni filtreyi kullansin diye tek yerde tutulur.

    (WHERE'e eklenecek metin, ? degerleri) dondurur. Metne yalnizca SABIT parcalar
    eklenir; kullanicidan gelen deger her zaman ? ile ayri gider (SQL enjeksiyonu yok).
    Sorgudaki sutun adlari iha_durum_v'ninkilerdir (seri_no, model, durum).
    """
    kosul = ""
    parametreler = []
    if ara:
        kosul += (" AND (instr(lower(seri_no), lower(?)) > 0"
                  " OR instr(lower(model), lower(?)) > 0)")
        parametreler.extend([ara, ara])
    if durum:
        kosul += " AND durum = ?"
        parametreler.append(durum)
    return kosul, parametreler


@app.get("/iha")
@giris_gerekli
def iha_listele():
    ara = request.args.get("ara", "").strip()
    durum = request.args.get("durum", "").strip()

    if durum and durum not in IHA_DURUMLARI:
        return jsonify(hata="Geçersiz durum filtresi"), 400

    kosul, parametreler = iha_filtresi(ara, durum)
    sorgu = ("SELECT id, seri_no, model, olusturulma_zamani, durum "
             "FROM iha_durum_v WHERE 1 = 1" + kosul + " ORDER BY id DESC")

    conn = get_db()
    try:
        satirlar = conn.execute(sorgu, parametreler).fetchall()
    finally:
        conn.close()
    return jsonify(ihalar=[dict(s) for s in satirlar])

# ---------------------------------------------------------------------------
# Islem gecmisi: okunur metin
# ---------------------------------------------------------------------------

# Ekranda ve raporlarda okunur etiketler; veritabanindaki degerler degismez.
ETIKETLER = {
    "arizasiz": "Arızasız", "rework": "Rework", "onay_beklemede": "Onay bekliyor",
    "tamamlandi": "Tamamlandı", "acildi": "Açıldı", "onaylandi": "Onaylandı", "kayitli": "Kayıtlı",
    "motor": "Motor", "govde": "Gövde", "civata": "Cıvata", "kamera": "Kamera",
    "fc": "FC", "esc": "ESC", "diger": "Diğer",
    "duzeltildi": "Düzeltildi", "parca_degisti": "Parça değiştirildi",
    "sorun_bulunamadi": "Sorun bulunamadı", "duzeltilemedi": "Düzeltilemedi",
    "onay": "Onaylandı", "ret": "Reddedildi",
}


def etiket(deger):
    return ETIKETLER.get(deger, deger)


# Turkiye 2016'dan beri sabit UTC+3 kullaniyor (yaz/kis saati yok); ek paket gerekmez.
TURKIYE_SAATI = timezone(timedelta(hours=3))


def yerel_zaman(utc_metin):
    """'2026-10-29 21:52:35' (UTC, veritabani) -> '30.10.2026 00:52' (Turkiye saati)."""
    if not utc_metin:
        return ""
    try:
        d = datetime.strptime(utc_metin, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return utc_metin
    return d.astimezone(TURKIYE_SAATI).strftime("%d.%m.%Y %H:%M")


def olay_metni(s):
    """Bir olay satirini kullanicinin okuyacagi tek cumleye cevirir (kod ve numara yok).

    Veritabaninda saklanan 'aciklama' metnine dokunulmaz (denetim izi oldugu gibi kalir);
    okunur metin, olayin bagli oldugu kayitlardan gosterim aninda uretilir.
    """
    tur = s["kayit_turu"]
    parca = etiket(s["parca"]) if s["parca"] else "Bilinmeyen parça"
    if tur == "iha":
        return "İHA kaydedildi"
    if tur == "ariza":
        return {
            "acildi": f"{parca} arızası açıldı",
            "onay_beklemede": f"{parca} arızası onaya gönderildi",
            "onaylandi": f"{parca} arızası onaylandı",
            "rework": f"{parca} arızası reddedildi, yeniden rework aşamasına döndü",
        }.get(s["yeni_durum"], f"{parca} arızası güncellendi")
    if tur == "mudahale":
        return f"{parca} arızasına müdahale yapıldı: {etiket(s['sonuc'])}"
    if tur == "karar":
        metin = f"{parca} arızası için karar: {etiket(s['karar'])}"
        if s["gerekce"]:
            metin += f". Gerekçe: {s['gerekce']}"
        return metin
    return s["aciklama"]


# kayit_id cok bicimli oldugu icin (FK yok) her olay, turune gore dogru kayda baglanir:
#   iha -> iha | ariza -> ariza -> iha | mudahale -> mudahale -> ariza -> iha
#   karar -> karar -> mudahale -> ariza -> iha
# :iha bos (NULL) ise tum olaylar, doluysa yalnizca o IHA'nin olaylari gelir.
GECMIS_SORGUSU = """
SELECT o.id, o.zaman, u.kullanici_adi AS kullanici, o.kayit_turu, o.kayit_id,
       o.eski_durum, o.yeni_durum, o.aciklama,
       i.id AS iha_id, i.seri_no, a.parca, m.sonuc, k.karar, k.gerekce
FROM olay_gecmisi o
JOIN kullanici u ON u.id = o.kullanici_id
LEFT JOIN karar k    ON o.kayit_turu = 'karar' AND k.id = o.kayit_id
LEFT JOIN mudahale m ON m.id = CASE o.kayit_turu
                                   WHEN 'mudahale' THEN o.kayit_id
                                   WHEN 'karar'    THEN k.mudahale_id END
LEFT JOIN ariza a    ON a.id = CASE o.kayit_turu
                                   WHEN 'ariza'    THEN o.kayit_id
                                   WHEN 'mudahale' THEN m.ariza_id
                                   WHEN 'karar'    THEN m.ariza_id END
LEFT JOIN iha i      ON i.id = CASE o.kayit_turu
                                   WHEN 'iha' THEN o.kayit_id
                                   ELSE a.iha_id END
WHERE :iha IS NULL OR i.id = :iha
ORDER BY o.zaman, o.id
"""


def gecmis_satirlari(conn, iha_id=None):
    return conn.execute(GECMIS_SORGUSU, {"iha": iha_id}).fetchall()


@app.get("/iha/<int:iha_id>/gecmis")
@giris_gerekli
def iha_gecmis(iha_id):
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM iha WHERE id = ?", (iha_id,)).fetchone() is None:
            return jsonify(hata="İHA bulunamadı"), 404
        satirlar = gecmis_satirlari(conn, iha_id)
    finally:
        conn.close()
    return jsonify(gecmis=[{**dict(s), "metin": olay_metni(s)} for s in satirlar])


# ---------------------------------------------------------------------------
# Bekleyen is ozeti (uygulama ici bildirim seridi)
# ---------------------------------------------------------------------------
# Her rol yalnizca kendi aksiyonunu bekleyen arizalari gorur. 'uretim' icin
# bekleyen is yoktur. Veri zaten giris yapmis herkesin /iha uzerinden gorebildigi
# bilgidir; yeni bir yetki acilmaz.
BEKLEYEN_DURUMLAR = {
    "yetkili": ("onay_beklemede",),
    "teknisyen": ("acildi", "rework"),
}
OZET_LIMIT = 8


@app.get("/ozet")
@giris_gerekli
def ozet():
    durumlar = BEKLEYEN_DURUMLAR.get(g.kullanici["rol"], ())
    if not durumlar:
        return jsonify(rol=g.kullanici["rol"], toplam=0, bekleyen=[])
    yer = ",".join("?" for _ in durumlar)  # yalnizca sabit sayida '?' ; deger birlestirilmez
    conn = get_db()
    try:
        toplam = conn.execute(
            f"SELECT COUNT(*) FROM ariza WHERE durum IN ({yer})", durumlar
        ).fetchone()[0]
        satirlar = conn.execute(
            "SELECT a.id AS ariza_id, a.iha_id, i.seri_no, a.parca "
            "FROM ariza a JOIN iha i ON i.id = a.iha_id "
            f"WHERE a.durum IN ({yer}) ORDER BY a.id LIMIT ?",
            (*durumlar, OZET_LIMIT),
        ).fetchall()
    finally:
        conn.close()
    return jsonify(rol=g.kullanici["rol"], toplam=toplam, bekleyen=[dict(s) for s in satirlar])


# ---------------------------------------------------------------------------
# CSV raporlari (yalnizca 'yetkili')
# ---------------------------------------------------------------------------

def csv_hucre(deger):
    """Hucre degerini CSV'ye guvenle yazilacak metne cevirir.

    Excel, '=', '+', '-', '@' (ve sekme / satir basi) ile baslayan hucreyi FORMUL sayar.
    Bir ariza aciklamasi '=HYPERLINK(...)' ile baslarsa rapor acilinca calisabilir
    (CSV enjeksiyonu). Basina ' koymak hucreyi duz metne cevirir.
    """
    if deger is None:
        return ""
    metin = str(deger)
    if metin and metin[0] in "=+-@\t\r":
        return "'" + metin
    return metin


def dosya_adi_parcasi(metin):
    """Kullanici girdisini (seri no) dosya adinda guvenle kullanmak icin sadelestirir.

    Aksi halde seri numarasindaki tirnak ya da ; Content-Disposition basligini bozabilir.
    """
    return re.sub(r"[^A-Za-z0-9._-]", "_", metin)


def csv_yaniti(dosya_oneki, basliklar, satirlar):
    """Satirlari CSV'ye cevirip tarayicinin INDIRECEGI bir yanit dondurur.

    - delimiter=';'   : Turkce Excel'de liste ayraci noktali virgul.
    - BOM (dosya basinda UTF-8 isareti): Excel, UTF-8 oldugunu bundan anlar; yoksa Turkce harfler bozulur.
    - csv.writer      : icinde ; " ya da satir sonu olan metinleri kendisi tirnaklar.
    """
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";", lineterminator="\r\n")
    yazici.writerow(basliklar)
    for satir in satirlar:
        yazici.writerow([csv_hucre(h) for h in satir])
    damga = datetime.now(TURKIYE_SAATI).strftime("%Y%m%d-%H%M")
    return Response(
        "\ufeff" + cikti.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{dosya_oneki}-{damga}.csv"'},
    )


def gecmis_csv(satirlar, dosya_oneki):
    basliklar = ["Zaman", "Seri no", "Personel", "Açıklama", "Eski durum", "Yeni durum"]
    veri = [(yerel_zaman(s["zaman"]), s["seri_no"], s["kullanici"], olay_metni(s),
             etiket(s["eski_durum"]), etiket(s["yeni_durum"]))
            for s in satirlar]
    return csv_yaniti(dosya_oneki, basliklar, veri)


@app.get("/rapor/arizalar.csv")
@rol_gerekli("yetkili")
def rapor_arizalar():
    ara = request.args.get("ara", "").strip()
    durum = request.args.get("durum", "").strip()
    if durum and durum not in IHA_DURUMLARI:
        return jsonify(hata="Geçersiz durum filtresi"), 400

    kosul, parametreler = iha_filtresi(ara, durum)
    # Filtre IC sorguda, IHA'ya uygulanir; sonra arizalar LEFT JOIN ile baglanir.
    # LEFT JOIN: arizasi olmayan IHA da rapordan dusmez (ariza sutunlari bos gelir).
    sorgu = (
        "SELECT v.seri_no, v.model, v.durum, a.parca, a.durum, a.aciklama, "
        "       u.kullanici_adi, a.acilis_zamani, "
        "       CASE WHEN a.id IS NULL THEN NULL "
        "            ELSE (SELECT COUNT(*) FROM mudahale m WHERE m.ariza_id = a.id) END "
        "FROM (SELECT id, seri_no, model, durum FROM iha_durum_v WHERE 1 = 1" + kosul + ") v "
        "LEFT JOIN ariza a ON a.iha_id = v.id "
        "LEFT JOIN kullanici u ON u.id = a.acan_id "
        "ORDER BY v.id DESC, a.id"
    )
    conn = get_db()
    try:
        satirlar = conn.execute(sorgu, parametreler).fetchall()
    finally:
        conn.close()

    basliklar = ["Seri no", "Model", "İHA durumu", "Parça", "Arıza durumu",
                 "Arıza açıklaması", "Personel", "Açılış", "Müdahale sayısı"]
    veri = [(s[0], s[1], etiket(s[2]), etiket(s[3]), etiket(s[4]), s[5], s[6],
             yerel_zaman(s[7]), s[8])
            for s in satirlar]
    return csv_yaniti("ariza-raporu", basliklar, veri)


@app.get("/rapor/gecmis.csv")
@rol_gerekli("yetkili")
def rapor_gecmis():
    conn = get_db()
    try:
        satirlar = gecmis_satirlari(conn)
    finally:
        conn.close()
    return gecmis_csv(satirlar, "islem-gecmisi")


@app.get("/iha/<int:iha_id>/gecmis.csv")
@rol_gerekli("yetkili")
def iha_gecmis_csv(iha_id):
    conn = get_db()
    try:
        iha = conn.execute("SELECT seri_no FROM iha WHERE id = ?", (iha_id,)).fetchone()
        if iha is None:
            return jsonify(hata="İHA bulunamadı"), 404
        satirlar = gecmis_satirlari(conn, iha_id)
    finally:
        conn.close()
    return gecmis_csv(satirlar, "islem-gecmisi-" + dosya_adi_parcasi(iha["seri_no"]))
