import os
import sqlite3

import db

SEMA_YOLU = os.path.join(db.KLASOR, "schema.sql")


def tablo_sayisi():
    conn = sqlite3.connect(db.DB_YOLU)
    n = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
    ).fetchone()[0]
    conn.close()
    return n


def main():
    # Dosya var ve icinde tablo varsa uzerine yazmayiz (veri kaybi olmasin).
    # Dosya var ama bossa (ornegin seed.py yanlis sirada calistirildiysa) kurulum devam eder.
    if os.path.exists(db.DB_YOLU):
        if tablo_sayisi() > 0:
            print(f"{db.DB_YOLU} zaten kurulu. Temiz kurulum icin once test.db dosyasini sil.")
            raise SystemExit(1)

    with open(SEMA_YOLU, encoding="utf-8") as f:
        sema = f.read()

    conn = db.get_db()
    conn.executescript(sema)

    for tur in ("table", "trigger"):
        adlar = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = ? "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name",
                (tur,),
            )
        ]
        print(f"{tur}: {', '.join(adlar)}")
    conn.close()
    print("tamam")


if __name__ == "__main__":
    main()
