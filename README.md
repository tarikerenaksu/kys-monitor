# KYS Monitor — Unofficial

ESP32-S3 ve MicroPython üzerinde çalışan, T3 KYS başvurularını periyodik olarak kontrol eden, değişiklikleri takip eden ve sonuçları doğrudan cihaz üzerinden yerel bir web arayüzünde sunan hafif izleme uygulaması.

> **Unofficial community project. Not affiliated with or endorsed by T3 KYS or TEKNOFEST.**
>
> Bu proje T3 KYS veya TEKNOFEST tarafından yayımlanmış resmî bir yazılım değildir. T3 KYS'nin web arayüzü, giriş akışı veya API davranışlarında yapılabilecek değişiklikler uygulamanın çalışmasını etkileyebilir.

---

## Özellikler

- **Bağımsız çalışma:** Ayrı bir bilgisayar, Flask sunucusu, Selenium veya Chromium gerektirmez; yalnızca `main.py` ve `index.html` ESP32-S3 üzerinde çalışır.
- **Güvenilir T3 KYS oturumu:** Ham TLS soketi üzerinden tüm `Set-Cookie` ve CSRF tokenlarını eksiksiz yakalar, oturum süresi dolduğunda otomatik yeniler.
- **Akıllı durum sınıflandırması:** Güncel başvuru durumu, `is_eliminated` bayrağı ve yıl bilgisine göre **İtiraz · Kazanan · Başarılı · Başarısız · Başvuru Alındı · Değerlendirme** sınıflandırması yapar.
- **Çok aşamalı yarışma detayları:** ÖDR, DTR, Video, Proje Sunum gibi değerlendirme aşamalarını ayrı sekmelerde puan, kriter ve hakem geri bildirimleriyle gösterir.
- **Değişiklik geçmişi ve adaptif zamanlama:** Değişiklikleri `Okunmamış / Tümü` olarak takip eder; geçmiş değişiklik saatlerine göre kontrol aralığını min/max sınırları içinde dinamik olarak ayarlar.
- **Sertifika yönetimi:** Mevcut sertifikaları cihazdaki aktif T3 KYS oturumu üzerinden doğrudan indirir; istenen kayıtları gizleme/geri getirme desteği sunar.
- **Dahili RGB LED göstergesi:** ESP32-S3 GPIO48 üzerindeki WS2812 LED ile öncelikli durum bildirimi (yalnızca durum değiştiğinde SPI üzerinden yazar).
- **Web üzerinden yönetim:** Wi-Fi profilleri, T3 KYS hesap bilgileri ve kontrol aralıkları tarayıcı üzerinden güncellenebilir; kayıtlı parolalar tarayıcıya geri gönderilmez.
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
| **Hedef donanım** | ESP32-S3 DevKit v1.3 (SPIRAM önerilir) |
| **Çalışma ortamı** | MicroPython (ESP32-S3 SPIRAM build) |
| **RGB LED** | GPIO48 (SPI tabanlı WS2812 kodlaması, SCK GPIO39) |
| **Karta yüklenecek dosyalar** | Yalnızca `main.py` ve `index.html` |

---

## Hızlı Kurulum

Ayrıntılı adım adım kurulum ve sorun giderme için [`docs/INSTALL.md`](docs/INSTALL.md), kısa flash komutları için [`docs/FLASH_INSTALL.md`](docs/FLASH_INSTALL.md) dosyasına bakın.

### 1. MicroPython yükle

Seri portunuzu (`COM3` / `/dev/ttyACM0` / `/dev/cu.usbmodem*`) ve indirdiğiniz firmware dosyasını kendi sisteminize göre güncelleyin:

```bash
python -m esptool --chip esp32s3 --port /dev/ttyACM0 erase_flash
python -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT.bin
```

### 2. `main.py` içinde `AYARLAR` bölümünü düzenle

`main.py` dosyasının üst kısmındaki `AYARLAR` bölümünde Wi-Fi ve (isteğe bağlı olarak başlangıçta) T3 KYS bilgilerinizi doldurun:

```python
WIFI_PROFILES = [
    {"ssid": "WiFi_ADI", "password": "WiFi_SIFRE"},
]

T3_EMAIL = "T3_KYS_KULLANICI_ADI_VEYA_EPOSTA"
T3_PASSWORD = "T3_KYS_SIFRE"
```

> **İpucu:** Wi-Fi bağlantısı sağlandıktan sonra T3 KYS kullanıcı adı/parolasını henüz `main.py` içine yazmadıysanız bile dashboard açılır; bilgileri **Ayarlar** sekmesinden girip kaydedebilirsiniz.

### 3. Dosyaları karta yükle

Thonny veya `mpremote` ile aşağıdaki iki dosyayı ESP32-S3 kök dizinine **aynı adlarla** yükleyip kartı yeniden başlatın:

