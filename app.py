import hashlib
import os
import secrets
import sqlite3
from functools import wraps

from flask import Flask, g, request, session, jsonify, redirect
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


def uzunluk_hatasi(ad):
    return jsonify(hata=f"{ad} en fazla {SINIRLAR[ad]} karakter olabilir"), 400


@app.errorhandler(413)
def govde_cok_buyuk(_hata):
    return jsonify(hata="Istek govdesi cok buyuk"), 413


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
            return jsonify(hata="Giris gerekli"), 401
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
                return jsonify(hata="Bu islem icin yetkin yok"), 403
            return f(*args, **kwargs)
        return giris_gerekli(kontrol)
    return dekorator


@app.post("/giris")
def giris():
    veri = request.get_json(silent=True) or {}
    kullanici_adi = veri.get("kullanici_adi", "")
    parola = veri.get("parola", "")

    if not isinstance(kullanici_adi, str) or not isinstance(parola, str):
        return jsonify(hata="Gecersiz istek"), 400
    if not kullanici_adi or not parola:
        return jsonify(hata="Kullanici adi ve parola gerekli"), 400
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
        return jsonify(hata="Kullanici adi veya parola hatali"), 401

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
    return jsonify(mesaj="Giris basarili", rol=satir["rol"])


@app.post("/cikis")
def cikis():
    jeton = session.get("jeton")
    if jeton:
        conn = get_db()
        conn.execute("DELETE FROM oturum WHERE jeton_hash = ?", (jeton_ozeti(jeton),))
        conn.commit()
        conn.close()
    session.clear()
    return jsonify(mesaj="Cikis yapildi")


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
        return jsonify(hata="seri_no ve model gerekli"), 400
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
        return jsonify(hata="Bu seri numarasi zaten kayitli"), 409
    finally:
        conn.close()

    return jsonify(id=iha_id, seri_no=seri_no, model=model), 201


PARCALAR = ("motor", "govde", "civata", "kamera", "fc", "esc", "diger")


@app.post("/iha/<int:iha_id>/ariza")
@rol_gerekli("uretim")
def ariza_ac(iha_id):
    veri = request.get_json(silent=True) or {}
    parca = veri.get("parca", "")
    aciklama = veri.get("aciklama", "")

    if parca not in PARCALAR or not isinstance(aciklama, str) or not aciklama.strip():
        return jsonify(hata="Gecerli parca ve aciklama gerekli"), 400
    if uzun_alan(aciklama=aciklama.strip()):
        return uzunluk_hatasi("aciklama")

    conn = get_db()
    try:
        iha = conn.execute("SELECT id FROM iha WHERE id = ?", (iha_id,)).fetchone()
        if iha is None:
            return jsonify(hata="IHA bulunamadi"), 404

        cur = conn.execute(
            "INSERT INTO ariza (iha_id, parca, aciklama, acan_id) VALUES (?, ?, ?, ?)",
            (iha_id, parca, aciklama.strip(), g.kullanici["id"]),
        )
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
        return jsonify(hata="Gecerli sonuc ve islem_notu gerekli"), 400
    if uzun_alan(islem_notu=islem_notu.strip()):
        return uzunluk_hatasi("islem_notu")

    conn = get_db()
    try:
        ariza = conn.execute(
            "SELECT id, durum FROM ariza WHERE id = ?", (ariza_id,)
        ).fetchone()
        if ariza is None:
            return jsonify(hata="Ariza bulunamadi"), 404

        eski_durum = ariza["durum"]
        if eski_durum not in MUDAHALE_ACIK_DURUMLAR:
            return jsonify(hata=f"Bu durumda ({eski_durum}) mudahale eklenemez"), 409

        # Kosullu UPDATE: durum hala okudugumuz durumsa gecis yapilir.
        cur = conn.execute(
            "UPDATE ariza SET durum = 'onay_beklemede' WHERE id = ? AND durum = ?",
            (ariza_id, eski_durum),
        )
        if cur.rowcount == 0:
            conn.rollback()
            return jsonify(hata="Ariza durumu bu arada degisti"), 409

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
        return jsonify(hata="karar 'onay' veya 'ret' olmali"), 400
    if gerekce is not None and not isinstance(gerekce, str):
        return jsonify(hata="gerekce metin olmali"), 400
    if isinstance(gerekce, str):
        gerekce = gerekce.strip() or None
    if karar == "ret" and gerekce is None:
        return jsonify(hata="Ret icin gerekce zorunlu"), 400
    if gerekce is not None and uzun_alan(gerekce=gerekce):
        return uzunluk_hatasi("gerekce")

    conn = get_db()
    try:
        ariza = conn.execute(
            "SELECT id, durum FROM ariza WHERE id = ?", (ariza_id,)
        ).fetchone()
        if ariza is None:
            return jsonify(hata="Ariza bulunamadi"), 404
        if ariza["durum"] != "onay_beklemede":
            return jsonify(hata=f"Bu durumda ({ariza['durum']}) karar verilemez"), 409

        # Karar, istemciden gelen bir id'ye degil, arizanin EN SON mudahalesine baglanir.
        # onay_beklemede durumu bu mudahalenin karari henuz verilmedigini garanti eder.
        mudahale = conn.execute(
            "SELECT id FROM mudahale WHERE ariza_id = ? ORDER BY id DESC LIMIT 1",
            (ariza_id,),
        ).fetchone()
        if mudahale is None:
            return jsonify(hata="Karar verilecek mudahale bulunamadi"), 409
        mudahale_id = mudahale["id"]

        yeni_durum = "onaylandi" if karar == "onay" else "rework"

        cur = conn.execute(
            "UPDATE ariza SET durum = ? WHERE id = ? AND durum = 'onay_beklemede'",
            (yeni_durum, ariza_id),
        )
        if cur.rowcount == 0:
            conn.rollback()
            return jsonify(hata="Ariza durumu bu arada degisti"), 409

        try:
            cur = conn.execute(
                "INSERT INTO karar (mudahale_id, yetkili_id, karar, gerekce) "
                "VALUES (?, ?, ?, ?)",
                (mudahale_id, g.kullanici["id"], karar, gerekce),
            )
        except sqlite3.IntegrityError:
            conn.rollback()
            return jsonify(hata="Bu mudahale icin karar zaten verilmis"), 409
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
            return jsonify(hata="IHA bulunamadi"), 404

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


