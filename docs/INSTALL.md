# Kurulum Rehberi

Bu rehber, KYS Monitor'ün bir **ESP32-S3** kartına sıfırdan kurulumunu, **TLS 1.3 destekli MicroPython firmware** yüklemesini ve sık karşılaşılan sorunların çözümünü adım adım açıklar.

---

## Gereksinimler

- **Donanım:** ESP32-S3 DevKit v1.3 (8 MB Octal-SPIRAM önerilir) ve veri aktaran USB kablosu
- **Ağ:** 2.4 GHz Wi-Fi ağı *(ESP32-S3 yalnızca 2.4 GHz destekler, 5 GHz ağlara bağlanmaz)*
- **Bilgisayar araçları:** Python 3, `esptool` (`pip install esptool`) ve dosya yüklemek için `mpremote` (`pip install mpremote`) veya Thonny IDE
- **Kurulum dosyaları:** Bu deponun **[GitHub Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest)** sayfasındaki şu 3 dosya:
  - `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin`
  - `main.py`
  - `index.html`

> **Neden standart MicroPython firmware'i yerine Releases'deki `.bin` dosyasını kullanmalısınız?**
> micropython.org üzerinden indirilen standart ESP32-S3 firmware'leri yalnızca **TLS 1.2** etkin olacak şekilde derlenir. `t3kys.com` sunucusu TLS 1.2 bağlantılarını reddedip **TLS 1.3** gerektirdiğinden standart firmware ile `MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE (-30592)` hatası oluşur. Releases sayfasındaki `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin` dosyası `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` ile özel olarak derlenmiştir.
>
> Farklı bir ESP32-S3 varyantı (ör. `SPIRAM`) için kendi firmware'inizi derlemek isterseniz depoyu fork'layıp GitHub **Actions → Build ESP32-S3 MicroPython (TLS 1.3) → Run workflow** üzerinden `.bin` üretebilirsiniz.

---

## 1. Seri Portu Belirleyin

ESP32-S3 kartını USB ile bilgisayara bağlayın:

- **Windows:** Aygıt Yöneticisi → Bağlantı Noktaları (COM ve LPT) altında `COM3`, `COM5` vb.
- **Linux:** `ls /dev/ttyACM* /dev/ttyUSB*` → genellikle `/dev/ttyACM0`
- **macOS:** `ls /dev/cu.usbmodem*` → genellikle `/dev/cu.usbmodem14101`

---

## 2. Flash Belleği Temizleyin ve TLS 1.3 Firmware'ini Yazın

[Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest) sayfasından indirdiğiniz `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin` dosyasının bulunduğu klasörde aşağıdaki komutları kendi seri portunuza göre çalıştırın:

### Windows (PowerShell / CMD)

```powershell
python -m esptool --chip esp32s3 --port COM5 erase_flash
python -m esptool --chip esp32s3 --port COM5 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin
```

### Linux / macOS

```bash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 erase_flash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin
```

> Kart yükleme moduna otomatik geçmezse `BOOT` tuşuna basılı tutarken `RST` tuşuna bir kez basıp bırakın, ardından `BOOT` tuşunu bırakın.

---

## 3. `main.py` Dosyasını Yapılandırın

Releases'den indirdiğiniz `main.py` dosyasını bir metin düzenleyicide açın ve üst kısımdaki `AYARLAR` bölümünde en az bir **2.4 GHz** Wi-Fi profili tanımlayın:

```python
WIFI_PROFILES = [
    {"ssid": "EvWiFi", "password": "EvWiFi_Sifresi"},
    {"ssid": "TelefonHotspot", "password": "Hotspot_Sifresi"},
]

T3_EMAIL = "T3_KYS_KULLANICI_ADI_VEYA_EPOSTA"
T3_PASSWORD = "T3_KYS_SIFRE"
```

