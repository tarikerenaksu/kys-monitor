# KYS Monitor — Unofficial

ESP32-S3 ve MicroPython üzerinde çalışan, T3 KYS başvurularını periyodik olarak kontrol eden, değişiklikleri takip eden ve sonuçları doğrudan cihaz üzerinden yerel bir web arayüzünde sunan bağımsız, hafif izleme uygulaması.

> **Unofficial community project. Not affiliated with or endorsed by T3 Foundation, T3 KYS, or TEKNOFEST.**
>
> Bu proje T3 Vakfı, T3 KYS veya TEKNOFEST tarafından yayımlanmış resmî bir yazılım değildir. T3 KYS'nin web arayüzü, giriş akışı veya API davranışlarında yapılabilecek değişiklikler uygulamanın çalışmasını etkileyebilir.

---

## Özellikler

- **Bağımsız çalışma:** Ayrı bir bilgisayar, Flask sunucusu, Selenium veya Chromium gerektirmez; yalnızca `main.py` ve `index.html` ESP32-S3 üzerinde çalışır.
- **TLS 1.3 destekli özel MicroPython firmware:** `t3kys.com` yalnızca TLS 1.3 bağlantıları kabul ettiği için [Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest) sayfasında `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` ile derlenmiş hazır ESP32-S3 firmware'i sunulur (ayrıca GitHub Actions ile kendiniz de derleyebilirsiniz).
- **Güvenilir oturum yönetimi:** Ham TLS soketi üzerinden tüm `Set-Cookie` ve CSRF tokenlarını eksiksiz yakalar, oturum süresi dolduğunda otomatik yeniler.
- **Akıllı durum sınıflandırması:** Güncel başvuru durumu, `is_eliminated` bayrağı ve yıl bilgisine göre **İtiraz · Kazanan · Başarılı · Başarısız · Başvuru Alındı · Değerlendirme** sınıflandırması yapar.
- **Hızlı ilk açılış ve çok aşamalı detaylar:** İlk açılışta tüm başvurular hızla listelenir; bir yarışmaya tıklandığında ÖDR, DTR, Video, Proje Sunum gibi değerlendirme aşamaları puan, kriter ve hakem geri bildirimleriyle anlık çekilip Flash'a önbelleğe alınır.
- **Değişiklik geçmişi ve adaptif zamanlama:** Değişiklikleri `Okunmamış / Tümü` olarak takip eder; geçmiş değişiklik saatlerine göre kontrol aralığını min/max sınırları içinde dinamik olarak ayarlar.
- **Sertifika yönetimi:** Mevcut sertifikaları cihazdaki aktif oturum üzerinden doğrudan indirir; istenen kayıtları gizleme/geri getirme desteği sunar.
- **Dahili RGB LED göstergesi:** ESP32-S3 GPIO48 üzerindeki WS2812 LED ile öncelikli durum bildirimi (yalnızca durum değiştiğinde SPI üzerinden yazar).
- **Web üzerinden yönetim:** Wi-Fi profilleri, hesap bilgileri ve kontrol aralıkları tarayıcı üzerinden güncellenebilir; kayıtlı parolalar tarayıcıya geri gönderilmez.
- **Flash dostu kayıt:** Yalnızca gerçekten değişen veriler geçici dosya + atomik yeniden adlandırma ile Flash'a yazılır.

---

## Ekran Görüntüleri

### Koyu Tema — Yarışmalar

![Koyu tema yarışmalar ekranı](docs/screenshots/dashboard-dark.png)

### Koyu Tema — Yarışma Detayı (Çok Aşamalı Değerlendirme)

![Koyu tema yarışma detayı](docs/screenshots/detail-dark.png)

### Koyu Tema — Değişiklik Geçmişi

![Koyu tema değişiklik geçmişi](docs/screenshots/changes-dark.png)

### Açık Tema — Yarışmalar

![Açık tema yarışmalar ekranı](docs/screenshots/dashboard-light.png)

---

## Donanım ve Yazılım