```text
main.py
index.html
```

### 4. Dashboard'u aç

Kart 2.4 GHz Wi-Fi ağına bağlandığında seri konsolda görünen yerel IP adresini tarayıcıda açın:

```text
http://CIHAZ_IP_ADRESI/
```

İlk açılışta tüm yarışma detayları da önbelleğe alındığı için başlangıç taraması normalden biraz uzun sürebilir.

---

## Durum LED'i

| Öncelik | Durum | LED Rengi |
| --- | --- | --- |
| 1 (En yüksek) | Okunmamış değişiklik var | Yeşil |
| 2 | Hata / bağlantı sorunu | Kırmızı |
| 3 | T3 KYS girişi yapılıyor | Sarı |
| 4 | Başvuru kontrolü yapılıyor | Mavi |
| 5 | Boşta | Kapalı |

---

## Cihazda Oluşturulan Veri Dosyaları

Aşağıdaki JSON dosyaları çalışma sırasında ESP32-S3 Flash dosya sisteminde oluşturulur (git deposuna eklenmez):

```text
t3_settings.json              # Wi-Fi, T3 KYS hesap ve aralık ayarları
t3_state.json                 # Son kontrol karşılaştırma durumu
t3_changes.json               # Değişiklik geçmişi (okunmamış + okunmuş)
t3_system.json                # Kalıcı özet durum ve istatistikler
t3_competitions.json          # Yarışma bazlı özet liste
t3_applications.json          # Başvuru listesi
t3_competition_details.json   # record_id bazlı yarışma detay önbelleği
t3_certificates.json          # Gizlenen sertifika kimlikleri
```

---

## Yerel Geliştirme ve Testler

Projenin temel mantığı, HTML ayrıştırıcısı, durum sınıflandırması ve HTTP sunucusu bilgisayar üzerinde doğrudan Python 3 ile test edilebilir:

```bash
python -m unittest discover -s tests -v
```

Teknik mimari ve HTTP API uç noktalarının tam listesi için [`docs/CODE_REVIEW.md`](docs/CODE_REVIEW.md) dosyasına bakın.

---

## Proje Yapısı

```text
.
├── main.py                      # ESP32-S3 MicroPython uygulaması ve HTTP sunucusu
├── index.html                   # Tek dosyalık yerel web arayüzü (açık/koyu tema)
├── tests/
│   └── test_monitor.py          # Birim ve entegrasyon testleri (CPython)
├── docs/
│   ├── INSTALL.md               # Ayrıntılı kurulum ve sorun giderme rehberi
│   ├── FLASH_INSTALL.md         # Hızlı esptool flash komut özeti
│   ├── CODE_REVIEW.md           # Teknik mimari ve API referansı
│   └── screenshots/
│       ├── dashboard-dark.png
│       ├── detail-dark.png
│       ├── changes-dark.png
│       └── dashboard-light.png
├── README.md
├── CHANGELOG.md
├── SECURITY.md
├── DISCLAIMER.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── LICENSE
├── .gitignore
├── .gitattributes
└── .github/
    ├── ISSUE_TEMPLATE/
    │   ├── bug_report.md
    │   └── feature_request.md
    └── pull_request_template.md
```

---

## Donanım, Flash ve Güvenlik Uyarıları

- **RGB LED uyarısı:** Dahili RGB LED sürücüsü ESP32-S3 DevKit v1.3 (GPIO48) üzerinde doğrulanmıştır. Farklı kart revizyonlarında veya yanlış pin yapılandırmasında kullanılması LED'e veya karta zarar verebilir.
- **Flash aşınması:** Gereksiz yazmalar en aza indirilmiş olsa da Flash belleğin yazma ömrü sınırlıdır. Uzun süreli kullanımda Flash aşınması riski kullanıcıya aittir.
- **Yerel ağ güvenliği:** Dashboard port 80 üzerinden HTTP ile çalışır ve ayrı bir dashboard oturum ekranı yoktur. Yalnızca güvendiğiniz yerel ağda kullanın, port 80'i internete açmayın. Ayrıntılar için [`SECURITY.md`](SECURITY.md) dosyasına bakın.

---

## Katkıda Bulunma, Lisans ve Sorumluluk Reddi

- Hata bildirimi ve geliştirme katkıları için [`CONTRIBUTING.md`](CONTRIBUTING.md) kurallarına göz atın.
- Bu proje **MIT Lisansı** ile lisanslanmıştır ([`LICENSE`](LICENSE)).
- Yazılım **mevcut hâliyle ("AS IS")**, herhangi bir garanti olmaksızın sunulur. Ayrıntılı sorumluluk reddi için [`DISCLAIMER.md`](DISCLAIMER.md) dosyasına bakın.
- T3 Vakfı tarafından talep edilmesi hâlinde ilgili dosyalar veya depo kaldırılabilir.
