-- IHA durumu saklanmaz, arizalardan turetilir. En kotu durum kazanir:
-- arizasiz -> rework (acik ariza var) -> onay_beklemede -> tamamlandi (hepsi onaylandi).
CREATE VIEW IF NOT EXISTS iha_durum_v AS
SELECT
    i.id,
    i.seri_no,
    i.model,
    i.olusturulma_zamani,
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
CREATE INDEX IF NOT EXISTS idx_mudahale_ariza ON mudahale(ariza_id);
CREATE INDEX IF NOT EXISTS idx_olay_kayit ON olay_gecmisi(kayit_turu, kayit_id);