- Birden fazla Wi-Fi ağı eklerseniz cihaz sırayla bağlanmayı dener.
- `T3_EMAIL` ve `T3_PASSWORD` alanlarını isterseniz burada doldurabilir, isterseniz cihaz Wi-Fi'ye bağlandıktan sonra web arayüzündeki **Ayarlar** sekmesinden girebilirsiniz.

---

## 4. `main.py` ve `index.html` Dosyalarını Karta Yükleyin

Karta yalnızca bu iki dosyayı **kök dizine ve aynı adlarla** yükleyin:

### Seçenek A — `mpremote` (Önerilen)

```bash
python -m mpremote connect COM5 fs cp main.py :main.py
python -m mpremote connect COM5 fs cp index.html :index.html
python -m mpremote connect COM5 reset
```

*(Linux/macOS için `COM5` yerine `/dev/ttyACM0` veya `/dev/cu.usbmodem*` yazın.)*

### Seçenek B — Thonny IDE

1. Thonny'de sağ alttan **MicroPython (ESP32)** yorumlayıcısını ve doğru seri portu seçin.
2. `main.py` dosyasını açın → **Dosya → Farklı Kaydet → MicroPython device** → `main.py` olarak kaydedin.
3. `index.html` dosyasını açın → **Dosya → Farklı Kaydet → MicroPython device** → `index.html` olarak kaydedin.
4. Kartın `RST` tuşuna basın veya Thonny'den yeniden başlatın.

---

## 5. Dashboard'a Bağlanın

Seri konsolda aşağıdaki çıktıyı gördüğünüzde cihaz hazırdır:

```text
[T3] Wi-Fi bağlandı (SSID: EvWiFi / IP: 192.168.1.50)
[T3] NTP senkronizasyonu başarılı.
[T3] Dashboard portu: 80
[T3] HTTP login başarılı. RAM: 8165008 bytes
[T3] İlk kontrol: ... kayıt / ... program
```

Aynı yerel ağdaki tarayıcıdan `http://192.168.1.50/` adresini açın.

---

## Sorun Giderme

| Belirti | Olası Neden ve Çözüm |
| --- | --- |
| `MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE` (`-30592`) | Kartta standart (TLS 1.2) MicroPython firmware yüklüdür. [Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest) sayfasındaki **`ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin`** dosyasını flashlayın. |
| `Wi-Fi bağlantı timeout` | Ağın **2.4 GHz** olduğundan ve SSID/parolanın büyük-küçük harf duyarlı olarak doğru yazıldığından emin olun. |
| `NTP uyarısı` veya TLS saat hatası | Modeminizin internet erişimini ve DNS çıkışını kontrol edin; TLS sertifika doğrulaması için doğru saat önemlidir. |
| `Login başarısız; sessionid alınamadı` | **Ayarlar** sekmesinden T3 KYS kullanıcı adı ve parolasını tekrar girip **Kaydet ve Uygula** butonuna basın. |
| `Sunucu WAF challenge döndürdü` | T3 KYS geçici koruma yanıtı döndürdü; cihaz artan bekleme süresiyle otomatik yeniden dener. |
| Dashboard açılmıyor | Bilgisayar/telefonun ESP32-S3 ile aynı yerel ağda olduğunu ve adresin `https://` değil **`http://`** ile açıldığını kontrol edin. |
| RGB LED farklı renkte veya yanmıyor | `main.py` içindeki `LED_PIN` (48) ve `LED_SCK_PIN` (39) değerleri ESP32-S3 DevKit v1.3 içindir; farklı kart revizyonlarında uyumsuzluk olabilir. |

---

## Önemli Notlar

- Gerçek Wi-Fi ve T3 KYS parolalarınızı hiçbir zaman herkese açık bir git deposuna yüklemeyin.
- Dashboard'u yalnızca güvendiğiniz yerel ağda kullanın; port 80'i internete açmayın.
- Ayrıntılı güvenlik ve sorumluluk bilgileri için [`SECURITY.md`](../SECURITY.md) ve [`DISCLAIMER.md`](../DISCLAIMER.md) dosyalarına bakın.
