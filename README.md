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

İHA'nın genel durumu saklanmaz, arızalarının durumundan türetilir (`iha_durum_v`): arızası yoksa `arizasiz`,
açık arıza varsa `rework`, yalnızca onay bekleyen varsa `onay_beklemede`, hepsi onaylandıysa `tamamlandi`.
Açık arızası olan İHA hiçbir zaman `tamamlandi` görünmez.

## Kurulum (Linux)

Gereken: Python 3.10+ (Ubuntu 26.04 / Python 3.14.4'te doğrulandı), `python3-venv`.
Ubuntu'da sürüme özel paket gerekebilir: `sudo apt install python3.14-venv` (`python3 -m venv` hata verirse).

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

Bu haliyle sunucu HTTP ile açılır; oturum çerezi `Secure` olduğu için giriş **HTTPS** gerektirir
(aşağıya bak). Yalnızca yerel denemede HTTP kullanmak için: `COOKIE_SECURE=0 ./calistir.sh` ve
`http://127.0.0.1:5000/`.

### HTTPS ve yerel ağdan erişim

Yerel ağdaki başka bir cihazın tarayıcısından erişim HTTPS ile yapılır. Test için self-signed sertifika yeterlidir.

1. Cihazın yerel IP'sini öğren (`ip -4 addr`). Aşağıdaki komutta `192.168.1.113` yerine kendi IP'ni yaz.
2. Sertifika ve anahtar üret (tek satır, 365 gün geçerli):

```bash
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 365 -subj "/CN=rework" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:192.168.1.113"
```

3. Sunucuyu ağa açık ve HTTPS ile başlat:

```bash
./calistir.sh --host 0.0.0.0 --cert cert.pem --key key.pem
```

4. Aynı ağdaki cihazın tarayıcısından `https://<cihaz-ip>:5000/` adresini aç. Sertifika self-signed olduğu için
   tarayıcı uyarı verir; "Gelişmiş > Devam et" ile geçilir. Bu beklenen davranıştır.

Notlar:
- IP değişirse (DHCP) sertifikadaki `IP:` adresi eşleşmez; sertifikayı yeni IP ile yeniden üret.
- `-nodes` anahtarı parolasız saklar; böylece sunucu otomatik başlayabilir, bedeli anahtar dosyasını okuyan
  herkesin kullanabilmesidir. Bu yüzden `*.pem` ve `*.key` dosyaları `.gitignore`'dadır, repoya girmez.
- Güvenlik duvarı varsa 5000/tcp'ye izin ver (`sudo ufw allow 5000/tcp`).
- Sunucu Flask geliştirme sunucusudur (üretim için WSGI sunucusu gerekir); sınırlar bölümüne bak.

Temiz kurulum için `test.db` dosyasını silip `init_db.py` ve seed betiklerini yeniden çalıştır.
`schema.sql` değiştiyse (ör. `seri_no` sütununa `COLLATE NOCASE` eklendi) mevcut `test.db` eski şemada kalır;
şema değişikliği sonrası da aynı yolla yeniden kurmak gerekir.

### Ortam değişkenleri

Şablon: `.env.example`. Uygulama `.env` dosyasını kendisi okumaz, değişken ortamdan verilmelidir.

| Değişken | Zorunlu | Açıklama |
|---|---|---|
| `SECRET_KEY` | Evet | Oturum çerezini imzalar. Tanımlı değilse uygulama bilerek başlamaz. |
| `COOKIE_SECURE` | Hayır (varsayılan `1`) | `1`: çerez yalnızca HTTPS'te gönderilir. `0`: düz HTTP ile deneme için kapatır. Gerçek kullanımda `0` yapma. |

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

## CSV raporları (yalnızca `yetkili`)

Liste ekranında `yetkili` rolü iki rapor indirebilir. Oturum yoksa 401, rol `yetkili` değilse 403 döner;
düğmeleri gizlemek güvenlik sayılmaz, koruma sunucudadır.

| Adres | İçerik |
|---|---|
| `GET /rapor/arizalar.csv` | Her satır bir arıza. Arızası olmayan İHA'lar da gelir (arıza sütunları boş). Liste ekranındaki `ara` ve `durum` filtresi uygulanır (`?ara=qd&durum=rework`). |
| `GET /rapor/gecmis.csv` | Tüm işlem geçmişi (`olay_gecmisi`), filtresiz; her satır bir olay ve ilgili İHA'nın seri numarası. |
| `GET /iha/<id>/gecmis.csv` | Tek bir İHA'nın işlem geçmişi (İHA detay ekranındaki düğme). |

- Sütunlar `Personel`, `Açıklama` gibi okunur başlıklıdır; ayraç `;` ve dosya UTF-8 BOM'ludur: Türkçe Excel çift tıklamayla doğru açar.
- Zamanlar Türkiye saatiyle (UTC+3) yazılır; veritabanında UTC saklanır. Sütun başlığında saat dilimi yazmaz.
- **CSV enjeksiyonu önlemi:** Excel `=`, `+`, `-`, `@` ile başlayan hücreyi formül sayar. Böyle başlayan metinlerin
  başına `'` konur (ör. arıza açıklaması `=HYPERLINK(...)` ise).

## Şema ve bildirim şeridi

- **Parça şeması:** İHA detayında üstten görünüm şeması, her parçayı o parçadaki en acil arızanın durumuyla boyar (Açıldı/Rework: turuncu kesikli, Onay bekliyor: mavi, Onaylandı: yeşil). Renk tek başına bilgi taşımaz; yanındaki durum etiketleri de gösterilir. Şema veritabanındaki arıza kayıtlarından çizilir, yeni veri tutmaz. Veritabanı motor/cıvata konumunu tutmadığı için dört motor aynı renkte görünür; "Diğer" yalnızca listede yer alır.
- **Bildirim şeridi:** `GET /ozet` giriş yapan rolün bekleyen işlerini döndürür (yetkili: onay bekleyenler; teknisyen: açık/rework arızalar; üretim: boş). En fazla 8 kayıt ve toplam sayı gelir. Yeni yetki açmaz, `/iha` üzerinden zaten görülebilen bilgidir.

## Testler

Birim testler (sunucu gerekmez, geçici veritabanı kullanır):

```bash
python -m unittest discover -s tests/birim -t .
```

Canlı testler (önce sunucu açık olmalı; adres `BASE` ortam değişkeninden okunur, her biri yeni İHA kaydı ekler).
Secure çerez nedeniyle sunucuyu `COOKIE_SECURE=0` ile açıp `BASE=http://127.0.0.1:5000` kullan:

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
- Aynı İHA'nın aynı parçasında aynı anda yalnızca bir **açık** (onaylanmamış) arıza olabilir: kısmi `UNIQUE` indeks (`uq_ariza_acik`) + API'de `409`. Arıza onaylanınca aynı parça için yeni arıza açılabilir. Eski bir `test.db` bu indeksi içermez; temiz kurulum için `test.db` silinip `init_db.py` yeniden çalıştırılmalıdır.
- `seri_no` `UNIQUE COLLATE NOCASE`: `QD-26001` ile `qd-26001` aynı seri numarasıdır, ikinci İHA oluşturulamaz.
  Kural veritabanındadır; API'yi atlayan doğrudan SQL de aynı hatayı alır (IntegrityError). Ayrıca API seri
  numarasını boşluklardan arındırıp büyük harfe çevirerek saklar (`qd-26001` → `QD-26001`), böylece liste tutarlı görünür.
- Yabancı anahtar kontrolü SQLite'ta bağlantı başınadır; `db.py` her bağlantıda açar.

## Güvenlik kararları

- **Parola:** düz metin saklanmaz, Werkzeug ile hash'lenir (`parola_hash`).
- **Oturum:** giriş sonrası rastgele jeton üretilir (`secrets.token_urlsafe(32)`); veritabanında jetonun kendisi
  değil SHA-256 özeti saklanır, 8 saat geçerlidir. Çıkışta oturum satırı silinir.
- **Çerez:** `HttpOnly` (JavaScript okuyamaz), `SameSite=Lax` ve `Secure` (yalnızca HTTPS'te gönderilir).
- **Yetki backend'de:** rol her istekte veritabanından okunur, çerezden ya da istemciden gelmez. Arayüzde
  butonun gizlenmesi güvenlik sayılmaz. Giriş yoksa 401, rol yetmiyorsa 403 döner. Rol düşürülünce etkisi anında olur.
- **Giriş hata mesajı:** kullanıcı yok da, parola yanlış da aynı mesajı verir (kullanıcı sayımını önler).
- **SQL enjeksiyonu:** tüm sorgular parametrelidir (`?`).
- **XSS:** arayüz kullanıcı verisini `textContent` ile yazar, `innerHTML` kullanılmaz.
- **Gizli anahtar:** kaynak koda yazılmaz, `SECRET_KEY` ortam değişkeninden okunur.
- **CSRF:** oturum çerezi `SameSite=Lax` olduğu için başka sitedeki bir formun POST'unda tarayıcı çerezi göndermez.
  İkinci katman: uçlar yalnızca JSON gövdesi işler. Başka sitedeki bir HTML formu içerik tipini yalnızca
  `text/plain`, `application/x-www-form-urlencoded` ve `multipart/form-data` ile sınırlayabilir; bu gövdelerde
  `get_json(silent=True)` boş döner ve alan doğrulaması 400 verir, veri yazılmaz (`tests/birim/test_csrf.py`).
- **Yanıt başlıkları:** her yanıtta `X-Content-Type-Options: nosniff` (tarayıcı içerik tipini tahmin etmez);
  statik dosyalar dışındaki yanıtlarda `Cache-Control: no-store` (oturuma özel veri önbelleğe girmez).
- **Girdi sınırları:** istek gövdesi en fazla 32 KB (aşılırsa 413), metin alanları için karakter sınırı
  (aşılırsa 400, veri yazılmaz):

  | Alan | En fazla |
  |---|---|
  | `kullanici_adi` | 64 |
  | `parola` | 256 |
  | `seri_no` | 32 |
  | `model` | 64 |
  | `aciklama` | 1000 |
  | `islem_notu` | 2000 |
  | `gerekce` | 1000 |

## Bilinen sınırlar

- **CSRF:** `SameSite=Lax` ve yalnızca JSON işleyen uçlarla azaltılmıştır; ayrı CSRF jetonu yoktur.
  `/giris` ve `/cikis` gövde gerektirmediği için yalnızca `SameSite=Lax`'a dayanır.
- **Giriş denemesi sınırı (rate limit) yok.**
- **Süresi dolan oturum satırları temizlenmiyor.** Süresi dolmuş oturum kullanılamaz, ama satır tabloda kalır.
- **Zamanlar** veritabanında UTC saklanır. Arayüz tarayıcının saat dilimiyle, CSV raporları sabit UTC+3 (Türkiye saati) ile gösterir.
- **`olay_gecmisi.kayit_id` çok biçimli:** yabancı anahtar yoktur, kaydın varlığı kodda kontrol edilir.
- **Append-only koruması uygulama düzeyindedir.** Trigger'lar uygulama ve normal SQL erişimine karşı korur,
  veritabanı dosyasına doğrudan erişimi olan biri trigger'ı kaldırabilir. Tam çözüm (hash zinciri ya da dış log)
  kapsam dışı bırakıldı.
- **Self-signed sertifika:** tarayıcı uyarı verir; gerçek kullanımda güvenilir bir CA sertifikası gerekir.
- **Flask geliştirme sunucusu** kullanılır, üretim WSGI sunucusu (ör. gunicorn) değildir.
- Veritabanı dosyasının adı `test.db`'dir.
