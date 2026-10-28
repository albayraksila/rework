import sqlite3

from werkzeug.security import generate_password_hash

from db import get_db

# Yalnizca test amacli kullanicilar. Gercek parola degildir.
KULLANICILAR = [
    ("uretim1", "uretim-test-1", "uretim"),
    ("teknisyen1", "teknisyen-test-1", "teknisyen"),
    ("yetkili1", "yetkili-test-1", "yetkili"),
]


def main():
    conn = get_db()
    try:
        conn.execute("SELECT 1 FROM kullanici LIMIT 1")
    except sqlite3.OperationalError:
        conn.close()
        print("HATA: tablolar yok. Once 'python init_db.py' calistir.")
        raise SystemExit(1)

    for kullanici_adi, parola, rol in KULLANICILAR:
        try:
            conn.execute(
                "INSERT INTO kullanici (kullanici_adi, parola_hash, rol) VALUES (?, ?, ?)",
                (kullanici_adi, generate_password_hash(parola), rol),
            )
            print(f"eklendi: {kullanici_adi}")
        except sqlite3.IntegrityError:
            print(f"zaten var, atlandi: {kullanici_adi}")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
