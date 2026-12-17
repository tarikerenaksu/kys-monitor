# ESP32-S3 Hızlı Flash Kurulumu

Ayrıntılı kurulum ve sorun giderme adımları için [`docs/INSTALL.md`](INSTALL.md) dosyasına bakın.

## 1. Firmware Yazma

Seri portunuzu (`COM3` / `/dev/ttyACM0`) ve firmware dosya adını kendi sisteminize göre güncelleyin:

```bash
python -m esptool --chip esp32s3 --port /dev/ttyACM0 erase_flash
python -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash -z 0x0 ESP32_GENERIC_S3-SPIRAM_OCT.bin
```

## 2. Dosya Yükleme (`mpremote`)

Önce `main.py` içindeki `AYARLAR` bölümünde `WIFI_PROFILES` bilgilerini doldurun, ardından yalnızca şu iki dosyayı karta atın:

```bash
mpremote connect /dev/ttyACM0 fs cp main.py :main.py
mpremote connect /dev/ttyACM0 fs cp index.html :index.html
mpremote connect /dev/ttyACM0 reset
```

Kart yeniden başladıktan sonra seri konsolda yazan yerel IP adresini tarayıcıda `http://CIHAZ_IP_ADRESI/` olarak açın.

## Kısa Uyarılar

- ESP32-S3 yalnızca **2.4 GHz** Wi-Fi ağlarına bağlanır.
- Gerçek Wi-Fi veya T3 KYS parolalarını GitHub'a yüklemeyin.
- Dashboard'u internete (port yönlendirme ile) açmayın.
- RGB LED sürücüsü ESP32-S3 DevKit v1.3 (GPIO48) içindir; farklı donanımda kullanım riski kullanıcıya aittir.
- Çalışma sırasında Flash dosya sistemine yazma yapılır; uzun süreli kullanımda Flash aşınması riski kullanıcıya aittir.
