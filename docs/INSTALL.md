# Kurulum Rehberi

Bu rehber, KYS Monitor'ün bir **ESP32-S3** kartına sıfırdan kurulumunu ve sık karşılaşılan sorunların çözümünü açıklar.

## Gereksinimler

- **Donanım:** ESP32-S3 DevKit v1.3 (SPIRAM destekli model önerilir) ve veri aktaran USB kablosu
- **Ağ:** 2.4 GHz Wi-Fi ağı *(ESP32-S3 yalnızca 2.4 GHz destekler, 5 GHz ağlara bağlanmaz)*
- **Yazılım:** Python 3, `esptool` (`pip install esptool`), güncel MicroPython ESP32-S3 SPIRAM firmware `.bin` dosyası
- **Dosya yükleyici:** Thonny IDE veya `mpremote` (`pip install mpremote`)

---

## 1. Seri Portu Belirleyin

ESP32-S3 kartını USB ile bilgisayara bağlayın:

- **Windows:** Aygıt Yöneticisi → Bağlantı Noktaları (COM ve LPT) altında `COM3`, `COM4` vb.
- **Linux:** `ls /dev/ttyACM* /dev/ttyUSB*` → genellikle `/dev/ttyACM0`
- **macOS:** `ls /dev/cu.usbmodem*` → genellikle `/dev/cu.usbmodem14101`

---

## 2. Flash Belleği Temizleyin ve MicroPython Yükleyin

Aşağıdaki komutlarda seri portu ve indirdiğiniz `.bin` dosya adını kendi kurulumunuza göre değiştirin:

### Windows (PowerShell / CMD)

```powershell
python -m esptool --chip esp32s3 --port COM3 erase_flash
python -m esptool --chip esp32s3 --port COM3 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT.bin
```

### Linux / macOS

```bash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 erase_flash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT.bin
```

> Kart yükleme moduna otomatik geçmezse `BOOT` tuşuna basılı tutarken `RST` tuşuna bir kez basıp bırakın, ardından `BOOT` tuşunu bırakın.

---

## 3. `main.py` Dosyasını Yapılandırın

`main.py` dosyasının üst kısmındaki `AYARLAR` bölümünde en az bir Wi-Fi profili tanımlayın:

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

### Seçenek A — `mpremote` (Hızlı)

```bash
mpremote connect /dev/ttyACM0 fs cp main.py :main.py
mpremote connect /dev/ttyACM0 fs cp index.html :index.html
mpremote connect /dev/ttyACM0 reset
```

*(Windows için `/dev/ttyACM0` yerine `COM3` yazın.)*

### Seçenek B — Thonny IDE

1. Thonny'de sağ alttan **MicroPython (ESP32)** yorumlayıcısını ve doğru portu seçin.
2. `main.py` dosyasını açın → **Dosya → Farklı Kaydet → MicroPython device** → `main.py` olarak kaydedin.
3. `index.html` dosyasını açın → **Dosya → Farklı Kaydet → MicroPython device** → `index.html` olarak kaydedin.
4. Kartın `RST` tuşuna basın veya Thonny'den yeniden başlatın.

---

## 5. Dashboard'a Bağlanın

Seri konsolda şu satırı gördüğünüzde cihaz hazırdır:

```text
[T3] Wi-Fi bağlandı (SSID: EvWiFi / IP: 192.168.1.50)
[T3] Dashboard portu: 80
```

Aynı yerel ağdaki tarayıcıdan `http://192.168.1.50/` adresini açın.

---

## Sorun Giderme

| Belirti | Olası Neden ve Çözüm |
| --- | --- |
| `Wi-Fi bağlantı timeout` | Ağın **2.4 GHz** olduğundan ve SSID/parolanın büyük-küçük harf duyarlı olarak doğru yazıldığından emin olun. |
| `NTP uyarısı` veya TLS hatası | Modeminizin internet erişimini ve DNS çıkışını kontrol edin; TLS sertifika doğrulaması için doğru saat önemlidir. |
| `MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE` (`-30592`) | `t3kys.com` sunucusu yalnızca **TLS 1.3** kabul ediyorsa, standart MicroPython firmware'leri (yalnızca TLS 1.2) el sıkışmayı tamamlayamaz. `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` ile derlenmiş bir ESP32-S3 MicroPython firmware'i gerekir. |
| `Login başarısız; sessionid alınamadı` | **Ayarlar** sekmesinden T3 KYS kullanıcı adı ve parolasını tekrar girip **Kaydet ve Uygula** butonuna basın. |
| `Sunucu WAF challenge döndürdü` | T3 KYS tarafı geçici koruma ekranı döndürdü; cihaz artan bekleme süresiyle otomatik olarak yeniden dener. |
| Dashboard açılmıyor | Bilgisayar/telefonun ESP32-S3 ile aynı yerel ağda olduğunu ve IP adresinin `https://` değil `http://` ile açıldığını kontrol edin. |
| RGB LED farklı renkte/yanmıyor | `main.py` içindeki `LED_PIN` (48) ve `LED_SCK_PIN` (39) değerleri ESP32-S3 DevKit v1.3 içindir; farklı kartlarda uyumsuzluk olabilir. |

---

## Önemli Notlar

- Gerçek Wi-Fi ve T3 KYS parolalarınızı hiçbir zaman herkese açık bir git deposuna yüklemeyin.
- Dashboard'u yalnızca güvendiğiniz yerel ağda kullanın; port 80'i internete açmayın.
- Ayrıntılı güvenlik ve sorumluluk bilgileri için [`SECURITY.md`](../SECURITY.md) ve [`DISCLAIMER.md`](../DISCLAIMER.md) dosyalarına bakın.