@app.get("/iha")
@giris_gerekli
def iha_listele():
    ara = request.args.get("ara", "").strip()
    durum = request.args.get("durum", "").strip()

    if durum and durum not in IHA_DURUMLARI:
        return jsonify(hata="Gecersiz durum filtresi"), 400

    sorgu = ("SELECT id, seri_no, model, olusturulma_zamani, durum "
             "FROM iha_durum_v WHERE 1 = 1")
    parametreler = []
    if ara:
        sorgu += (" AND (instr(lower(seri_no), lower(?)) > 0"
                  " OR instr(lower(model), lower(?)) > 0)")
        parametreler.extend([ara, ara])
    if durum:
        sorgu += " AND durum = ?"
        parametreler.append(durum)
    sorgu += " ORDER BY id DESC"

    conn = get_db()
    try:
        satirlar = conn.execute(sorgu, parametreler).fetchall()
    finally:
        conn.close()
    return jsonify(ihalar=[dict(s) for s in satirlar])

GECMIS_SORGUSU = """
SELECT o.id, o.zaman, u.kullanici_adi AS kullanici, o.kayit_turu, o.kayit_id,
       o.eski_durum, o.yeni_durum, o.aciklama
FROM olay_gecmisi o
JOIN kullanici u ON u.id = o.kullanici_id
WHERE (o.kayit_turu = 'iha' AND o.kayit_id = :iha)
   OR (o.kayit_turu = 'ariza' AND o.kayit_id IN (
         SELECT id FROM ariza WHERE iha_id = :iha))
   OR (o.kayit_turu = 'mudahale' AND o.kayit_id IN (
         SELECT m.id FROM mudahale m JOIN ariza a ON a.id = m.ariza_id
         WHERE a.iha_id = :iha))
   OR (o.kayit_turu = 'karar' AND o.kayit_id IN (
         SELECT k.id FROM karar k
         JOIN mudahale m ON m.id = k.mudahale_id
         JOIN ariza a ON a.id = m.ariza_id
         WHERE a.iha_id = :iha))
ORDER BY o.zaman, o.id
"""


@app.get("/iha/<int:iha_id>/gecmis")
@giris_gerekli
def iha_gecmis(iha_id):
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM iha WHERE id = ?", (iha_id,)).fetchone() is None:
            return jsonify(hata="IHA bulunamadi"), 404
        satirlar = conn.execute(GECMIS_SORGUSU, {"iha": iha_id}).fetchall()
    finally:
        conn.close()
    return jsonify(gecmis=[dict(s) for s in satirlar])