| Bileşen | Detay |
| --- | --- |
| **Hedef donanım** | ESP32-S3 DevKit v1.3 (8 MB Octal-SPIRAM önerilir) |
| **Firmware (Zorunlu)** | **[Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest)** sayfasındaki **`ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin`** |
| **RGB LED** | GPIO48 (SPI tabanlı WS2812 kodlaması, SCK GPIO39) |
| **Karta yüklenecek dosyalar** | Yalnızca `main.py` ve `index.html` |

> **Önemli — Neden Releases'deki Firmware Gerekli?**
> Resmî MicroPython sitesinden indirilen standart ESP32-S3 firmware'leri yalnızca **TLS 1.2** ile derlenir. `t3kys.com` ise TLS 1.2 bağlantılarını reddedip **TLS 1.3** zorunlu tuttuğu için standart firmware ile `MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE (-30592)` hatası alınır. Bu nedenle mutlaka bu deponun **[Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest)** sayfasındaki TLS 1.3 destekli firmware'i kullanın (veya `.github/workflows/build-esp32s3-tls13.yml` ile kendiniz derleyin).

---

## Hızlı Kurulum

Ayrıntılı adım adım kurulum ve sorun giderme için [`docs/INSTALL.md`](docs/INSTALL.md), kısa komut özeti için [`docs/FLASH_INSTALL.md`](docs/FLASH_INSTALL.md) dosyasına bakın.

### 1. Dosyaları Releases sayfasından indirin

