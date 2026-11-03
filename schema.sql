-- SKYDAGGER IHA bakim / rework takip sistemi - veritabani semasi
-- Tablo sirasi onemli: FK hedefleri once olusturulmali.
-- NOT: foreign_keys PRAGMA'si baglanti basina gecerlidir.
-- Python'da her baglanti acilisinda tekrar calistirilmalidir (db.py bunu yapar).

PRAGMA foreign_keys = ON;

CREATE TABLE kullanici (
    id            INTEGER PRIMARY KEY,
    kullanici_adi TEXT NOT NULL UNIQUE,
    parola_hash   TEXT NOT NULL,
    rol           TEXT NOT NULL CHECK (rol IN ('uretim', 'teknisyen', 'yetkili'))
);

-- Sunucu tarafli oturumlar. Jetonun kendisi degil SHA-256 ozeti saklanir;
-- veritabani sizsa bile ozetten gecerli cerez uretilemez.
CREATE TABLE oturum (
    jeton_hash         TEXT PRIMARY KEY,
    kullanici_id       INTEGER NOT NULL REFERENCES kullanici(id),
    olusturulma_zamani TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    bitis_zamani       TEXT NOT NULL
);

-- IHA durumu bilerek saklanmiyor: ariza durumlarindan turetilir (view veya sorgu ile).
CREATE TABLE iha (
    id                 INTEGER PRIMARY KEY,
    -- COLLATE NOCASE: buyuk/kucuk harf farki yok sayilir, 'qd-26001' ile 'QD-26001' cakisir.
    -- Kural uygulamada degil veritabaninda tutulur; API'yi atlayan SQL de ayni kurala takilir.
    seri_no            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    model              TEXT NOT NULL,
    olusturulma_zamani TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    olusturan_id       INTEGER NOT NULL REFERENCES kullanici(id)
);

CREATE TABLE ariza (
    id            INTEGER PRIMARY KEY,
    iha_id        INTEGER NOT NULL REFERENCES iha(id),
    parca         TEXT NOT NULL CHECK (parca IN ('motor', 'govde', 'civata', 'kamera', 'fc', 'esc', 'diger')),
    aciklama      TEXT NOT NULL,
    durum         TEXT NOT NULL DEFAULT 'acildi' CHECK (durum IN ('acildi', 'rework', 'onay_beklemede', 'onaylandi')),
    acan_id       INTEGER NOT NULL REFERENCES kullanici(id),
    acilis_zamani TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Her rework turu ayri satirdir; eski turlar ezilmez.
CREATE TABLE mudahale (
    id           INTEGER PRIMARY KEY,
    ariza_id     INTEGER NOT NULL REFERENCES ariza(id),
    teknisyen_id INTEGER NOT NULL REFERENCES kullanici(id),
    islem_notu   TEXT NOT NULL,
    sonuc        TEXT NOT NULL CHECK (sonuc IN ('duzeltildi', 'parca_degisti', 'sorun_bulunamadi', 'duzeltilemedi')),
    zaman        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Bir mudahaleye en fazla bir karar (UNIQUE). Ret ise gerekce dolu olmali.
CREATE TABLE karar (
    id          INTEGER PRIMARY KEY,
    mudahale_id INTEGER NOT NULL UNIQUE REFERENCES mudahale(id),
    yetkili_id  INTEGER NOT NULL REFERENCES kullanici(id),
    karar       TEXT NOT NULL CHECK (karar IN ('onay', 'ret')),
    gerekce     TEXT,
    zaman       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (karar = 'onay' OR (gerekce IS NOT NULL AND length(trim(gerekce)) > 0))
);

-- Yalnizca eklenen (append-only) denetim kaydi.
-- kayit_id icin FK yok (cok bicimli baglanti); varlik kontrolu kodda yapilir.
-- kayit_turu -> kayit_id: iha->iha.id, ariza->ariza.id, mudahale->mudahale.id, karar->karar.id.
-- Arizanin durum gecisi 'ariza' satiri olarak yazilir (eski_durum/yeni_durum dolu).
-- Mudahale ve karar satirlarinda durum alanlari bos birakilir.
CREATE TABLE olay_gecmisi (
    id           INTEGER PRIMARY KEY,
    kullanici_id INTEGER NOT NULL REFERENCES kullanici(id),
    kayit_turu   TEXT NOT NULL CHECK (kayit_turu IN ('iha', 'ariza', 'mudahale', 'karar')),
    kayit_id     INTEGER NOT NULL,
    eski_durum   TEXT,
    yeni_durum   TEXT,
    aciklama     TEXT,
    zaman        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TRIGGER olay_gecmisi_update_engel
BEFORE UPDATE ON olay_gecmisi
BEGIN
    SELECT RAISE(ABORT, 'olay_gecmisi degistirilemez');
END;

CREATE TRIGGER olay_gecmisi_delete_engel
BEFORE DELETE ON olay_gecmisi
BEGIN
    SELECT RAISE(ABORT, 'olay_gecmisi tablosundan kayit silinemez');
END;


CREATE VIEW IF NOT EXISTS iha_durum_v AS
SELECT i.id, i.seri_no, i.model, i.olusturulma_zamani,
    CASE
        WHEN COUNT(a.id) = 0 THEN 'arizasiz'
        WHEN SUM(a.durum IN ('acildi', 'rework')) > 0 THEN 'rework'
        WHEN SUM(a.durum = 'onay_beklemede') > 0 THEN 'onay_beklemede'
        ELSE 'tamamlandi'
    END AS durum
FROM iha i
LEFT JOIN ariza a ON a.iha_id = i.id
GROUP BY i.id;

CREATE INDEX IF NOT EXISTS idx_ariza_iha ON ariza(iha_id);
-- Ayni IHA'nin ayni parcasinda ayni anda yalnizca bir ACIK (onaylanmamis) ariza olabilir.
-- Onaylanan ariza kapanmis sayilir; sonra ayni parca icin yeni ariza acilabilir.
CREATE UNIQUE INDEX IF NOT EXISTS uq_ariza_acik ON ariza(iha_id, parca) WHERE durum <> 'onaylandi';
CREATE INDEX IF NOT EXISTS idx_mudahale_ariza ON mudahale(ariza_id);
CREATE INDEX IF NOT EXISTS idx_olay_kayit ON olay_gecmisi(kayit_turu, kayit_id);
