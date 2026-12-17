# ESP32-S3 Hızlı Flash Kurulumu

Ayrıntılı kurulum ve sorun giderme adımları için [`docs/INSTALL.md`](INSTALL.md) dosyasına bakın.

## 1. Releases Dosyalarını İndirin

**[GitHub Releases](https://github.com/tarikerenaksu/kys-monitor/releases/latest)** sayfasından şu 3 dosyayı indirin:

- `ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin` *(TLS 1.3 destekli özel MicroPython firmware — standart MicroPython firmware `t3kys.com` ile çalışmaz)*
- `main.py`
- `index.html`

## 2. TLS 1.3 Firmware Yazma

Seri portunuzu (`COM5` / `/dev/ttyACM0`) kendi sisteminize göre güncelleyin:

```bash
python -m esptool --chip esp32s3 --port COM5 erase_flash
python -m esptool --chip esp32s3 --port COM5 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT-TLS13.bin
```

## 3. Dosya Yükleme (`mpremote`)

Önce `main.py` içindeki `AYARLAR` bölümünde 2.4 GHz `WIFI_PROFILES` bilgilerini doldurun, ardından yalnızca şu iki dosyayı karta atın:

```bash
python -m mpremote connect COM5 fs cp main.py :main.py
python -m mpremote connect COM5 fs cp index.html :index.html
python -m mpremote connect COM5 reset
```

Kart yeniden başladıktan sonra seri konsolda yazan yerel IP adresini tarayıcıda `http://CIHAZ_IP_ADRESI/` olarak açın.

## Kısa Uyarılar

- `t3kys.com` TLS 1.3 zorunlu tuttuğundan **Releases** sayfasındaki `*-TLS13.bin` firmware'i kullanılmalıdır.
- ESP32-S3 yalnızca **2.4 GHz** Wi-Fi ağlarına bağlanır.
- Gerçek Wi-Fi veya T3 KYS parolalarını GitHub'a yüklemeyin.
- Dashboard'u internete (port yönlendirme ile) açmayın.
- RGB LED sürücüsü ESP32-S3 DevKit v1.3 (GPIO48) içindir; farklı donanımda kullanım riski kullanıcıya aittir.
- Çalışma sırasında Flash dosya sistemine yazma yapılır; uzun süreli kullanımda Flash aşınması riski kullanıcıya aittir.