**[Son sürüm (Releases)](https://github.com/tarikerenaksu/kys-monitor/releases/latest)** sayfasından şu 3 dosyayı indirin:

```text
ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin
main.py
index.html
```

### 2. TLS 1.3 MicroPython firmware'ini ESP32-S3'e yazın

Seri portunuzu kendi sisteminize göre (`COM5` / `/dev/ttyACM0` / `/dev/cu.usbmodem*`) değiştirerek çalıştırın:

```bash
python -m esptool --chip esp32s3 --port COM5 erase_flash
python -m esptool --chip esp32s3 --port COM5 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin
```

### 3. `main.py` içinde `AYARLAR` bölümünü düzenleyin

`main.py` dosyasının üst kısmındaki `AYARLAR` bölümünde 2.4 GHz Wi-Fi ağınızı (ve isterseniz hesap bilgilerinizi) girin:

```python
WIFI_PROFILES = [
    {"ssid": "WiFi_ADI", "password": "WiFi_SIFRE"},
]

T3_EMAIL = "T3_KYS_KULLANICI_ADI_VEYA_EPOSTA"
T3_PASSWORD = "T3_KYS_SIFRE"
```

> **İpucu:** Wi-Fi bağlantısı sağlandıktan sonra hesap bilgilerini henüz `main.py` içine yazmadıysanız bile dashboard açılır; bilgileri **Ayarlar** sekmesinden güvenle girebilirsiniz.

### 4. `main.py` ve `index.html` dosyalarını karta yükleyin

`mpremote` veya Thonny ile iki dosyayı ESP32-S3 kök dizinine **aynı adlarla** kopyalayıp kartı yeniden başlatın:

```bash
mpremote connect COM5 fs cp main.py :main.py
mpremote connect COM5 fs cp index.html :index.html
mpremote connect COM5 reset
```

### 5. Dashboard'u açın

Kart Wi-Fi ağına bağlandığında seri konsolda görünen yerel IP adresini aynı ağdaki tarayıcıdan açın:

```text
http://CIHAZ_IP_ADRESI/
```

---

## Durum LED'i

![ESP32-S3 RGB LED durum göstergeleri](docs/screenshots/led-states.png)

| Öncelik | Durum | LED Rengi |
| --- | --- | --- |
| 1 (En yüksek) | Okunmamış değişiklik var | Yeşil |
| 2 | Hata / bağlantı sorunu | Kırmızı |
| 3 | Oturum açılıyor | Sarı |
| 4 | Başvuru kontrolü yapılıyor | Mavi |
| 5 | Boşta | Kapalı |

---

## Cihazda Oluşturulan Veri Dosyaları

Aşağıdaki JSON dosyaları çalışma sırasında ESP32-S3 Flash dosya sisteminde oluşturulur (git deposuna eklenmez):

```text
t3_settings.json              # Wi-Fi, hesap ve kontrol aralığı ayarları
t3_state.json                 # Son kontrol karşılaştırma durumu
t3_changes.json               # Değişiklik geçmişi (okunmamış + okunmuş)
t3_system.json                # Kalıcı özet durum ve istatistikler
t3_competitions.json          # Yarışma bazlı özet liste
t3_applications.json          # Başvuru listesi
t3_competition_details.json   # record_id bazlı yarışma detay önbelleği
t3_certificates.json          # Gizlenen sertifika kimlikleri
```

---

## Yerel Geliştirme, Testler ve Firmware Derleme

Birim ve entegrasyon testlerini bilgisayarınızda Python 3 ile çalıştırabilirsiniz:

```bash
python -m unittest discover -s tests -v
```

TLS 1.3 destekli firmware'i kendiniz derlemek isterseniz depoyu fork'layıp GitHub **Actions → Build ESP32-S3 MicroPython (TLS 1.3) → Run workflow** adımını çalıştırmanız yeterlidir. Teknik mimari ve HTTP API uç noktaları için [`docs/CODE_REVIEW.md`](docs/CODE_REVIEW.md) dosyasına bakın.

---

## Proje Yapısı

```text
.
├── main.py                                  # ESP32-S3 MicroPython uygulaması ve HTTP sunucusu
├── index.html                               # Tek dosyalık yerel web arayüzü (açık/koyu tema)
├── tests/
│   └── test_monitor.py                      # Birim ve entegrasyon testleri (CPython)
├── docs/
│   ├── INSTALL.md                           # Ayrıntılı kurulum, firmware ve sorun giderme rehberi
│   ├── FLASH_INSTALL.md                     # Hızlı esptool + mpremote komut özeti
│   ├── CODE_REVIEW.md                       # Teknik mimari ve HTTP API referansı
│   └── screenshots/
│       ├── dashboard-dark.png
│       ├── detail-dark.png
│       ├── changes-dark.png
│       ├── dashboard-light.png
│       └── led-states.png
├── .github/
│   ├── workflows/
│   │   ├── build-esp32s3-tls13.yml          # ESP-IDF v5.5.6 TLS 1.3 MicroPython derleyici
│   │   └── tests.yml                        # Otomatik birim test CI akışı
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   └── pull_request_template.md
├── README.md
├── CHANGELOG.md
├── SECURITY.md
├── DISCLAIMER.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── LICENSE
├── .gitignore
└── .gitattributes
```

---

## Donanım, Flash ve Güvenlik Uyarıları

- **RGB LED uyarısı:** Dahili RGB LED sürücüsü ESP32-S3 DevKit v1.3 (GPIO48) üzerinde doğrulanmıştır. Farklı kart revizyonlarında veya yanlış pin yapılandırmasında kullanılması LED'e veya karta zarar verebilir.
- **Flash aşınması:** Gereksiz yazmalar en aza indirilmiş olsa da Flash belleğin yazma ömrü sınırlıdır. Uzun süreli kullanımda Flash aşınması riski kullanıcıya aittir.
- **Yerel ağ güvenliği:** Dashboard port 80 üzerinden HTTP ile çalışır ve ayrı bir web oturum ekranı yoktur. Yalnızca güvendiğiniz yerel ağda kullanın, port 80'i internete açmayın. Ayrıntılar için [`SECURITY.md`](SECURITY.md) dosyasına bakın.

---

## Katkıda Bulunma, Lisans ve Sorumluluk Reddi

- Hata bildirimi ve geliştirme katkıları için [`CONTRIBUTING.md`](CONTRIBUTING.md) kurallarına göz atın.
- Bu proje **MIT Lisansı** ile lisanslanmıştır ([`LICENSE`](LICENSE)).
- Yazılım **mevcut hâliyle ("AS IS")**, herhangi bir garanti olmaksızın sunulur ([`DISCLAIMER.md`](DISCLAIMER.md)).
- İlgili kurum tarafından talep edilmesi hâlinde ilgili dosyalar veya depo kaldırılabilir.
