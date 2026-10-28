import os
import sqlite3

# Yol, bu dosyanin bulundugu klasore gore sabitlenir.
# Boylece komutu hangi klasorden calistirirsan calistir ayni test.db kullanilir.
KLASOR = os.path.dirname(os.path.abspath(__file__))
DB_YOLU = os.path.join(KLASOR, "test.db")


def get_db():
    conn = sqlite3.connect(DB_YOLU)
    # SQLite'ta FK kontrolu varsayilan kapali ve baglanti basinadir.
    conn.execute("PRAGMA foreign_keys = ON")
    # Satirlara sutun adiyla erisim: satir["rol"]
    conn.row_factory = sqlite3.Row
    return conn
