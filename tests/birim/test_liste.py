import os
import tempfile
import unittest

os.environ.setdefault("SECRET_KEY", "test-anahtari")

import db  # noqa: E402

_gecici = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_gecici.close()
db.DB_YOLU = _gecici.name

import init_db  # noqa: E402
import seed  # noqa: E402
from app import app  # noqa: E402

PAROLALAR = {"uretim1": "uretim-test-1", "teknisyen1": "teknisyen-test-1", "yetkili1": "yetkili-test-1"}


def giris(ad):
    c = app.test_client()
    assert c.post("/giris", json={"kullanici_adi": ad, "parola": PAROLALAR[ad]}).status_code == 200
    return c


class ListeFiltreTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.remove(db.DB_YOLU)
        init_db.main()
        seed.main()
        uretim = giris("uretim1")
        uretim.post("/iha", json={"seri_no": "QD-A-1", "model": "Quadcopter"})
        b = uretim.post("/iha", json={"seri_no": "QD-B-2", "model": "Hexacopter"})
        uretim.post(f"/iha/{b.get_json()['id']}/ariza", json={"parca": "motor", "aciklama": "Titreşim"})

    def seri_nolar(self, **parametreler):
        r = giris("uretim1").get("/iha", query_string=parametreler)
        self.assertEqual(r.status_code, 200)
        return [i["seri_no"] for i in r.get_json()["ihalar"]]

    def test_ara_seri_no_buyuk_kucuk_harf_duyarsiz(self):
        self.assertEqual(self.seri_nolar(ara="qd-a"), ["QD-A-1"])

    def test_ara_model(self):
        self.assertEqual(self.seri_nolar(ara="HEXA"), ["QD-B-2"])

    def test_durum_filtresi(self):
        self.assertEqual(self.seri_nolar(durum="rework"), ["QD-B-2"])
        self.assertEqual(self.seri_nolar(durum="arizasiz"), ["QD-A-1"])

    def test_ara_ve_durum_birlikte(self):
        self.assertEqual(self.seri_nolar(ara="qd", durum="rework"), ["QD-B-2"])
        self.assertEqual(self.seri_nolar(ara="hexa", durum="arizasiz"), [])

    def test_gecersiz_durum_400(self):
        r = giris("uretim1").get("/iha", query_string={"durum": "uydurma"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
