# İHA Bakım / Rework Takip Sistemi

Üretim hattındaki İHA'lardaki arızaların kaydedildiği, bakım müdahalesinin girildiği ve yetkili onayından
geçirildiği küçük bir web uygulaması. Flask + SQLite + düz HTML/JS. Teknik vaka çalışması için hazırlanmıştır.

## Roller ve iş akışı

| Rol | Yapabildiği |
|---|---|
| `uretim` | İHA kaydeder, arıza açar |
| `teknisyen` | Arızaya müdahale (bakım notu) girer ve onaya gönderir |
| `yetkili` | Müdahaleyi onaylar ya da gerekçeyle reddeder |

Arıza durumları: `acildi` → (müdahale) → `onay_beklemede` → `onaylandi`.
Ret durumunda arıza `rework`'e döner ve yeni müdahale girilebilir. Önceki müdahaleler ve kararlar silinmez.

İHA'nın genel durumu saklanmaz, arızalarının durumundan türetilir (`iha_durum_v`): açık arızası olan İHA
`tamamlandi` görünmez.

## Kurulum (Linux)

Gereken: Python 3.10+, `python3-venv`.

```bash
git clone <depo-adresi> rework && cd rework
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python init_db.py        # veritabanı şemasını kurar (test.db)
python seed.py           # test kullanıcıları
python seed_ornek.py     # QD-26001/2/3 örnek verisi

./calistir.sh            # SECRET_KEY yoksa rastgele üretir, sunucuyu açar
```

Sonra tarayıcıdan `http://127.0.0.1:5000/` adresini aç.

> **HTTPS ve yerel ağdan erişim:** bu bölüm HTTPS adımı tamamlanınca doldurulacak (self-signed sertifika,
> `--host 0.0.0.0`, Secure çerez). Şu an sunucu yalnızca HTTP ve yalnızca yerel makineden erişilebilir.

Temiz kurulum için `test.db` dosyasını silip `init_db.py` ve seed betiklerini yeniden çalıştır.

### Ortam değişkenleri

Şablon: `.env.example`. Uygulama `.env` dosyasını kendisi okumaz, değişken ortamdan verilmelidir.

| Değişken | Zorunlu | Açıklama |
|---|---|---|
| `SECRET_KEY` | Evet | Oturum çerezini imzalar. Tanımlı değilse uygulama bilerek başlamaz. |

Üretmek için: `python3 -c "import secrets; print(secrets.token_hex(32))"`

## Test kullanıcıları

Yalnızca test içindir, gerçek parola değildir.

| Kullanıcı | Parola | Rol |
|---|---|---|
| `uretim1` | `uretim-test-1` | uretim |
| `teknisyen1` | `teknisyen-test-1` | teknisyen |
| `yetkili1` | `yetkili-test-1` | yetkili |

## Örnek veri

| İHA | Senaryo | Sonuç |
|---|---|---|
| QD-26001 | Motor titreşimi: müdahale, onay | Arıza onaylandı, İHA `tamamlandi` |
| QD-26002 | Kamera + cıvata: kamera onaylandı, cıvata açık | İHA kapanmaz (`rework`) |
| QD-26003 | FC açılmıyor: müdahale, gerekçeli ret | `rework`'e döner, geçmiş korunur |

## Testler

Birim testler (sunucu gerekmez, geçici veritabanı kullanır):

```bash
python -m unittest discover -s tests/birim -t .
```

Canlı testler (önce sunucu açık olmalı, 127.0.0.1:5000'e istek atar; her biri yeni İHA kaydı ekler):

```bash
python tests/canli/test_muduhale_canli.py
python tests/canli/test_karar_akisi_canli.py
python tests/canli/test_iha_durum_canli.py
```

## Veritabanı (`schema.sql`)

Tablolar: `kullanici`, `oturum`, `iha`, `ariza`, `mudahale`, `karar`, `olay_gecmisi`. View: `iha_durum_v`.

- Her rework turu ayrı `mudahale` satırıdır, eskisi ezilmez.
- Bir müdahaleye en fazla bir `karar` bağlanabilir (`UNIQUE`); ret için gerekçe zorunludur (`CHECK`).
- `olay_gecmisi` yalnızca eklenir: `UPDATE` ve `DELETE` trigger'larla engellenir.
- `seri_no` `UNIQUE`: aynı seri numarasıyla ikinci İHA oluşturulamaz.
- Yabancı anahtar kontrolü SQLite'ta bağlantı başınadır; `db.py` her bağlantıda açar.

## Güvenlik kararları

- **Parola:** düz metin saklanmaz, Werkzeug ile hash'lenir (`parola_hash`).
- **Oturum:** giriş sonrası rastgele jeton üretilir (`secrets.token_urlsafe(32)`); veritabanında jetonun kendisi
  değil SHA-256 özeti saklanır, 8 saat geçerlidir. Çıkışta oturum satırı silinir.
- **Çerez:** `HttpOnly` (JavaScript okuyamaz) ve `SameSite=Lax`.
- **Yetki backend'de:** rol her istekte veritabanından okunur, çerezden ya da istemciden gelmez. Arayüzde
  butonun gizlenmesi güvenlik sayılmaz. Giriş yoksa 401, rol yetmiyorsa 403 döner. Rol düşürülünce etkisi anında olur.
- **Giriş hata mesajı:** kullanıcı yok da, parola yanlış da aynı mesajı verir (kullanıcı sayımını önler).
- **SQL enjeksiyonu:** tüm sorgular parametrelidir (`?`).
- **XSS:** arayüz kullanıcı verisini `textContent` ile yazar, `innerHTML` kullanılmaz.
- **Gizli anahtar:** kaynak koda yazılmaz, `SECRET_KEY` ortam değişkeninden okunur.

## Bilinen sınırlar

- **CSRF:** `SameSite=Lax` ve yalnızca `application/json` kabul eden uçlarla azaltılmıştır; ayrı CSRF jetonu yoktur.
- **Giriş denemesi sınırı (rate limit) yok.**
- **Süresi dolan oturum satırları temizlenmiyor.** Süresi dolmuş oturum kullanılamaz, ama satır tabloda kalır.
- **Zamanlar UTC** saklanır ve öyle gösterilir.
- **`olay_gecmisi.kayit_id` çok biçimli:** yabancı anahtar yoktur, kaydın varlığı kodda kontrol edilir.
- **Append-only koruması uygulama düzeyindedir.** Trigger'lar uygulama ve normal SQL erişimine karşı korur,
  veritabanı dosyasına doğrudan erişimi olan biri trigger'ı kaldırabilir. Tam çözüm (hash zinciri ya da dış log)
  kapsam dışı bırakıldı.
- Veritabanı dosyasının adı `test.db`'dir.
