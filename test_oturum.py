import os
import tempfile
import unittest

os.environ.setdefault("SECRET_KEY", "test-anahtari")

import db  # noqa: E402

# Testler gercek test.db'ye dokunmaz; gecici dosya kullanilir.
_gecici = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_gecici.close()
db.DB_YOLU = _gecici.name

import init_db  # noqa: E402
import seed  # noqa: E402
from app import app  # noqa: E402


def giris(istemci, kullanici_adi="uretim1", parola="uretim-test-1"):
    return istemci.post("/giris", json={"kullanici_adi": kullanici_adi, "parola": parola})


class OturumTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()

    def test_girissiz_ben_401(self):
        self.assertEqual(app.test_client().get("/ben").status_code, 401)

    def test_dogru_giris_200_ve_ben(self):
        c = app.test_client()
        r = giris(c)
        self.assertEqual(r.status_code, 200)
        r = c.get("/ben")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["rol"], "uretim")
        self.assertNotIn("parola_hash", r.get_json())

    def test_yanlis_parola_401(self):
        self.assertEqual(giris(app.test_client(), parola="yanlis").status_code, 401)

    def test_olmayan_kullanici_ayni_mesaj(self):
        a = giris(app.test_client(), kullanici_adi="yok", parola="x")
        b = giris(app.test_client(), parola="yanlis")
        self.assertEqual(a.status_code, 401)
        self.assertEqual(a.get_json(), b.get_json())

    def test_eksik_girdi_400(self):
        r = app.test_client().post("/giris", json={"kullanici_adi": ""})
        self.assertEqual(r.status_code, 400)

    def test_metin_olmayan_girdi_500_vermez(self):
        r = app.test_client().post("/giris", json={"kullanici_adi": 1, "parola": ["x"]})
        self.assertEqual(r.status_code, 400)

    def test_cikis_calinmis_cerezi_gecersiz_kilar(self):
        c = app.test_client()
        giris(c)
        with c.session_transaction() as s:
            calinmis_jeton = s["jeton"]
        c.post("/cikis")
        self.assertEqual(c.get("/ben").status_code, 401)

        # Saldirgan: cikis oncesi kopyalanan jetonla gelir.
        saldirgan = app.test_client()
        with saldirgan.session_transaction() as s:
            s["jeton"] = calinmis_jeton
        self.assertEqual(saldirgan.get("/ben").status_code, 401)

    def test_uydurma_jeton_401(self):
        c = app.test_client()
        with c.session_transaction() as s:
            s["jeton"] = "uydurma"
        self.assertEqual(c.get("/ben").status_code, 401)

    def test_veritabaninda_jetonun_kendisi_yok(self):
        c = app.test_client()
        giris(c)
        with c.session_transaction() as s:
            jeton = s["jeton"]
        conn = db.get_db()
        satirlar = [r["jeton_hash"] for r in conn.execute("SELECT jeton_hash FROM oturum")]
        conn.close()
        self.assertNotIn(jeton, satirlar)

    def test_suresi_dolan_oturum_401(self):
        c = app.test_client()
        giris(c)
        conn = db.get_db()
        conn.execute("UPDATE oturum SET bitis_zamani = datetime('now', '-1 minute')")
        conn.commit()
        conn.close()
        self.assertEqual(c.get("/ben").status_code, 401)


if __name__ == "__main__":
    unittest.main()
