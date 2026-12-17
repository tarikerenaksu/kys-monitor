# KYS Monitor - ESP32-S3 / MicroPython
# ============================================================
# IMPORTANT SAFETY / USAGE NOTICE
#
# This project is provided "AS IS" and without any warranty.
# Use it at your own risk. The project author accepts no
# responsibility for damage to the ESP32-S3, onboard RGB LED,
# flash storage, connected hardware, accounts, data, or any
# other direct/indirect consequence resulting from use of this
# software or following these instructions.
#
# RGB LED WARNING:
# The onboard RGB LED is driven with a custom SPI/WS2812 method
# tailored for ESP32-S3 DevKit v1.3 (GPIO48). The LED output is
# hardware-dependent and may be unsafe for a different board or
# revision. Incorrect electrical behavior, timing, or hardware
# differences MAY damage the RGB LED.
#
# FLASH WARNING:
# The monitor persists settings, state, application data, change
# history and cached details to the ESP32 flash filesystem. Even
# though writes are deliberately minimized, repeated write cycles
# consume flash endurance. Back up important data and use this
# project only where flash wear is acceptable.
#
# TEKNOFEST NOTICE:
# Unofficial community project. Not affiliated with or endorsed
# by T3 KYS or TEKNOFEST. If removal is requested by the
# organizing body, the author may remove this repository.
# ============================================================

import gc
import os
import random
import socket
import time

try:
    import ujson
except ImportError:
    import json as ujson

try:
    import network
except ImportError:
    network = None

try:
    import machine
except ImportError:
    machine = None

try:
    import urequests
except ImportError:
    urequests = None

try:
    import ssl
except ImportError:
    try:
        import ussl as ssl
    except ImportError:
        ssl = None

try:
    PermissionError
except NameError:
    class PermissionError(Exception):
        pass

# MicroPython / CPython zaman yardımcıları
if hasattr(time, "ticks_ms"):
    _ticks_ms = time.ticks_ms
    _ticks_add = time.ticks_add
    _ticks_diff = time.ticks_diff
else:
    def _ticks_ms():
        return int(time.monotonic() * 1000)

    def _ticks_add(ticks, delta):
        return ticks + delta

    def _ticks_diff(a, b):
        return a - b

if hasattr(time, "sleep_ms"):
    _sleep_ms = time.sleep_ms
else:
    def _sleep_ms(ms):
        time.sleep(max(0, ms) / 1000.0)

if hasattr(time, "sleep_us"):
    _sleep_us = time.sleep_us
else:
    def _sleep_us(us):
        time.sleep(max(0, us) / 1000000.0)

# MicroPython ESP32 epoch'u 2000-01-01, Unix epoch'u 1970-01-01.
EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0

APP_VERSION = "2.0.0"

# ============================================================
# AYARLAR
# ============================================================

# Wi-Fi profilleri: her SSID kendi parolasıyla saklanır.
# WIFI_PROFILES = [{"ssid": "EvWiFi", "password": "12345678"}]
WIFI_PROFILES = [
    {"ssid": "Your_SSID", "password": "password"},
    {"ssid": "Your_SSID2", "password": "password2"},
]

T3_EMAIL = "example@gmail.com"
T3_PASSWORD = "password"

BASE_URL = "https://t3kys.com"
T3_URL = BASE_URL + "/tr/applications/"
LOGIN_URL = BASE_URL + "/en/accounts/login/?next=/en/"
APPLICATIONS_API = (
    BASE_URL + "/tr/mainpage/table-api/my-applications/v2/?format=datatables"
)

# Polling ayarları (saniye)
CHECK_INTERVAL = 1200
MIN_CHECK_INTERVAL = 840
MAX_CHECK_INTERVAL = 3000
JITTER_SECONDS = 120
TRT_OFFSET_SECONDS = 3 * 60 * 60
PAGE_SIZE = 5
HTTP_TIMEOUT = 30

# Flash dosya adları
SETTINGS_FILE = "t3_settings.json"
STATE_FILE = "t3_state.json"
CHANGES_FILE = "t3_changes.json"
SYSTEM_FILE = "t3_system.json"
COMPETITIONS_FILE = "t3_competitions.json"
APPLICATIONS_FILE = "t3_applications.json"
COMPETITION_DETAILS_FILE = "t3_competition_details.json"
CERTIFICATES_FILE = "t3_certificates.json"
HTML_FILE = "index.html"

WEB_PORT = 80
MAX_CHANGES = 200
MAX_HTTP_HEADER_BYTES = 8192
MAX_HTTP_BODY_BYTES = 32768
DETAIL_SCHEMA_VERSION = 7

# Watchdog: yalnızca kararlı kurulumda True yapın.
ENABLE_WATCHDOG = False
WATCHDOG_TIMEOUT_MS = 120000

TRACKED_FIELDS = (
    ("status", "Durum"),
    ("is_eliminated", "Eliminasyon durumu"),
    ("certificate_url", "Sertifika"),
    ("form_link", "Form"),
    ("movements", "Başvuru hareketleri"),
)

STATUS_PRIORITY = {
    "appeal": 6,
    "winner": 5,
    "success": 4,
    "fail": 3,
    "applied": 2,
    "evaluation": 1,
}

# ============================================================
# DAHİLİ RGB LED - SPI TABANLI WS2812 SÜRÜCÜSÜ (ESP32-S3 GPIO48)
# ============================================================

LED_PIN = 48
LED_SCK_PIN = 39
LED_BRIGHTNESS_DIV = 12
LED_SPI_BAUDRATE = 3200000
LED_SPI = None
LED_LAST_COLOR = None
LED_INITIALIZED = False

_led_state = {
    "error": False,
    "login": False,
    "check": False,
}

if machine is not None:
    try:
        machine.freq(240000000)
    except Exception:
        pass
    try:
        LED_SPI = machine.SPI(
            1,
            baudrate=LED_SPI_BAUDRATE,
            sck=machine.Pin(LED_SCK_PIN),
            mosi=machine.Pin(LED_PIN),
        )
        LED_INITIALIZED = True
    except Exception:
        LED_SPI = None
        LED_INITIALIZED = False


def log(text):
    print("[T3] " + str(text))


def free_ram():
    gc.collect()
    if hasattr(gc, "mem_free"):
        try:
            return gc.mem_free()
        except Exception:
            pass
    return -1


def unix_now():
    return int(time.time()) + EPOCH_OFFSET


def to_unix_ts(ts):
    if ts is None:
        return None
    try:
        val = int(float(ts))
    except Exception:
        return None
    if val <= 0:
        return None
    # Eski 2000-epoch kayıtlarını (1970+1.2B öncesi) Unix epoch'a normalize et.
    if val < 1200000000:
        val += 946684800
    return val


def unix_to_localtime(unix_ts, tz_offset=0):
    native = int(unix_ts + tz_offset - EPOCH_OFFSET)
    return time.localtime(native)


def current_year():
    return time.localtime(time.time())[0]


def _led_send_spi(r, g, b, force=False):
    global LED_LAST_COLOR

    if not LED_INITIALIZED or LED_SPI is None:
        return

    r = max(0, min(255, int(r))) // LED_BRIGHTNESS_DIV
    g = max(0, min(255, int(g))) // LED_BRIGHTNESS_DIV
    b = max(0, min(255, int(b))) // LED_BRIGHTNESS_DIV

    color = (r, g, b)
    if (not force) and color == LED_LAST_COLOR:
        return

    buf = bytearray()
    for value in (g, r, b):
        for bit in range(7, -1, -1):
            buf.append(0b1110 if ((value >> bit) & 1) else 0b1000)

    reset = bytearray(50)
    try:
        LED_SPI.write(reset)
        LED_SPI.write(buf)
        LED_SPI.write(reset)
        _sleep_us(80)
        LED_LAST_COLOR = color
    except Exception as exc:
        log("RGB LED SPI yazma hatası: {}".format(exc))


def led_sync(force=False):
    # Öncelik: Okunmamış (Yeşil) > Hata (Kırmızı) > Giriş (Sarı) > Kontrol (Mavi) > Kapalı
    if _unread_changes > 0:
        _led_send_spi(0, 255, 0, force=force)
    elif _led_state["error"]:
        _led_send_spi(255, 0, 0, force=force)
    elif _led_state["login"]:
        _led_send_spi(255, 255, 0, force=force)
    elif _led_state["check"]:
        _led_send_spi(0, 0, 255, force=force)
    else:
        _led_send_spi(0, 0, 0, force=force)


def led_set_error(active):
    _led_state["error"] = bool(active)
    led_sync()


def led_set_login(active):
    _led_state["login"] = bool(active)
    led_sync()


def led_set_check(active):
    _led_state["check"] = bool(active)
    led_sync()


def led_init():
    if not LED_INITIALIZED:
        log("RGB LED SPI başlatılamadı.")
        return
    led_sync(force=True)
    log("RGB LED hazır - SPI {} baud / parlaklık 1/{} / GPIO{}".format(
        LED_SPI_BAUDRATE, LED_BRIGHTNESS_DIV, LED_PIN
    ))


# ============================================================
# GLOBAL DURUM
# ============================================================

def _empty_stats():
    return {
        "success": 0,
        "fail": 0,
        "appeal": 0,
        "evaluation": 0,
        "winner": 0,
        "applied": 0,
    }


monitor_state = {
    "running": False,
    "waiting_login": True,
    "last_check": None,
    "next_check": None,
    "next_check_delay": CHECK_INTERVAL,
    "last_error": None,
    "total_applications": 0,
    "total_programs": 0,
    "first_scan_completed": False,
    "started_at": None,
    "stats": _empty_stats(),
}

# Flash'a yazılmayan çalışma zamanı bayrakları
runtime_flags = {
    "force_check": False,
    "force_reconnect": False,
    "force_relogin": False,
}

settings = {
    "wifi_profiles": [dict(p) for p in WIFI_PROFILES],
    "t3_email": T3_EMAIL,
    "t3_password": T3_PASSWORD,
    "check_interval": CHECK_INTERVAL,
    "min_check_interval": MIN_CHECK_INTERVAL,
    "max_check_interval": MAX_CHECK_INTERVAL,
}

http_session = None
web_server = None
wdt = None
_unread_changes = 0
_last_saved_system_snapshot = None


# ============================================================
# FLASH / JSON YARDIMCILARI
# ============================================================

def load_json(filename, default):
    try:
        with open(filename, "r") as f:
            return ujson.load(f)
    except Exception:
        return default


def save_json(filename, data):
    tmp = filename + ".tmp"
    gc.collect()
    try:
        with open(tmp, "w") as f:
            ujson.dump(data, f)
        gc.collect()
        try:
            try:
                os.remove(filename)
            except OSError:
                pass
            os.rename(tmp, filename)
        except OSError:
            with open(filename, "w") as f:
                ujson.dump(data, f)
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception as exc:
        log("Flash yazma hatası {}: {}".format(filename, exc))
        try:
            os.remove(tmp)
        except OSError:
            pass
    gc.collect()


def _file_size(filename):
    try:
        return os.stat(filename)[6]
    except Exception:
        return None


# ============================================================
# AYAR YÖNETİMİ
# ============================================================

def _sync_globals_from_settings():
    global WIFI_PROFILES, T3_EMAIL, T3_PASSWORD
    global CHECK_INTERVAL, MIN_CHECK_INTERVAL, MAX_CHECK_INTERVAL

    WIFI_PROFILES = settings.get("wifi_profiles", [])
    T3_EMAIL = settings.get("t3_email", "")
    T3_PASSWORD = settings.get("t3_password", "")
    CHECK_INTERVAL = int(settings.get("check_interval", CHECK_INTERVAL))
    MIN_CHECK_INTERVAL = int(settings.get("min_check_interval", MIN_CHECK_INTERVAL))
    MAX_CHECK_INTERVAL = int(settings.get("max_check_interval", MAX_CHECK_INTERVAL))


def normalize_settings(data):
    if not isinstance(data, dict):
        return

    profiles = data.get("wifi_profiles")
    if isinstance(profiles, list):
        clean_profiles = []
        seen_ssids = set()
        for item in profiles:
            if not isinstance(item, dict):
                continue
            ssid = str(item.get("ssid", "")).strip()
            password = str(item.get("password", ""))
            if ssid and ssid not in seen_ssids:
                seen_ssids.add(ssid)
                clean_profiles.append({"ssid": ssid, "password": password})
        settings["wifi_profiles"] = clean_profiles

    if data.get("t3_email") is not None:
        settings["t3_email"] = str(data.get("t3_email")).strip()

    if data.get("t3_password") is not None:
        settings["t3_password"] = str(data.get("t3_password"))

    for key, lower, upper in (
        ("check_interval", 30, 86400),
        ("min_check_interval", 30, 86400),
        ("max_check_interval", 30, 86400),
    ):
        if key in data and data.get(key) is not None:
            try:
                settings[key] = max(lower, min(upper, int(data.get(key))))
            except Exception:
                pass

    if settings["min_check_interval"] > settings["max_check_interval"]:
        settings["min_check_interval"], settings["max_check_interval"] = (
            settings["max_check_interval"],
            settings["min_check_interval"],
        )

    settings["check_interval"] = max(
        settings["min_check_interval"],
        min(settings["max_check_interval"], settings["check_interval"]),
    )


def load_settings():
    data = load_json(SETTINGS_FILE, {})
    normalize_settings(data)
    _sync_globals_from_settings()


def save_settings():
    save_json(
        SETTINGS_FILE,
        {
            "wifi_profiles": settings.get("wifi_profiles", []),
            "t3_email": settings.get("t3_email", ""),
            "t3_password": settings.get("t3_password", ""),
            "check_interval": int(settings.get("check_interval", CHECK_INTERVAL)),
            "min_check_interval": int(settings.get("min_check_interval", MIN_CHECK_INTERVAL)),
            "max_check_interval": int(settings.get("max_check_interval", MAX_CHECK_INTERVAL)),
        },
    )


def sanitize_web_settings(payload):
    # Boş parola alanları mevcut kayıtlı değeri korur.
    if not isinstance(payload, dict):
        return {}

    data = {}
    for key in ("check_interval", "min_check_interval", "max_check_interval", "t3_email"):
        if key in payload:
            data[key] = payload.get(key)

    if "t3_password" in payload and str(payload.get("t3_password") or ""):
        data["t3_password"] = str(payload.get("t3_password"))

    if "wifi_profiles" in payload and isinstance(payload.get("wifi_profiles"), list):
        old_by_ssid = {}
        for item in settings.get("wifi_profiles", []):
            if isinstance(item, dict):
                old_by_ssid[str(item.get("ssid", "")).strip()] = str(item.get("password", ""))

        profiles = []
        for item in payload.get("wifi_profiles", []):
            if not isinstance(item, dict):
                continue
            ssid = str(item.get("ssid", "")).strip()
            if not ssid:
                continue
            incoming = str(item.get("password", "") or "")
            profiles.append({
                "ssid": ssid,
                "password": incoming if incoming else old_by_ssid.get(ssid, ""),
            })
        data["wifi_profiles"] = profiles

    return data


def apply_settings(data, immediate=True):
    global http_session

    old_wifi = [dict(p) for p in WIFI_PROFILES]
    old_email = T3_EMAIL
    old_password = T3_PASSWORD

    normalize_settings(data)
    _sync_globals_from_settings()

    wifi_changed = old_wifi != WIFI_PROFILES
    credentials_changed = (old_email != T3_EMAIL) or (old_password != T3_PASSWORD)

    save_settings()

    if credentials_changed:
        http_session = None
        runtime_flags["force_relogin"] = True

    if wifi_changed:
        runtime_flags["force_reconnect"] = True

    if immediate:
        runtime_flags["force_check"] = True
        monitor_state["next_check"] = unix_now()
        monitor_state["next_check_delay"] = 0

    return {
        "ok": True,
        "wifi_changed": wifi_changed,
        "credentials_changed": credentials_changed,
        "force_check": immediate,
    }


def _credentials_configured():
    return bool(T3_EMAIL and T3_PASSWORD and T3_EMAIL != "example@gmail.com")


def load_all_state():
    global _last_saved_system_snapshot

    load_settings()
    saved = load_json(SYSTEM_FILE, {})
    if isinstance(saved, dict):
        for key in (
            "last_check",
            "next_check",
            "next_check_delay",
            "last_error",
            "total_applications",
            "total_programs",
            "first_scan_completed",
            "stats",
        ):
            if key in saved:
                val = saved[key]
                if key in ("last_check", "next_check"):
                    val = to_unix_ts(val)
                elif key == "stats" and isinstance(val, dict):
                    merged = _empty_stats()
                    for sk in merged:
                        merged[sk] = int(val.get(sk, 0) or 0)
                    val = merged
                monitor_state[key] = val
    _last_saved_system_snapshot = None


def save_monitor_state(force=False):
    global _last_saved_system_snapshot

    # Flash aşınmasını azaltmak için yalnızca kalıcı önemli alanlar değiştiğinde yaz.
    snapshot = {
        "stats": dict(monitor_state.get("stats") or _empty_stats()),
        "total_app": monitor_state.get("total_applications", 0),
        "total_prog": monitor_state.get("total_programs", 0),
        "err": str(monitor_state.get("last_error")),
        "first_scan": bool(monitor_state.get("first_scan_completed", False)),
    }

    if not force and _last_saved_system_snapshot == snapshot:
        return

    save_json(SYSTEM_FILE, monitor_state)
    _last_saved_system_snapshot = snapshot


# ============================================================
# URL / HTML / METİN YARDIMCILARI
# ============================================================

def url_encode(value):
    safe = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789-_.~"
    )
    out = []
    for ch in str(value):
        if ch in safe:
            out.append(ch)
        elif ch == " ":
            out.append("+")
        else:
            for byte in ch.encode("utf-8"):
                out.append("%{:02X}".format(byte))
    return "".join(out)


def url_decode(value):
    if not value:
        return ""
    raw = str(value).replace("+", " ")
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "%" and i + 2 < n:
            try:
                out.append(int(raw[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.extend(ch.encode("utf-8"))
        i += 1
    try:
        return out.decode("utf-8")
    except Exception:
        return out.decode("utf-8", "ignore")


def _remove_html_tags(text):
    out = []
    inside = False
    for ch in text:
        if ch == "<":
            inside = True
        elif ch == ">" and inside:
            inside = False
        elif not inside:
            out.append(ch)
    return "".join(out)


def _decode_html_entities(text):
    for ent, rep in (
        ("&nbsp;", " "),
        ("&amp;", "&"),
        ("&lt;", "<"),
        ("&gt;", ">"),
        ("&quot;", '"'),
        ("&#039;", "'"),
        ("&#39;", "'"),
        ("&#x27;", "'"),
    ):
        if ent in text:
            text = text.replace(ent, rep)
    return text


def _collapse_spaces(text, preserve_newlines=False):
    if not preserve_newlines:
        out = []
        in_space = False
        for ch in text:
            if ch in " \t\r\n\f\xa0":
                if not in_space:
                    out.append(" ")
                    in_space = True
            else:
                out.append(ch)
                in_space = False
        return "".join(out).strip()

    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = _collapse_spaces(line, preserve_newlines=False)
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def clean_html(value):
    if value is None:
        return ""
    text = _remove_html_tags(str(value))
    text = _decode_html_entities(text)
    return _collapse_spaces(text)


def strip_html_text(value, preserve_newlines=False):
    if value is None:
        return ""
    text = str(value)
    for tag in ("script", "style"):
        lower = text.lower()
        pos = 0
        while True:
            a = lower.find("<" + tag, pos)
            if a < 0:
                break
            b = lower.find("</" + tag + ">", a)
            if b < 0:
                text = text[:a]
                break
            text = text[:a] + text[b + len(tag) + 3:]
            lower = text.lower()
            pos = a
    text = _remove_html_tags(text)
    text = _decode_html_entities(text)
    return _collapse_spaces(text, preserve_newlines=preserve_newlines)


def normalize_turkish_text(value):
    text = clean_html(value)
    for old_char, new_char in (
        ("İ", "i"), ("I", "i"), ("ı", "i"),
        ("Ş", "s"), ("ş", "s"),
        ("Ç", "c"), ("ç", "c"),
        ("Ö", "o"), ("ö", "o"),
        ("Ü", "u"), ("ü", "u"),
        ("Ğ", "g"), ("ğ", "g"),
    ):
        text = text.replace(old_char, new_char)
    return text.lower()


def _tokenize_padded(text):
    # Kelime sınırı eşleşmesi için noktalama işaretlerini boşlukla değiştirir.
    norm = normalize_turkish_text(text)
    out = [" "]
    for ch in norm:
        if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
        else:
            if out[-1] != " ":
                out.append(" ")
    if out[-1] != " ":
        out.append(" ")
    return "".join(out)


def extract_url(value):
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if text.startswith("http://") or text.startswith("https://"):
        return text

    lower = text.lower()
    candidates = []
    for marker in (
        'href="', "href='", 'href = "', "href = '",
        'src="', "src='", 'src = "', "src = '",
    ):
        pos = 0
        quote = marker[-1]
        while True:
            found = lower.find(marker, pos)
            if found < 0:
                break
            start_pos = found + len(marker)
            end_pos = text.find(quote, start_pos)
            if end_pos < 0:
                break
            url = text[start_pos:end_pos].strip()
            if url.startswith("//"):
                url = "https:" + url
            elif url.startswith("/"):
                url = BASE_URL + url
            if url.startswith("http://") or url.startswith("https://"):
                candidates.append(url)
            pos = end_pos + 1

    if not candidates:
        return ""

    best = candidates[0]
    best_score = -1000
    for url in candidates:
        u = url.lower()
        score = 0
        if ".pdf" in u:
            score += 100
        if "certificate" in u or "sertifika" in u:
            score += 60
        if "download" in u or "media" in u or "file" in u:
            score += 30
        if "login" in u or "accounts/login" in u:
            score -= 100
        if score > best_score:
            best_score = score
            best = url
    return best


def extract_csrf(html):
    if not html:
        return None
    for marker in ('name="csrfmiddlewaretoken"', "name='csrfmiddlewaretoken'"):
        pos = html.find(marker)
        if pos < 0:
            continue
        tag_start = html.rfind("<input", 0, pos)
        tag_end = html.find(">", pos)
        if tag_start < 0:
            tag_start = max(0, pos - 200)
        if tag_end < 0:
            tag_end = min(len(html), pos + 300)
        tag = html[tag_start:tag_end]

        value_pos = tag.find("value=")
        if value_pos < 0:
            continue
        p = value_pos + 6
        while p < len(tag) and tag[p] in " \t":
            p += 1
        if p >= len(tag) or tag[p] not in ("'", '"'):
            continue
        quote = tag[p]
        end = tag.find(quote, p + 1)
        if end > p:
            return tag[p + 1:end]
    return None


# ============================================================
# HTTP OTURUMU VE T3 KYS GİRİŞİ
# ============================================================

_COOKIE_ATTR_NAMES = (
    "expires", "max-age", "domain", "path",
    "secure", "httponly", "samesite", "priority", "partitioned",
)


class T3Session:

    def __init__(self):
        self.cookies = {}
        self.logged_in = False

    def clear(self):
        self.cookies = {}
        self.logged_in = False

    def cookie_header(self):
        if not self.cookies:
            return ""
        return "; ".join("{}={}".format(k, v) for k, v in self.cookies.items())

    def add_set_cookie_header(self, header_value):
        if not header_value:
            return
        # Tek bir Set-Cookie başlığı: name=val; Path=/; Expires=Thu, 17-Dec-...
        first = header_value.split(";", 1)[0].strip()
        if "=" not in first:
            return
        name, val = first.split("=", 1)
        name = name.strip()
        if name and name.lower() not in _COOKIE_ATTR_NAMES:
            self.cookies[name] = val.strip()

    def update_cookies_from_combined(self, value):
        # urequests gibi tek stringte virgülle birleştirilmiş Set-Cookie'leri güvenle ayrıştır.
        if not value:
            return
        for part in str(value).split(";"):
            seg = part.strip()
            if not seg:
                continue
            # Eğer 'Expires=Thu, 17-Dec-2026..., nextcookie=val' şeklindeyse son virgülden sonrasına bak.
            if "," in seg and "=" in seg:
                after_comma = seg.rsplit(",", 1)[-1].strip()
                if "=" in after_comma:
                    seg = after_comma
            if "=" not in seg:
                continue
            name, val = seg.split("=", 1)
            name = name.strip()
            if name and name.lower() not in _COOKIE_ATTR_NAMES and " " not in name:
                self.cookies[name] = val.strip()

    def update_cookies(self, response):
        try:
            headers = getattr(response, "headers", None)
            if isinstance(headers, dict):
                for k, v in headers.items():
                    if str(k).lower() == "set-cookie":
                        self.update_cookies_from_combined(v)
        except Exception:
            pass

    def headers(self, extra=None):
        h = {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 "
                "Mobile/15E148 Safari/604.1"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
            "Connection": "close",
            "Upgrade-Insecure-Requests": "1",
        }
        cookie = self.cookie_header()
        if cookie:
            h["Cookie"] = cookie
        if extra:
            for k, v in extra.items():
                h[k] = v
        return h


def _is_waf_body(status_code, body_text):
    if status_code not in (202, 403):
        return False
    low = (body_text or "").lower()
    for marker in ("challenge.js", "awswaf", "aws-waf-token", "awswaf-captcha"):
        if marker in low:
            return True
    return False


def waf_detected(response):
    status = getattr(response, "status_code", 200)
    if status not in (202, 403):
        return False
    try:
        return _is_waf_body(status, response.text)
    except Exception:
        return False


def _parse_url(url):
    proto, rest = url.split("://", 1)
    if "/" in rest:
        host_port, path = rest.split("/", 1)
        path = "/" + path
    else:
        host_port = rest
        path = "/"
    if ":" in host_port:
        host, port_s = host_port.rsplit(":", 1)
        port = int(port_s)
    else:
        host = host_port
        port = 443 if proto.lower() == "https" else 80
    return proto.lower(), host, port, path


def _wrap_tls_socket(sock, host):
    if ssl is None:
        raise RuntimeError("SSL modülü mevcut değil.")
    try:
        if hasattr(ssl, "wrap_socket"):
            try:
                return ssl.wrap_socket(sock, server_hostname=host)
            except TypeError:
                return ssl.wrap_socket(sock)
        ctx = ssl.create_default_context()
        return ctx.wrap_socket(sock, server_hostname=host)
    except OSError as exc:
        if "-30592" in str(exc) or "MBEDTLS_ERR_SSL_FATAL_ALERT_MESSAGE" in str(exc):
            raise OSError(
                "TLS el sıkışma reddedildi (-30592): {} muhtemelen TLS 1.3 gerektiriyor; "
                "mevcut MicroPython firmware yalnızca TLS 1.2 destekliyor.".format(host)
            )
        raise


def _read_exact(stream, n):
    chunks = []
    remaining = n
    while remaining > 0:
        data = stream.read(min(2048, remaining))
        if not data:
            break
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


def _read_chunked_body(stream, max_bytes):
    chunks = []
    total = 0
    while True:
        line = stream.readline()
        if not line:
            break
        size_hex = line.split(b";", 1)[0].strip()
        if not size_hex:
            continue
        size = int(size_hex, 16)
        if size == 0:
            break
        to_read = min(size, max(0, max_bytes - total))
        if to_read > 0:
            part = _read_exact(stream, to_read)
            chunks.append(part)
            total += len(part)
        # Kalan byte ve CRLF'yi tüket
        leftover = size - to_read
        while leftover > 0:
            skip = stream.read(min(1024, leftover))
            if not skip:
                break
            leftover -= len(skip)
        stream.readline()
        if total >= max_bytes:
            break
    return b"".join(chunks)


def _https_raw_request(method, url, headers=None, body=None, read_body=True, max_body=98304):
    proto, host, port, path = _parse_url(url)
    addr = socket.getaddrinfo(host, port)[0][-1]
    raw_sock = socket.socket()
    raw_sock.settimeout(HTTP_TIMEOUT)
    s = None
    try:
        gc.collect()
        raw_sock.connect(addr)
        s = _wrap_tls_socket(raw_sock, host) if proto == "https" else raw_sock

        body_bytes = body.encode("utf-8") if isinstance(body, str) else (body or b"")
        req_headers = dict(headers or {})
        if body_bytes and "Content-Length" not in req_headers:
            req_headers["Content-Length"] = str(len(body_bytes))

        req_lines = [
            "{} {} HTTP/1.0".format(method, path).encode("utf-8"),
            "Host: {}".format(host).encode("utf-8"),
        ]
        for k, v in req_headers.items():
            req_lines.append("{}: {}".format(k, v).encode("utf-8"))
        req_lines.append(b"")
        req_lines.append(body_bytes)
        req_data = b"\r\n".join(req_lines)

        if hasattr(s, "write"):
            s.write(req_data)
        else:
            s.sendall(req_data)
        del req_lines, req_data, body_bytes
        gc.collect()

        # CPython SSLSocket'te readline için makefile gerekebilir; MicroPython'da s.readline() doğrudan var.
        stream = s if hasattr(s, "readline") else s.makefile("rb")

        status_line = stream.readline()
        parts = status_line.split(None, 2)
        if len(parts) < 2:
            raise RuntimeError("Geçersiz HTTP yanıtı ({})".format(method))
        status_code = int(parts[1])

        set_cookies = []
        resp_headers = {}
        while True:
            line = stream.readline()
            if not line or line == b"\r\n":
                break
            text = line.decode("utf-8", "ignore").strip()
            if ":" not in text:
                continue
            hname, hval = text.split(":", 1)
            hname_low = hname.strip().lower()
            hval = hval.strip()
            if hname_low == "set-cookie":
                set_cookies.append(hval)
            else:
                resp_headers[hname_low] = hval

        body_text = ""
        if read_body:
            if "chunked" in resp_headers.get("transfer-encoding", "").lower():
                raw_body = _read_chunked_body(stream, max_body)
            elif "content-length" in resp_headers:
                try:
                    clen = min(max_body, int(resp_headers["content-length"]))
                except Exception:
                    clen = max_body
                raw_body = _read_exact(stream, clen)
            else:
                chunks = []
                total = 0
                while total < max_body:
                    chunk = stream.read(min(2048, max_body - total))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                raw_body = b"".join(chunks)
            body_text = raw_body.decode("utf-8", "ignore")
            del raw_body

        return status_code, resp_headers, set_cookies, body_text
    finally:
        for obj in (s, raw_sock):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
        gc.collect()


def t3_login():
    global http_session

    led_set_error(False)
    led_set_login(True)
    max_attempts = 3
    last_error = None

    try:
        for attempt in range(1, max_attempts + 1):
            session = T3Session()
            html = None
            csrf = None
            payload = None
            try:
                gc.collect()
                log("Login başlatılıyor ({}/{})...".format(attempt, max_attempts))

                # 1) Login sayfası: tüm Set-Cookie başlıklarını ve CSRF token'ı al.
                status, _, cookies, html = _https_raw_request(
                    "GET",
                    LOGIN_URL,
                    headers=session.headers(),
                    read_body=True,
                )
                for c in cookies:
                    session.add_set_cookie_header(c)

                if _is_waf_body(status, html):
                    raise RuntimeError("Sunucu WAF challenge döndürdü.")
                if status != 200:
                    raise RuntimeError("Login GET HTTP {}".format(status))

                csrf = extract_csrf(html)
                del html
                html = None
                gc.collect()

                if not csrf:
                    raise RuntimeError("CSRF token bulunamadı.")

                payload = "csrfmiddlewaretoken={}&login={}&password={}".format(
                    url_encode(csrf),
                    url_encode(T3_EMAIL),
                    url_encode(T3_PASSWORD),
                )
                del csrf
                csrf = None
                gc.collect()

                # 2) Login POST: sessionid cookie'sini yakala.
                log("Login POST gönderiliyor...")
                post_headers = session.headers({
                    "Referer": LOGIN_URL,
                    "Origin": BASE_URL,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Content-Length": str(len(payload)),
                })
                status, _, cookies, _ = _https_raw_request(
                    "POST",
                    LOGIN_URL,
                    headers=post_headers,
                    body=payload,
                    read_body=False,
                )
                del payload, post_headers
                payload = None
                gc.collect()

                for c in cookies:
                    session.add_set_cookie_header(c)

                if status in (202, 403):
                    raise RuntimeError("Login reddedildi: HTTP {}".format(status))
                if status not in (200, 301, 302, 303):
                    raise RuntimeError("Login POST HTTP {}".format(status))

                if "sessionid" not in session.cookies:
                    raise RuntimeError("Login başarısız; kullanıcı adı/parola hatalı veya sessionid alınamadı.")

                session.logged_in = True
                http_session = session
                log("HTTP login başarılı. RAM: {} bytes".format(free_ram()))
                return

            except (OSError, RuntimeError) as exc:
                last_error = exc
                retryable = isinstance(exc, OSError)
                text = str(exc).upper()
                for token in ("ECONNABORTED", "ETIMEDOUT", "ECONNRESET", "EPIPE", "EHOSTUNREACH"):
                    if token in text:
                        retryable = True
                        break

                log("Login hatası [{}] deneme {}/{}: {}".format(
                    type(exc).__name__, attempt, max_attempts, exc
                ))
                if attempt >= max_attempts or not retryable:
                    led_set_error(True)
                    raise
                _sleep_ms(500 * attempt)
            finally:
                html = None
                csrf = None
                payload = None
                gc.collect()

        led_set_error(True)
        raise RuntimeError("Login başarısız: {}".format(last_error))
    finally:
        led_set_login(False)


# ============================================================
# T3 KYS BAŞVURU API
# ============================================================

def iter_application_rows():
    if http_session is None or not http_session.logged_in:
        raise RuntimeError("HTTP oturumu aktif değil.")
    if urequests is None:
        raise RuntimeError("urequests modülü mevcut değil.")

    start = 0
    draw = 1
    seen_ids = set()
    total_seen = 0

    while True:
        url = "{}&draw={}&start={}&length={}&search=".format(
            APPLICATIONS_API, draw, start, PAGE_SIZE
        )
        response = None
        raw = None
        data = None

        try:
            gc.collect()
            response = urequests.get(
                url,
                headers=http_session.headers({
                    "Referer": T3_URL,
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/plain, */*",
                }),
                timeout=HTTP_TIMEOUT,
            )
            if waf_detected(response):
                raise RuntimeError("Başvuru API'sinde WAF challenge.")
            if response.status_code in (401, 403):
                raise PermissionError("API oturumu reddetti: HTTP {}".format(response.status_code))
            if response.status_code != 200:
                raise RuntimeError("Başvuru API HTTP {}".format(response.status_code))
            raw = response.text
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            response = None

        try:
            data = ujson.loads(raw)
        finally:
            raw = None

        rows = data.get("data", [])
        if not isinstance(rows, list):
            del data
            raise RuntimeError("API data alanı liste değil.")

        row_count = len(rows)
        total = data.get("recordsFiltered", data.get("recordsTotal", total_seen + row_count))
        try:
            total = int(total)
        except Exception:
            total = total_seen + row_count

        added_in_page = 0
        for record in rows:
            record_id = record.get("id")
            if record_id is None:
                continue
            key = str(record_id)
            if key in seen_ids:
                continue
            seen_ids.add(key)
            total_seen += 1
            added_in_page += 1
            yield record

        del rows, data
        gc.collect()

        if (
            row_count == 0
            or total_seen >= total
            or row_count < PAGE_SIZE
            or draw >= 50
            or (row_count > 0 and added_in_page == 0)
        ):
            break

        start += row_count
        draw += 1
        poll_web_server()
        _sleep_ms(150)

    del seen_ids
    gc.collect()


# ============================================================
# SINIFLANDIRMA, DURUM KARŞILAŞTIRMA VE DEĞİŞİKLİKLER
# ============================================================

def extract_competition_year(program):
    text = str(program or "")
    i = 0
    n = len(text)
    while i + 3 < n:
        if (
            "0" <= text[i] <= "9"
            and "0" <= text[i + 1] <= "9"
            and "0" <= text[i + 2] <= "9"
            and "0" <= text[i + 3] <= "9"
        ):
            # 4 haneli yılın uzun bir ID sayısının parçası olmadığından emin ol.
            left_ok = (i == 0) or not ("0" <= text[i - 1] <= "9")
            right_ok = (i + 4 >= n) or not ("0" <= text[i + 4] <= "9")
            if left_ok and right_ok:
                year = int(text[i:i + 4])
                if 2000 <= year <= 2099:
                    return year
        i += 1
    return None


def _has_any_token(padded, tokens):
    for tok in tokens:
        if tok in padded:
            return True
    return False


_TOKENS_APPEAL = (" itiraz", " appeal")
_TOKENS_WINNER = (" kazanan", " winner", " derece", " sampiyon")
_TOKENS_SUCCESS = (" basarili", " finalist", " success")
_TOKENS_FAIL = (
    " elendi", " elenmis", " elenen", " eleme",
    " basarisiz", " failed", " reject", " reddedil", " iptal",
)
_TOKENS_APPLIED = (
    " basvuru alindi ",
    " basvurunuz alindi ",
    " basvurunuz alinmistir ",
    " basvuru alinmistir ",
    " basvuru onaylandi ",
    " application received ",
    " received application ",
)


def classify_competition(program, status, movements, is_eliminated=None):
    now_year = current_year()
    year = extract_competition_year(program)
    if year is None:
        year = extract_competition_year(movements)

    status_clean = clean_html(status)
    status_pad = _tokenize_padded(status_clean)
    moves_pad = _tokenize_padded(movements)

    # 1) Öncelikle güncel status alanına bak (geçmiş aşamadaki "Başarılı" yeni "Elendi"yi ezmemeli).
    if _has_any_token(status_pad, _TOKENS_APPEAL):
        return "appeal", year, "⚖", status_clean or "İtiraz"

    if _has_any_token(status_pad, _TOKENS_WINNER):
        return "winner", year, "🏆", status_clean or "Kazanan"

    if _has_any_token(status_pad, _TOKENS_FAIL):
        return "fail", year, "✕", status_clean or "Başarısız"

    if _has_any_token(status_pad, _TOKENS_SUCCESS):
        return "success", year, "✓", status_clean or "Başarılı"

    if _has_any_token(status_pad, _TOKENS_APPLIED):
        return "applied", year, "🎫", status_clean or "BAŞVURU ALINDI"

    # 2) API eliminasyon bayrağı kesin True ise (ve status kazanan/itiraz/başarılı değilse) fail.
    if is_eliminated is True:
        return "fail", year, "✕", status_clean or "Başarısız"

    # 3) Status kararlı sonuç vermediyse movements metnine bak (fail öncelikli: geçmiş başarılıyı elenme ezer).
    if _has_any_token(moves_pad, _TOKENS_APPEAL):
        return "appeal", year, "⚖", status_clean or "İtiraz"

    if _has_any_token(moves_pad, _TOKENS_WINNER):
        return "winner", year, "🏆", status_clean or "Kazanan"

    if _has_any_token(moves_pad, _TOKENS_FAIL):
        return "fail", year, "✕", status_clean or "Başarısız"

    if _has_any_token(moves_pad, _TOKENS_SUCCESS):
        return "success", year, "✓", status_clean or "Başarılı"

    if _has_any_token(moves_pad, _TOKENS_APPLIED):
        return "applied", year, "🎫", status_clean or "BAŞVURU ALINDI"

    # 4) Geçmiş yıllara ait sonuçsuz kayıtlar artık değerlendirmede değil, Başarısız kabul edilir.
    # Gelecek yıl başvuruları (year > now_year) ise değerlendirmede kalır.
    if year is not None and year < now_year:
        return "fail", year, "✕", status_clean or "Başarısız"

    return "evaluation", year, "⌛", status_clean or "Değerlendirme"


def build_statistics(competitions):
    stats = _empty_stats()
    for item in competitions:
        key = item.get("status_key", "evaluation")
        if key in stats:
            stats[key] += 1
    return stats


def build_competitions(records):
    result = {}

    for record in records:
        program = clean_html(record.get("program"))
        if not program:
            continue

        item = result.get(program)
        if item is None:
            item = {
                "program": program,
                "ids": [],
                "statuses": [],
                "count": 0,
                "last_change": None,
                "status_key": "evaluation",
                "status_icon": "⌛",
                "status_label": "Değerlendirme",
                "competition_year": None,
            }
            result[program] = item

        record_id = str(record.get("id", ""))
        if record_id and record_id not in item["ids"]:
            item["ids"].append(record_id)

        status = clean_html(record.get("status"))
        movements = clean_html(record.get("movements"))
        is_elim = record.get("is_eliminated")

        if "status_key" in record and "status_label" in record and "status_icon" in record:
            status_key = record["status_key"]
            competition_year = record.get("competition_year")
            status_icon = record["status_icon"]
            status_label = record["status_label"]
        else:
            status_key, competition_year, status_icon, status_label = classify_competition(
                program, status, movements, is_eliminated=is_elim
            )

        if status and status not in item["statuses"]:
            item["statuses"].append(status)

        current_key = item.get("status_key", "evaluation")
        if STATUS_PRIORITY.get(status_key, 1) >= STATUS_PRIORITY.get(current_key, 1):
            item["status_key"] = status_key
            item["status_icon"] = status_icon
            item["status_label"] = status_label

        if competition_year is not None:
            item["competition_year"] = competition_year
        item["count"] += 1

    values = list(result.values())
    values.sort(key=lambda x: x["program"].lower())
    return values


def make_state(record):
    return {
        "id": str(record.get("id", "")),
        "program": clean_html(record.get("program")),
        "status": clean_html(record.get("status")),
        "is_eliminated": record.get("is_eliminated"),
        "certificate_url": extract_url(record.get("certificate_url")),
        "form_link": clean_html(record.get("form_link")),
        "movements": clean_html(record.get("movements")),
    }


def make_application_view_from_state(state, record):
    program = state.get("program", "")
    status = state.get("status", "")
    movements = state.get("movements", "")
    is_elim = state.get("is_eliminated")

    status_key, competition_year, status_icon, status_label = classify_competition(
        program, status, movements, is_eliminated=is_elim
    )
    return {
        "id": state.get("id", ""),
        "program": program,
        "created_at": clean_html(record.get("created_at")),
        "status": status,
        "status_key": status_key,
        "status_icon": status_icon,
        "status_label": status_label,
        "competition_year": competition_year,
        "is_eliminated": is_elim,
        "applicant_or_team": clean_html(record.get("applicant_or_team")),
        "movements": movements,
        "certificate_url": state.get("certificate_url", ""),
    }


def compare_states(old, new):
    changes = []
    for field, label in TRACKED_FIELDS:
        old_value = old.get(field)
        new_value = new.get(field)
        if old_value != new_value:
            changes.append({
                "field": field,
                "label": label,
                "old": old_value,
                "new": new_value,
            })
    return changes


def load_changes():
    data = load_json(CHANGES_FILE, [])
    return data if isinstance(data, list) else []


def save_changes(changes):
    if len(changes) > MAX_CHANGES:
        del changes[:-MAX_CHANGES]
    save_json(CHANGES_FILE, changes)


def add_change(state, field_changes, seq=0):
    return {
        "id": "{}_{}_{}".format(state.get("id"), _ticks_ms(), seq),
        "timestamp": unix_now(),
        "read": False,
        "record_id": str(state.get("id")),
        "program": clean_html(state.get("program")),
        "changes": field_changes,
    }


def rebuild_cached_classification():
    """Flash'taki başvuruları güncel sınıflandırmayla yeniler; değişiklik yoksa Flash'a yazmaz."""
    try:
        cached = load_json(APPLICATIONS_FILE, [])
        if not isinstance(cached, list) or not cached:
            return

        changed = False
        rebuilt = []
        for item in cached:
            if not isinstance(item, dict):
                continue
            program = clean_html(item.get("program"))
            status = clean_html(item.get("status"))
            movements = clean_html(item.get("movements"))
            is_elim = item.get("is_eliminated")
            key, year, icon, label = classify_competition(
                program, status, movements, is_eliminated=is_elim
            )
            if (
                item.get("status_key") != key
                or item.get("status_icon") != icon
                or item.get("status_label") != label
                or item.get("competition_year") != year
            ):
                item["status_key"] = key
                item["status_icon"] = icon
                item["status_label"] = label
                item["competition_year"] = year
                changed = True
            rebuilt.append(item)

        competitions = build_competitions(rebuilt)
        monitor_state["stats"] = build_statistics(competitions)
        monitor_state["total_programs"] = len(competitions)
        monitor_state["total_applications"] = len(rebuilt)

        if changed:
            save_json(APPLICATIONS_FILE, rebuilt)
            save_json(COMPETITIONS_FILE, competitions)
            save_monitor_state()

        del competitions, rebuilt, cached
        gc.collect()
    except Exception as exc:
        log("Önbellek sınıflandırma yenileme hatası: {}".format(exc))


# ============================================================
# TARİH / ZAMAN PARSE VE ADAPTİF KONTROL ZAMANLAMASI
# ============================================================

def parse_record_timestamp(value):
    if value is None:
        return -1
    if isinstance(value, (int, float)):
        return float(value)

    raw = str(value).strip()
    if not raw:
        return -1

    try:
        normalized = raw.replace("T", " ").replace("Z", "")
        if "+" in normalized:
            normalized = normalized.split("+", 1)[0]
        if "." in normalized and "-" in normalized:
            # ISO milisaniye: 2026-03-10 12:00:00.123
            normalized = normalized.split(".", 1)[0]

        parts = normalized.split(" ", 1)
        date_part = parts[0]
        time_part = parts[1][:8] if len(parts) > 1 else "00:00:00"

        year = month = day = 0
        if "-" in date_part:
            d = date_part.split("-")
            if len(d) >= 3:
                year, month, day = int(d[0]), int(d[1]), int(d[2])
        elif "." in date_part:
            # Türkçe tarih biçimi: DD.MM.YYYY
            d = date_part.split(".")
            if len(d) >= 3:
                day, month, year = int(d[0]), int(d[1]), int(d[2])
        elif "/" in date_part:
            d = date_part.split("/")
            if len(d) >= 3:
                if len(d[0]) == 4:
                    year, month, day = int(d[0]), int(d[1]), int(d[2])
                else:
                    day, month, year = int(d[0]), int(d[1]), int(d[2])

        if year < 1970 or not (1 <= month <= 12) or not (1 <= day <= 31):
            return -1

        t = time_part.split(":")
        hour = int(t[0]) if len(t) >= 1 and t[0].isdigit() else 0
        minute = int(t[1]) if len(t) >= 2 and t[1].isdigit() else 0
        second = int(t[2]) if len(t) >= 3 and t[2].isdigit() else 0

        # Sıralama için taşmasız ve epoch'tan bağımsız sayısal anahtar: YYYYMMDDHHMMSS
        return float(
            "{:04d}{:02d}{:02d}{:02d}{:02d}{:02d}".format(
                year, month, day, hour, minute, second
            )
        )
    except Exception:
        return -1


def announcement_hour_histogram():
    histogram = [0] * 24
    changes = load_changes()
    for item in changes[-MAX_CHANGES:]:
        try:
            uts = to_unix_ts(item.get("timestamp"))
            if uts is None:
                continue
            lt = unix_to_localtime(uts, TRT_OFFSET_SECONDS)
            hour = int(lt[3])
            if 0 <= hour < 24:
                histogram[hour] += 1
        except Exception:
            pass
    return histogram


def calculate_next_delay():
    hist = announcement_hour_histogram()
    total = sum(hist)

    min_delay = max(30, int(MIN_CHECK_INTERVAL))
    max_delay = max(min_delay, int(MAX_CHECK_INTERVAL))
    nominal = max(min_delay, min(max_delay, int(CHECK_INTERVAL)))
    jitter = min(JITTER_SECONDS, max(0, (max_delay - min_delay) // 2))

    if total <= 0:
        base = nominal + (random.randint(-jitter, jitter) if jitter > 0 else 0)
        return max(min_delay, min(max_delay, base))

    try:
        current_hour = unix_to_localtime(unix_now(), TRT_OFFSET_SECONDS)[3]
    except Exception:
        current_hour = 12

    score = 0
    for offset in (-2, -1, 0, 1, 2):
        hour = (current_hour + offset) % 24
        score += hist[hour] * (3 if offset == 0 else 1)

    peak = max(hist) if hist else 0
    probability = min(1.0, score / float(max(1, peak * 3))) if peak > 0 else 0.0

    delay = max_delay - int((max_delay - min_delay) * probability)
    if jitter > 0:
        delay += random.randint(-jitter, jitter)
    return max(min_delay, min(max_delay, delay))


def schedule_next_check():
    delay = calculate_next_delay()
    monitor_state["next_check"] = unix_now() + delay
    monitor_state["next_check_delay"] = delay
    return delay


# ============================================================
# YARIŞMA DETAYI HTML PARSER VE ÖNBELLEK
# ============================================================

def _find_all_positions_bytes(data, marker, start_pos=0):
    positions = []
    pos = max(0, int(start_pos))
    step = len(marker)
    if step <= 0:
        return positions
    n = len(data)
    while pos < n:
        found = data.find(marker, pos)
        if found < 0:
            break
        positions.append(found)
        pos = found + step
    return positions


def _extract_div_from_pos_bytes(data, div_start, max_span=98304):
    # MicroPython'da bytes.find(sub, pos) O(1) offset kullanır; str.find UTF-8 yüzünden O(pos)'tur.
    window = data[div_start:div_start + max_span]
    pos = 0
    depth = 0
    n = len(window)
    while pos < n:
        open_pos = window.find(b"<div", pos)
        close_pos = window.find(b"</div", pos)
        if close_pos < 0:
            return b""
        if open_pos >= 0 and open_pos < close_pos:
            depth += 1
            gt = window.find(b">", open_pos)
            if gt < 0:
                return b""
            pos = gt + 1
        else:
            depth -= 1
            gt = window.find(b">", close_pos)
            pos = (gt + 1) if gt >= 0 else (close_pos + 6)
            if depth == 0:
                return window[:pos]
    return b""


def _extract_div_by_id_bytes(data, element_id):
    if not element_id:
        return ""
    eid = element_id.encode("utf-8")
    p1 = data.find(b'id="' + eid + b'"')
    p2 = data.find(b"id='" + eid + b"'")
    if p1 < 0 and p2 < 0:
        return ""
    id_pos = p1 if p2 < 0 or (0 <= p1 < p2) else p2
    search_from = max(0, id_pos - 512)
    div_start = data.rfind(b"<div", search_from, id_pos)
    if div_start < 0:
        return ""
    block = _extract_div_from_pos_bytes(data, div_start)
    return block.decode("utf-8", "ignore") if block else ""


def _find_attr_target_ids(block, attr_name="data-bs-target"):
    result = []
    pos = 0
    m1 = attr_name + '="'
    m2 = attr_name + "='"
    while True:
        p1 = block.find(m1, pos)
        p2 = block.find(m2, pos)
        if p1 < 0 and p2 < 0:
            break
        if p1 < 0 or (p2 >= 0 and p2 < p1):
            p, quote, adv = p2, "'", len(m2)
        else:
            p, quote, adv = p1, '"', len(m1)
        val_start = p + adv
        val_end = block.find(quote, val_start)
        if val_end < 0:
            break
        val = block[val_start:val_end]
        if val.startswith("#"):
            val = val[1:]
        if val and val not in result:
            result.append(val)
        pos = val_end + 1
    return result


def _extract_div_from_pos(html, div_start):
    pos = div_start
    depth = 0
    n = len(html)
    while pos < n:
        open_pos = html.find("<div", pos)
        close_pos = html.find("</div", pos)
        if close_pos < 0:
            return ""
        if open_pos >= 0 and open_pos < close_pos:
            depth += 1
            gt = html.find(">", open_pos)
            if gt < 0:
                return ""
            pos = gt + 1
        else:
            depth -= 1
            gt = html.find(">", close_pos)
            pos = (gt + 1) if gt >= 0 else (close_pos + 6)
            if depth == 0:
                return html[div_start:pos]
    return ""


def _extract_div_by_id(html, element_id):
    if not element_id:
        return ""
    p1 = html.find('id="' + element_id + '"')
    p2 = html.find("id='" + element_id + "'")
    if p1 < 0 and p2 < 0:
        return ""
    id_pos = p1 if p2 < 0 or (0 <= p1 < p2) else p2
    div_start = html.rfind("<div", 0, id_pos)
    return _extract_div_from_pos(html, div_start) if div_start >= 0 else ""


def _extract_first_div_class(fragment, class_token):
    p1 = fragment.find('class="' + class_token)
    p2 = fragment.find("class='" + class_token)
    if p1 < 0 and p2 < 0:
        return ""
    p = p1 if p2 < 0 or (0 <= p1 < p2) else p2
    div_start = fragment.rfind("<div", 0, p)
    return _extract_div_from_pos(fragment, div_start) if div_start >= 0 else ""


def _extract_all_divs_by_class(fragment, class_token):
    result = []
    search = 0
    m1 = 'class="' + class_token
    m2 = "class='" + class_token
    while True:
        p1 = fragment.find(m1, search)
        p2 = fragment.find(m2, search)
        if p1 < 0 and p2 < 0:
            break
        p = p1 if p2 < 0 or (0 <= p1 < p2) else p2
        div_start = fragment.rfind("<div", 0, p)
        if div_start < 0:
            break
        block = _extract_div_from_pos(fragment, div_start)
        if not block:
            break
        result.append(block)
        search = div_start + len(block)
    return result


def _extract_inner_text_after(fragment, marker):
    p = fragment.find(marker)
    if p < 0:
        return ""
    gt = fragment.find(">", p)
    if gt < 0:
        return ""
    lt = fragment.find("<", gt + 1)
    if lt < 0:
        return ""
    return strip_html_text(fragment[gt + 1:lt])


def _extract_numeric_token(text):
    s = str(text or "")
    i = 0
    n = len(s)
    while i < n:
        if "0" <= s[i] <= "9":
            j = i
            while j < n and "0" <= s[j] <= "9":
                j += 1
            if j < n and s[j] in ".,":
                k = j + 1
                if k < n and "0" <= s[k] <= "9":
                    while k < n and "0" <= s[k] <= "9":
                        k += 1
                    return s[i:k]
            return s[i:j]
        i += 1
    return None


def _find_next_label(fragment, start_pos):
    best = -1
    for marker in ('class="card-label', "class='card-label"):
        p = fragment.find(marker, start_pos)
        if p >= 0 and (best < 0 or p < best):
            best = p
    return best


def _find_label_text(fragment, label_pos):
    gt = fragment.find(">", label_pos)
    if gt < 0:
        return ""
    tag_start = fragment.rfind("<", 0, label_pos)
    if tag_start < 0:
        return ""
    tag_end = fragment.find(" ", tag_start + 1)
    if tag_end < 0:
        tag_end = fragment.find(">", tag_start + 1)
    tag = fragment[tag_start + 1:tag_end].strip()
    if not tag:
        return ""
    close = "</" + tag + ">"
    lt = fragment.find(close, gt + 1)
    return strip_html_text(fragment[gt + 1:] if lt < 0 else fragment[gt + 1:lt])


def _extract_card_body(section):
    candidates = []
    for marker in ('class="card-body', "class='card-body"):
        p = section.find(marker)
        if p >= 0:
            candidates.append(p)
    if not candidates:
        return ""
    p = min(candidates)
    gt = section.find(">", p)
    if gt < 0:
        return ""
    tag_start = section.rfind("<", 0, p)
    if tag_start < 0:
        return ""
    tag_end = section.find(" ", tag_start + 1)
    if tag_end < 0:
        tag_end = section.find(">", tag_start + 1)
    tag = section[tag_start + 1:tag_end].strip() or "div"
    if tag == "div":
        block = _extract_div_from_pos(section, tag_start)
        if block:
            return block
    close = "</" + tag + ">"
    e = section.find(close, gt + 1)
    return section[gt + 1:] if e < 0 else section[gt + 1:e]


def _parse_modal_evaluations(modal_html):
    if not modal_html:
        return []
    evaluations = []
    seen = set()
    labels = []
    pos = 0
    while True:
        p = _find_next_label(modal_html, pos)
        if p < 0:
            break
        labels.append(p)
        pos = p + 1

    for i, p in enumerate(labels):
        label = _find_label_text(modal_html, p)
        if not label:
            continue
        low = normalize_turkish_text(label)
        if "geri bildirim" in low or "hakem not" in low:
            continue
        section_start = modal_html.find(">", p) + 1
        section_end = labels[i + 1] if i + 1 < len(labels) else len(modal_html)
        section = modal_html[section_start:section_end]
        body_html = _extract_card_body(section)
        body = strip_html_text(body_html or section)
        score = _extract_numeric_token(body)
        if not score and body_html:
            value_pos = body_html.find("value=")
            if value_pos >= 0:
                q1 = body_html.find('"', value_pos)
                q2 = body_html.find("'", value_pos)
                q = q1 if q2 < 0 or (0 <= q1 < q2) else q2
                if q >= 0:
                    qend = body_html.find(body_html[q], q + 1)
                    if qend > q:
                        score = _extract_numeric_token(body_html[q + 1:qend])
        if not score:
            continue
        key = label + "|" + score
        if key not in seen:
            seen.add(key)
            evaluations.append({"name": label, "score": score})
    return evaluations


def _parse_modal_feedback(modal_html):
    notes = []
    seen = set()
    for card in _extract_all_divs_by_class(modal_html, "card border-top-0"):
        label = _extract_inner_text_after(card, 'class="card-label')
        if not label:
            label = _extract_inner_text_after(card, "class='card-label")
        if "geri bildirim" not in normalize_turkish_text(label):
            continue
        body = _extract_first_div_class(card, "card-body")
        if not body:
            continue
        for br in ("<br>", "<br/>", "<br />", "<BR>", "<BR/>", "<BR />", "</p>"):
            body = body.replace(br, "\n")
        note = strip_html_text(body, preserve_newlines=True).replace(" ;", ";")
        if note and note not in seen:
            seen.add(note)
            notes.append(note)
    return notes


def _stage_key_from_title(title):
    upper = strip_html_text(title).upper()
    if "VIDEO" in upper or "VİDEO" in upper:
        return "VIDEO"
    if "PROJE SUNUM" in upper and "HAKEM" in upper:
        return "PROJE_SUNUM"
    for token in (
        "DTR", "ÖTR", "OTR", "ÖDR", "ODR", "PDR",
        "KTR", "STR", "FTR", "PSR", "VTR", "MDR",
    ):
        if token in upper:
            if token == "OTR":
                return "ÖTR"
            if token == "ODR":
                return "ÖDR"
            return token
    return "GENEL"


def _stage_label(stage_key):
    return {
        "DTR": "DTR", "ÖTR": "ÖTR", "OTR": "ÖTR",
        "ÖDR": "ÖDR", "ODR": "ÖDR", "PDR": "PDR",
        "PROJE_SUNUM": "Proje Sunum", "PSR": "PSR",
        "FTR": "FTR", "STR": "STR", "VTR": "VTR",
        "MDR": "MDR", "KTR": "KTR", "VIDEO": "Video",
        "GENEL": "Genel",
    }.get(stage_key, stage_key)


def _generic_stage_key_from_title(title):
    title = strip_html_text(title)
    key = _stage_key_from_title(title)
    if key != "GENEL":
        return key
    compact = title.upper()
    for token in (" HAKEM DEĞERLENDİRME DURUMU", " HAKEM DEGERLENDIRME DURUMU", " DURUMU"):
        compact = compact.replace(token, "")
    compact = compact.replace("/", " ").strip()
    if not compact:
        return "GENEL"
    out = ["CUSTOM_"]
    for ch in compact:
        if ("0" <= ch <= "9") or ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ch == "_":
            out.append(ch)
        else:
            out.append("_")
    res = "".join(out)
    while "__" in res:
        res = res.replace("__", "_")
    return res[:80]


def _stage_label_from_title(title):
    key = _stage_key_from_title(title)
    if key != "GENEL":
        return _stage_label(key)
    clean = strip_html_text(title)
    for suffix in (
        " Hakem Değerlendirme Durumu",
        " Hakem Degerlendirme Durumu",
        " Durumu",
    ):
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)].strip()
    if "/" in clean:
        clean = clean.split("/")[-1].strip()
    return clean or "Genel"


def _extract_modal_title(modal_html):
    if not modal_html:
        return ""
    for marker in ('class="modal-title"', "class='modal-title'"):
        text = _extract_inner_text_after(modal_html, marker)
        if text:
            return text
    return ""


def _extract_modal_score(modal_html):
    if not modal_html:
        return None
    text = strip_html_text(modal_html)
    for marker in ("Hakem Puanı", "Hakem Puani", "Puan :", "Puan:"):
        pos = text.find(marker)
        if pos >= 0:
            score_token = _extract_numeric_token(text[pos:pos + 160])
            if score_token:
                return score_token
    return None


def parse_competition_detail_html(html, fallback_program=""):
    result = {
        "schema_version": DETAIL_SCHEMA_VERSION,
        "program": clean_html(fallback_program),
        "title": "",
        "record_id": "",
        "source_url": "",
        "current_stage": "",
        "score": None,
        "score_date": "",
        "score_evaluation": "",
        "events": [],
        "stages": [],
        "evaluations": [],
        "notes": [],
    }

    raw_str = str(html or "")
    if not raw_str:
        return result

    try:
        raw_bytes = raw_str.encode("utf-8")
        del raw_str
        gc.collect()

        title_pos = raw_bytes.find(b'class="text-dark-75 fw-bold')
        if title_pos >= 0:
            title_chunk = raw_bytes[title_pos:title_pos + 512].decode("utf-8", "ignore")
            title_text = _extract_inner_text_after(title_chunk, 'class="text-dark-75 fw-bold')
            if title_text:
                result["title"] = title_text
        if result["program"]:
            result["title"] = result["program"]

        timeline_positions = _find_all_positions_bytes(raw_bytes, b'class="timeline-item')
        if not timeline_positions:
            timeline_positions = _find_all_positions_bytes(raw_bytes, b"class='timeline-item")

        events = []
        scored = []
        seen_events = set()

        for idx, pos in enumerate(timeline_positions):
            end = timeline_positions[idx + 1] if idx + 1 < len(timeline_positions) else min(len(raw_bytes), pos + 32768)
            block = raw_bytes[pos:min(end, pos + 32768)].decode("utf-8", "ignore")

            event_title = (
                _extract_inner_text_after(block, 'class="text-dark-75 fw-bold')
                or _extract_inner_text_after(block, "class='text-dark-75 fw-bold")
            )
            event_date = (
                _extract_inner_text_after(block, 'style="color:#9d9999">')
                or _extract_inner_text_after(block, "style='color:#9d9999'>")
            )

            event_score = None
            search = 0
            while True:
                p = block.find("Puan :", search)
                if p < 0:
                    p = block.find("Puan:", search)
                if p < 0:
                    break
                tok = _extract_numeric_token(block[p:p + 600])
                if tok:
                    event_score = tok
                search = p + 5

            event = {"date": event_date, "score": event_score, "title": event_title}
            ekey = (event_title, event_date, event_score)
            if ekey not in seen_events and (event_title or event_date or event_score is not None):
                seen_events.add(ekey)
                events.append(event)

            target_ids = _find_attr_target_ids(block)
            detail_modal_ids = []
            for prefix in ("kt_tab_pane_3_", "kt_tab_pane_2_"):
                for tid in target_ids:
                    if prefix in tid and tid not in detail_modal_ids:
                        detail_modal_ids.append(tid)

            for tid in detail_modal_ids:
                modal = _extract_div_by_id_bytes(raw_bytes, tid)
                if not modal:
                    continue
                modal_title = _extract_modal_title(modal)
                modal_score = _extract_modal_score(modal)
                if modal_score is None and event_score is not None:
                    modal_score = event_score

                modal_evals = _parse_modal_evaluations(modal)
                modal_notes = _parse_modal_feedback(modal)
                if modal_score is None and not modal_evals and not modal_notes:
                    continue

                stage_title = modal_title or event_title
                scored.append({
                    "key": _generic_stage_key_from_title(stage_title),
                    "label": _stage_label_from_title(stage_title),
                    "title": stage_title,
                    "score": modal_score,
                    "score_date": event_date,
                    "evaluations": modal_evals,
                    "notes": modal_notes,
                    "events": [event],
                    "score_modal_id": tid,
                    "feedback_modal_id": tid,
                })

        # Timeline puanlı hareketleri eksik stage varsa tamamla.
        for event in events:
            if event.get("score") is None:
                continue
            etitle = event.get("title", "") or ""
            skey = _generic_stage_key_from_title(etitle)
            matched = False
            for existing in scored:
                if existing.get("key") == skey:
                    ee_list = existing.setdefault("events", [])
                    if event not in ee_list:
                        ee_list.append(event)
                    matched = True
                    break
            if not matched:
                scored.append({
                    "key": skey,
                    "label": _stage_label_from_title(etitle),
                    "title": etitle,
                    "score": event.get("score"),
                    "score_date": event.get("date", ""),
                    "evaluations": [],
                    "notes": [],
                    "events": [event],
                    "score_modal_id": "",
                    "feedback_modal_id": "",
                })

        # Aynı key'e sahip modalları tek stage altında zenginleştirerek birleştir.
        stages = []
        by_key = {}
        for item in scored:
            key = item.get("key") or "GENEL"
            existing = by_key.get(key)
            if existing is None:
                by_key[key] = item
                stages.append(item)
                continue
            if len(item.get("evaluations") or []) > len(existing.get("evaluations") or []):
                existing["evaluations"] = item["evaluations"]
            if len(item.get("notes") or []) > len(existing.get("notes") or []):
                existing["notes"] = item["notes"]
            for field in ("score", "score_date", "score_modal_id", "feedback_modal_id"):
                if not existing.get(field) and item.get(field):
                    existing[field] = item[field]

        result["events"] = events
        result["stages"] = stages
        if stages:
            cur = stages[0]
            result["current_stage"] = cur.get("key", "")
            result["score"] = cur.get("score")
            result["score_date"] = cur.get("score_date", "")
            result["score_evaluation"] = cur.get("title", "")
            result["evaluations"] = cur.get("evaluations", [])
            result["notes"] = cur.get("notes", [])

        if result["score"] is None:
            search = 0
            last_score = None
            while True:
                p = raw_bytes.find(b"Puan :", search)
                if p < 0:
                    p = raw_bytes.find(b"Puan:", search)
                if p < 0:
                    break
                tail = raw_bytes[p:p + 600].decode("utf-8", "ignore")
                tok = _extract_numeric_token(tail)
                if tok:
                    last_score = tok
                search = p + 5
            result["score"] = last_score
        del raw_bytes
    except Exception as exc:
        log("Detay HTML parse hatası: {}".format(exc))

    return result


def load_competition_details():
    data = load_json(COMPETITION_DETAILS_FILE, {})
    return data if isinstance(data, dict) else {}


def save_competition_details(data):
    save_json(COMPETITION_DETAILS_FILE, data)


def fetch_competition_detail(record_id, fallback_program=""):
    record_id = str(record_id or "").strip()
    if not record_id:
        raise RuntimeError("Detay için başvuru ID bulunamadı.")
    if http_session is None or not http_session.logged_in:
        raise RuntimeError("Detay için aktif HTTP oturumu gerekli.")
    if urequests is None:
        raise RuntimeError("urequests modülü mevcut değil.")

    url = BASE_URL + "/tr/mainpage/applications/evaluations/{}/".format(record_id)
    response = None
    try:
        response = urequests.get(
            url,
            headers=http_session.headers({
                "Referer": T3_URL,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }),
            timeout=HTTP_TIMEOUT,
        )
        if waf_detected(response):
            raise RuntimeError("Değerlendirme detayında WAF challenge.")
        if response.status_code in (401, 403):
            raise PermissionError("Detay oturumu reddetti: HTTP {}".format(response.status_code))
        if response.status_code != 200:
            raise RuntimeError("Detay HTTP {}".format(response.status_code))
        html = response.text
        detail = parse_competition_detail_html(html, fallback_program)
        del html
        detail["schema_version"] = DETAIL_SCHEMA_VERSION
        detail["record_id"] = record_id
        detail["source_url"] = url
        detail["fetched_at"] = unix_now()
        return detail
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
        gc.collect()


def _find_cached_detail(details, record_id, program=""):
    rid = str(record_id or "").strip()
    if rid and isinstance(details.get(rid), dict):
        return details[rid]
    # Eski program-anahtarlı önbellekten geriye dönük uyumluluk
    if program and isinstance(details.get(program), dict):
        cached = details[program]
        if not rid or str(cached.get("record_id", "")) == rid:
            return cached
    return None


def sync_competition_details(applications, affected_ids=None, force_all=False):
    details = load_competition_details()
    affected = set(str(x) for x in (affected_ids or []))
    changed = False

    for app in applications:
        poll_web_server()
        feed_watchdog()
        rid = str(app.get("id", "")).strip()
        program = clean_html(app.get("program"))
        if not rid:
            continue
        cached = _find_cached_detail(details, rid, program)
        must_fetch = (
            force_all
            or not isinstance(cached, dict)
            or int(cached.get("schema_version", 0) or 0) < DETAIL_SCHEMA_VERSION
            or str(cached.get("record_id", "")) != rid
            or not isinstance(cached.get("stages"), list)
            or rid in affected
        )
        if not must_fetch:
            continue
        try:
            details[rid] = fetch_competition_detail(rid, program)
            # Eski program anahtarlı kopya varsa temizle
            if program in details and program != rid:
                if str(details[program].get("record_id", "")) == rid:
                    del details[program]
            changed = True
            log("Yarışma detayı yenilendi: {} ({})".format(program, rid))
        except Exception as exc:
            log("Yarışma detayı alınamadı: {} ({}) / {}".format(program, rid, exc))

    if changed:
        save_competition_details(details)
    del details
    gc.collect()


def _lookup_program_for_record(record_id):
    rid = str(record_id or "").strip()
    apps = load_json(APPLICATIONS_FILE, [])
    if isinstance(apps, list):
        for app in apps:
            if isinstance(app, dict) and str(app.get("id", "")).strip() == rid:
                return clean_html(app.get("program"))
    return ""


def get_or_fetch_competition_detail(record_id, force_refresh=False):
    rid = str(record_id or "").strip()
    if not rid:
        return None
    program = _lookup_program_for_record(rid)
    details = load_competition_details()
    try:
        if not force_refresh:
            cached = _find_cached_detail(details, rid, program)
            if cached is not None:
                return cached
        if not program and force_refresh:
            raise RuntimeError("Yarışma bulunamadı: {}".format(rid))
        try:
            if http_session is None or not http_session.logged_in:
                t3_login()
            detail = fetch_competition_detail(rid, program)
        except PermissionError:
            t3_login()
            detail = fetch_competition_detail(rid, program)
        details[rid] = detail
        save_competition_details(details)
        return detail
    finally:
        del details
        gc.collect()


# ============================================================
# ANA KONTROL AKIŞI (PERFORM_CHECK)
# ============================================================

def perform_check():
    global _unread_changes

    led_set_error(False)
    led_set_check(True)

    records_count = 0
    current = {}
    applications = []
    previous = None
    new_changes = []
    change_log = []
    changed_ids = set()

    try:
        previous = load_json(STATE_FILE, {})
        if not isinstance(previous, dict):
            previous = {}
        first_scan = not bool(previous)

        seq = 0
        for record in iter_application_rows():
            record_id = str(record.get("id", "")).strip()
            if not record_id:
                continue

            records_count += 1
            state = make_state(record)
            current[record_id] = state
            applications.append(make_application_view_from_state(state, record))

            old = previous.get(record_id)
            if old is None:
                changed_ids.add(record_id)
                continue

            field_changes = compare_states(old, state)
            if field_changes:
                changed_ids.add(record_id)
                seq += 1
                ch = add_change(state, field_changes, seq=seq)
                new_changes.append(ch)
                change_log.append((ch["program"], ch["record_id"]))

        # API geçici olarak 0 kayıt döndürdüyse mevcut önbelleği silme.
        if records_count == 0 and len(previous) > 0:
            raise RuntimeError("Başvuru API'si boş liste döndürdü; mevcut önbellek korundu.")

        has_data_changed = (
            first_scan
            or len(new_changes) > 0
            or len(changed_ids) > 0
            or records_count != len(previous)
        )

        previous = None
        gc.collect()

        if has_data_changed:
            save_json(STATE_FILE, current)
        current = None
        gc.collect()

        applications.sort(
            key=lambda r: parse_record_timestamp(r.get("created_at")),
            reverse=True,
        )
        if has_data_changed:
            save_json(APPLICATIONS_FILE, applications)

        competitions = build_competitions(applications)
        total_programs = len(competitions)
        monitor_state["stats"] = build_statistics(competitions)
        if has_data_changed:
            save_json(COMPETITIONS_FILE, competitions)
        del competitions
        gc.collect()

        # İlk açılışta dashboard'u geciktirmemek için yalnızca değişen kayıtların detayını
        # arka planda yenile; diğer detaylar "Detay" tıklandığında anında çekilip önbelleğe alınır.
        if not first_scan and changed_ids:
            sync_competition_details(
                applications,
                affected_ids=changed_ids,
                force_all=False,
            )
        applications = None
        gc.collect()

        changes_count = len(new_changes)
        if new_changes:
            history = load_changes()
            history.extend(new_changes)
            save_changes(history)
            del history
            gc.collect()
            _unread_changes += changes_count

        if new_changes and not first_scan:
            log("ALARM: {} yeni okunmamış değişiklik; LED alarmı aktif.".format(changes_count))
            for program, rid in change_log:
                log("DEĞİŞİKLİK: {} / ID={}".format(program, rid))
            led_sync(force=True)

        new_changes = None
        change_log = None
        gc.collect()

        monitor_state["last_check"] = unix_now()
        monitor_state["total_applications"] = records_count
        monitor_state["total_programs"] = total_programs
        monitor_state["first_scan_completed"] = True
        monitor_state["last_error"] = None
        monitor_state["running"] = True
        monitor_state["waiting_login"] = False
        save_monitor_state()

        return {
            "records": records_count,
            "programs": total_programs,
            "changes": changes_count,
        }
    finally:
        led_set_check(False)
        previous = None
        current = None
        applications = None
        new_changes = None
        change_log = None
        changed_ids = None
        gc.collect()


# ============================================================
# SERTİFİKALAR
# ============================================================

def load_hidden_certificates():
    data = load_json(CERTIFICATES_FILE, {})
    if isinstance(data, dict):
        ids = data.get("hidden_ids", [])
    elif isinstance(data, list):
        ids = data
    else:
        ids = []
    if not isinstance(ids, list):
        return []
    return [str(x) for x in ids if str(x)]


def save_hidden_certificates(hidden_ids):
    clean = []
    seen = set()
    for value in (hidden_ids if isinstance(hidden_ids, list) else []):
        key = str(value)
        if key and key not in seen:
            seen.add(key)
            clean.append(key)
    save_json(CERTIFICATES_FILE, {"hidden_ids": clean})


def certificate_identity(item):
    if not isinstance(item, dict):
        return ""
    value = item.get("id")
    if value is not None and str(value):
        return str(value)
    return "{}|{}".format(item.get("program", ""), item.get("created_at", ""))


def is_certificate_record(item):
    return isinstance(item, dict) and bool(extract_url(item.get("certificate_url")))


def certificate_records():
    applications = load_json(APPLICATIONS_FILE, [])
    if not isinstance(applications, list):
        applications = []

    hidden = set(load_hidden_certificates())
    visible_rows = []
    hidden_rows = []

    for item in applications:
        if not is_certificate_record(item):
            continue
        cert_id = str(item.get("id", "")).strip()
        row = {
            "id": cert_id,
            "program": clean_html(item.get("program")),
            "status": clean_html(item.get("status")),
            "status_key": str(item.get("status_key", "evaluation")),
            "status_label": clean_html(item.get("status_label") or item.get("status")),
            "status_icon": clean_html(item.get("status_icon") or "📜"),
            "competition_year": item.get("competition_year"),
            "created_at": clean_html(item.get("created_at")),
            "applicant_or_team": clean_html(item.get("applicant_or_team")),
            "certificate_id": cert_id,
        }
        key = certificate_identity(row)
        row["hidden_id"] = key
        if key in hidden:
            hidden_rows.append(row)
        else:
            visible_rows.append(row)

    visible_rows.sort(key=lambda x: parse_record_timestamp(x.get("created_at")), reverse=True)
    hidden_rows.sort(key=lambda x: parse_record_timestamp(x.get("created_at")), reverse=True)

    return {
        "visible": visible_rows,
        "hidden": hidden_rows,
        "total": len(visible_rows) + len(hidden_rows),
        "hidden_total": len(hidden_rows),
    }


def hide_certificate(certificate_id):
    key = str(certificate_id or "").strip()
    if not key:
        return {"ok": False, "error": "Sertifika kimliği boş."}
    hidden = load_hidden_certificates()
    if key not in hidden:
        hidden.append(key)
        save_hidden_certificates(hidden)
    gc.collect()
    return {"ok": True, "hidden_id": key}


def restore_certificate(certificate_id):
    key = str(certificate_id or "").strip()
    if not key:
        return {"ok": False, "error": "Sertifika kimliği boş."}
    hidden = [item for item in load_hidden_certificates() if str(item) != key]
    save_hidden_certificates(hidden)
    gc.collect()
    return {"ok": True, "hidden_id": key}


def _safe_certificate_filename(record, ext=".pdf"):
    if not isinstance(record, dict):
        return "T3_KYS_Sertifika" + ext

    parts = []
    for val in (
        clean_html(record.get("applicant_or_team", "")),
        clean_html(record.get("program", "")),
        str(record.get("competition_year") or ""),
        str(record.get("id") or ""),
        clean_html(record.get("status_label") or record.get("status", "")),
    ):
        if val and val != "None":
            parts.append(val)

    raw_name = "_".join(parts) if parts else "T3_KYS_Sertifika"
    for old_char, new_char in (
        ("İ", "I"), ("ı", "i"), ("Ş", "S"), ("ş", "s"),
        ("Ç", "C"), ("ç", "c"), ("Ö", "O"), ("ö", "o"),
        ("Ü", "U"), ("ü", "u"), ("Ğ", "G"), ("ğ", "g"),
        (" ", "_"), ("/", "_"), ("\\", "_"),
    ):
        raw_name = raw_name.replace(old_char, new_char)

    out = []
    for ch in raw_name:
        if ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9") or ch in "-_.":
            out.append(ch)
    name = "".join(out)
    while "__" in name:
        name = name.replace("__", "_")
    name = name.strip("_.") or "T3_KYS_Sertifika"
    return name[:120] + ext


def _certificate_by_id(certificate_id):
    wanted = str(certificate_id or "").strip()
    if not wanted:
        return None
    applications = load_json(APPLICATIONS_FILE, [])
    if not isinstance(applications, list):
        return None
    for item in applications:
        if not isinstance(item, dict):
            continue
        if str(item.get("id", "")).strip() != wanted:
            continue
        if not extract_url(item.get("certificate_url")):
            return None
        return item
    return None


def _certificate_request(url):
    if urequests is None:
        raise RuntimeError("urequests modülü mevcut değil.")
    if http_session is None or not http_session.logged_in:
        t3_login()

    current_url = str(url or "").strip()
    for attempt in range(2):
        response = None
        try:
            response = urequests.get(
                current_url,
                headers=http_session.headers({
                    "Referer": T3_URL,
                    "Accept": "application/pdf,application/octet-stream,text/html;q=0.9,*/*;q=0.8",
                }),
                timeout=HTTP_TIMEOUT,
            )
            status = getattr(response, "status_code", 0)
            if status in (401, 403):
                response.close()
                response = None
                if attempt == 0:
                    log("Sertifika oturumu reddedildi; T3 oturumu yenileniyor...")
                    t3_login()
                    continue
                raise PermissionError("Sertifika oturumu reddedildi: HTTP {}".format(status))

            if status < 200 or status >= 300:
                raise RuntimeError("Sertifika HTTP {}".format(status))

            content_type = "application/octet-stream"
            try:
                ct = response.headers.get("Content-Type", content_type)
                content_type = ct.split(";", 1)[0].strip().lower()
            except Exception:
                pass

            if content_type.startswith("text/html"):
                html = response.text
                next_url = extract_url(html)
                response.close()
                response = None
                if next_url and next_url != current_url and next_url.startswith(("http://", "https://")):
                    current_url = next_url
                    continue
                if attempt == 0:
                    log("Sertifika URL'si giriş sayfası döndürdü; T3 oturumu yenileniyor...")
                    t3_login()
                    continue
                raise PermissionError("Sertifika dosyası yerine giriş sayfası döndü.")

            return response, content_type, current_url
        except Exception:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            raise

    raise RuntimeError("Sertifika alınamadı.")


# ============================================================
# DASHBOARD API İŞLEMLERİ
# ============================================================

def api_state():
    return {
        "version": APP_VERSION,
        "running": monitor_state.get("running", False),
        "waiting_login": monitor_state.get("waiting_login", False),
        "last_check": monitor_state.get("last_check"),
        "next_check": monitor_state.get("next_check"),
        "last_error": monitor_state.get("last_error"),
        "total_applications": monitor_state.get("total_applications", 0),
        "total_programs": monitor_state.get("total_programs", 0),
        "started_at": monitor_state.get("started_at"),
        "check_interval": CHECK_INTERVAL,
        "min_check_interval": MIN_CHECK_INTERVAL,
        "max_check_interval": MAX_CHECK_INTERVAL,
        "unread_changes": _unread_changes,
        "stats": monitor_state.get("stats") or _empty_stats(),
        "free_ram": free_ram(),
        "next_check_delay": monitor_state.get("next_check_delay", CHECK_INTERVAL),
        "current_year": current_year(),
    }


def api_settings():
    profiles = []
    for item in settings.get("wifi_profiles", []):
        if isinstance(item, dict):
            profiles.append({
                "ssid": str(item.get("ssid", "")),
                "password_configured": bool(item.get("password", "")),
            })
    return {
        "wifi_profiles": profiles,
        "t3_email": settings.get("t3_email", ""),
        "t3_password_configured": bool(settings.get("t3_password", "")),
        "check_interval": CHECK_INTERVAL,
        "min_check_interval": MIN_CHECK_INTERVAL,
        "max_check_interval": MAX_CHECK_INTERVAL,
    }


def mark_one_read(change_id):
    global _unread_changes

    changes = load_changes()
    changed = False
    unread = 0
    target = str(change_id)

    for item in changes:
        if not isinstance(item, dict):
            continue
        if str(item.get("id")) == target and not item.get("read", False):
            item["read"] = True
            changed = True
        if not item.get("read", False):
            unread += 1

    if changed:
        save_changes(changes)

    _unread_changes = unread
    del changes
    gc.collect()
    led_sync()
    return {"ok": True, "unread_changes": _unread_changes}


def mark_all_read():
    global _unread_changes

    changes = load_changes()
    changed = False
    for item in changes:
        if isinstance(item, dict) and not item.get("read", False):
            item["read"] = True
            changed = True

    if changed:
        save_changes(changes)

    _unread_changes = 0
    del changes
    gc.collect()
    led_sync()
    return {"ok": True, "unread_changes": 0}


def clear_changes():
    global _unread_changes
    try:
        os.remove(CHANGES_FILE)
    except OSError:
        pass
    _unread_changes = 0
    gc.collect()
    led_sync()
    return {"ok": True, "unread_changes": 0}


def initialize_unread_count():
    global _unread_changes
    changes = load_changes()
    _unread_changes = sum(
        1 for item in changes
        if isinstance(item, dict) and not item.get("read", False)
    )
    del changes
    gc.collect()
    led_sync(force=True)


# ============================================================
# MİNİ HTTP SERVER
# ============================================================

def _send_bytes(client, data):
    if hasattr(client, "sendall"):
        client.sendall(data)
    else:
        view = memoryview(data)
        total = 0
        n = len(data)
        while total < n:
            sent = client.send(view[total:])
            if not sent:
                break
            total += sent


def _send_status(client, status, body=b"", content_type="text/plain; charset=utf-8"):
    header = (
        "HTTP/1.1 {}\r\n"
        "Content-Type: {}\r\n"
        "Content-Length: {}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).format(status, content_type, len(body))
    _send_bytes(client, header.encode("utf-8"))
    if body:
        _send_bytes(client, body)


def json_response(client, status, data):
    body_bytes = ujson.dumps(data).encode("utf-8")
    _send_status(client, status, body_bytes, "application/json; charset=utf-8")
    del body_bytes
    gc.collect()


def file_json_response(client, status, filename, fallback=b"[]"):
    size = _file_size(filename)
    if size is None or size == 0:
        _send_status(client, status, fallback, "application/json; charset=utf-8")
        return

    header = (
        "HTTP/1.1 {}\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        "Content-Length: {}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).format(status, size)
    try:
        with open(filename, "rb") as f:
            _send_bytes(client, header.encode("utf-8"))
            while True:
                chunk = f.read(1024)
                if not chunk:
                    break
                _send_bytes(client, chunk)
                del chunk
    except OSError as exc:
        log("JSON akış hatası ({}): {}".format(filename, exc))
    finally:
        gc.collect()


def html_response(client, status):
    size = _file_size(HTML_FILE)
    if size is None:
        _send_status(client, "500 Internal Server Error", b"index.html bulunamadi")
        return

    header = (
        "HTTP/1.1 {}\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "Content-Length: {}\r\n"
        "Cache-Control: no-store, no-cache, must-revalidate, max-age=0\r\n"
        "Pragma: no-cache\r\n"
        "X-T3-Dashboard-Version: {}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).format(status, size, APP_VERSION)

    try:
        with open(HTML_FILE, "rb") as f:
            _send_bytes(client, header.encode("utf-8"))
            while True:
                chunk = f.read(1024)
                if not chunk:
                    break
                _send_bytes(client, chunk)
                del chunk
    except OSError as exc:
        log("HTML dosyası okunamadı: {}".format(exc))
    finally:
        gc.collect()


def certificate_download_response(client, certificate_id):
    try:
        client.settimeout(max(60, HTTP_TIMEOUT + 30))
    except Exception:
        pass

    record = _certificate_by_id(certificate_id)
    if record is None:
        json_response(client, "404 Not Found", {"ok": False, "error": "Sertifika bulunamadı."})
        return

    url = extract_url(record.get("certificate_url"))
    if not url:
        json_response(client, "404 Not Found", {"ok": False, "error": "Sertifika bağlantısı bulunamadı."})
        return

    response = None
    headers_sent = False
    try:
        gc.collect()
        response, content_type, final_url = _certificate_request(url)

        content_length = None
        try:
            raw_len = response.headers.get("Content-Length")
            if raw_len is not None:
                content_length = int(raw_len)
        except Exception:
            content_length = None

        ctype = str(content_type).lower()
        if "jpeg" in ctype or "jpg" in ctype:
            ext, out_ctype = ".jpg", "image/jpeg"
        elif "png" in ctype:
            ext, out_ctype = ".png", "image/png"
        else:
            ext, out_ctype = ".pdf", "application/pdf"

        filename = _safe_certificate_filename(record, ext)
        header = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: {}\r\n"
            "Content-Disposition: attachment; filename=\"{}\"\r\n"
            "Cache-Control: no-store, no-cache, must-revalidate, max-age=0\r\n"
            "Pragma: no-cache\r\n"
            "X-Content-Type-Options: nosniff\r\n"
        ).format(out_ctype, filename)
        if content_length is not None and content_length >= 0:
            header += "Content-Length: {}\r\n".format(content_length)
        header += "Connection: close\r\n\r\n"

        _send_bytes(client, header.encode("utf-8"))
        headers_sent = True
        del header

        raw_stream = getattr(response, "raw", None)
        if raw_stream is not None and hasattr(raw_stream, "read"):
            while True:
                chunk = raw_stream.read(2048)
                if not chunk:
                    break
                _send_bytes(client, chunk)
                del chunk
        else:
            data = response.content
            try:
                _send_bytes(client, data)
            finally:
                del data

        log("Sertifika gönderildi: {}".format(final_url))
    except PermissionError as exc:
        log("Sertifika yetki hatası: {}".format(exc))
        if not headers_sent:
            try:
                json_response(client, "401 Unauthorized", {"ok": False, "error": str(exc)})
            except Exception:
                pass
    except Exception as exc:
        log("Sertifika indirme hatası: {}".format(exc))
        if not headers_sent:
            try:
                json_response(client, "502 Bad Gateway", {"ok": False, "error": "Sertifika indirilemedi: {}".format(exc)})
            except Exception:
                pass
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
        gc.collect()


def read_http_request(client):
    buf = b""
    header_end = -1
    while header_end < 0 and len(buf) < MAX_HTTP_HEADER_BYTES:
        try:
            chunk = client.recv(1024)
        except OSError:
            if not buf:
                return None, None, b""
            break
        if not chunk:
            break
        buf += chunk
        header_end = buf.find(b"\r\n\r\n")

    if not buf:
        return None, None, b""

    if header_end < 0:
        header_bytes = buf
        body = b""
    else:
        header_bytes = buf[:header_end]
        body = buf[header_end + 4:]

    header_text = header_bytes.decode("utf-8", "ignore")
    lines = header_text.split("\r\n")
    req_parts = lines[0].split(" ") if lines else []
    method = req_parts[0].upper() if len(req_parts) >= 1 else "GET"
    raw_path = req_parts[1] if len(req_parts) >= 2 else "/"
    path = raw_path.split("?", 1)[0]

    content_length = 0
    for line in lines[1:]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        if name.strip().lower() == "content-length":
            try:
                content_length = max(0, int(value.strip()))
            except Exception:
                content_length = 0
            break

    if content_length > MAX_HTTP_BODY_BYTES:
        raise ValueError("İstek gövdesi çok büyük.")

    if content_length > 0:
        chunks = [body]
        have = len(body)
        while have < content_length:
            chunk = client.recv(min(1024, content_length - have))
            if not chunk:
                break
            chunks.append(chunk)
            have += len(chunk)
        body = b"".join(chunks)[:content_length]
    else:
        body = b""

    return method, path, body


def parse_json_body(body):
    if not body:
        return {}
    data = ujson.loads(body.decode("utf-8"))
    return data if isinstance(data, dict) else {}


def start_web_server():
    server = socket.socket()
    try:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except Exception:
        pass
    server.bind(("0.0.0.0", WEB_PORT))
    server.listen(4)
    try:
        server.setblocking(False)
    except Exception:
        pass
    log("Dashboard portu: {}".format(WEB_PORT))
    return server


def handle_client(client):
    try:
        client.settimeout(3)
        try:
            method, path, body = read_http_request(client)
        except ValueError as exc:
            json_response(client, "413 Payload Too Large", {"ok": False, "error": str(exc)})
            return

        if not method:
            return

        if method == "GET" and path == "/":
            html_response(client, "200 OK")
            return

        if method == "GET" and path == "/favicon.ico":
            _send_status(client, "204 No Content", b"")
            return

        if method == "GET" and path == "/api/state":
            json_response(client, "200 OK", api_state())
            return

        if method == "GET" and path == "/api/changes":
            file_json_response(client, "200 OK", CHANGES_FILE)
            return

        if method == "GET" and path == "/api/competitions":
            file_json_response(client, "200 OK", COMPETITIONS_FILE)
            return

        if method == "GET" and path == "/api/applications":
            file_json_response(client, "200 OK", APPLICATIONS_FILE)
            return

        if method == "GET" and path == "/api/certificates":
            result = certificate_records()
            json_response(client, "200 OK", result)
            return

        if method == "GET" and path.startswith("/api/certificates/download/"):
            cert_id = url_decode(path.rsplit("/", 1)[-1]).strip()
            log("Sertifika indirme isteği: {}".format(cert_id))
            certificate_download_response(client, cert_id)
            return

        if method == "POST" and path == "/api/certificates/hide":
            payload = parse_json_body(body)
            result = hide_certificate(payload.get("id", ""))
            json_response(client, "200 OK" if result.get("ok") else "400 Bad Request", result)
            return

        if method == "POST" and path == "/api/certificates/restore":
            payload = parse_json_body(body)
            result = restore_certificate(payload.get("id", ""))
            json_response(client, "200 OK" if result.get("ok") else "400 Bad Request", result)
            return

        if method == "GET" and path.startswith("/api/competition-detail/"):
            record_id = url_decode(path.rsplit("/", 1)[-1]).strip()
            try:
                result = get_or_fetch_competition_detail(record_id, force_refresh=False)
            except Exception as exc:
                json_response(client, "500 Internal Server Error", {"ok": False, "error": str(exc)})
                return
            if result is None:
                json_response(client, "404 Not Found", {"ok": False, "error": "Yarışma detayı bulunamadı."})
            else:
                json_response(client, "200 OK", result)
            return

        if method == "POST" and path.startswith("/api/competition-detail/") and path.endswith("/refresh"):
            record_id = url_decode(path[len("/api/competition-detail/"):-len("/refresh")].strip("/"))
            try:
                result = get_or_fetch_competition_detail(record_id, force_refresh=True)
                json_response(client, "200 OK", {"ok": True, "detail": result})
            except Exception as exc:
                json_response(client, "500 Internal Server Error", {"ok": False, "error": str(exc)})
            return

        if method == "GET" and path == "/api/settings":
            json_response(client, "200 OK", api_settings())
            return

        if method == "POST" and path == "/api/settings":
            payload = parse_json_body(body)
            safe_payload = sanitize_web_settings(payload)
            del payload
            result = apply_settings(safe_payload, immediate=True)
            del safe_payload
            json_response(client, "200 OK", result)
            return

        if method == "POST" and path == "/api/update-now":
            runtime_flags["force_check"] = True
            monitor_state["next_check"] = unix_now()
            monitor_state["next_check_delay"] = 0
            json_response(client, "200 OK", {"ok": True, "message": "Güncelleme sıraya alındı."})
            return

        if method == "POST" and path == "/api/changes/read-all":
            json_response(client, "200 OK", mark_all_read())
            return

        if method == "POST" and path == "/api/changes/clear":
            json_response(client, "200 OK", clear_changes())
            return

        prefix = "/api/changes/"
        suffix = "/read"
        if method == "POST" and path.startswith(prefix) and path.endswith(suffix):
            change_id = url_decode(path[len(prefix):-len(suffix)])
            json_response(client, "200 OK", mark_one_read(change_id))
            return

        if path.startswith("/api/"):
            json_response(client, "404 Not Found", {"ok": False, "error": "Bilinmeyen API yolu."})
        else:
            _send_status(client, "404 Not Found", b"Not Found")

    except Exception as exc:
        log("Dashboard istemci hatası: {}".format(exc))
        try:
            json_response(client, "500 Internal Server Error", {"ok": False, "error": str(exc)})
        except Exception:
            pass
    finally:
        try:
            client.close()
        except Exception:
            pass
        gc.collect()


def poll_web_server(max_clients=4):
    if web_server is None:
        return
    for _ in range(max_clients):
        try:
            client, _ = web_server.accept()
        except Exception:
            break
        handle_client(client)


def feed_watchdog():
    if wdt is not None:
        try:
            wdt.feed()
        except Exception:
            pass


def sleep_with_web(seconds, interrupt_on_flags=True):
    # Bekleme süresince web sunucusunu canlı tut ve watchdog'u besle.
    deadline = _ticks_add(_ticks_ms(), int(max(0, seconds) * 1000))
    while _ticks_diff(deadline, _ticks_ms()) > 0:
        poll_web_server()
        feed_watchdog()
        if interrupt_on_flags and (
            runtime_flags["force_check"]
            or runtime_flags["force_reconnect"]
            or runtime_flags["force_relogin"]
        ):
            return
        _sleep_ms(100)


# ============================================================
# WI-FI VE NTP
# ============================================================

def wifi_connect():
    if network is None:
        raise RuntimeError("network modülü mevcut değil.")
    if not WIFI_PROFILES:
        raise RuntimeError("WIFI_PROFILES listesi boş.")

    gc.collect()
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    try:
        wlan.config(reconnects=5)
    except Exception:
        pass

    try:
        if wlan.isconnected():
            log("Wi-Fi zaten bağlı (IP: {})".format(wlan.ifconfig()[0]))
            return wlan
    except Exception:
        pass

    last_error = None
    for index, profile in enumerate(WIFI_PROFILES):
        ssid = str(profile.get("ssid", "")).strip()
        password = str(profile.get("password", ""))
        if not ssid:
            continue

        try:
            try:
                wlan.disconnect()
            except Exception:
                pass
            gc.collect()
            log("Wi-Fi bağlanıyor: {} ({}/{})".format(ssid, index + 1, len(WIFI_PROFILES)))
            wlan.connect(ssid, password)

            deadline = _ticks_add(_ticks_ms(), 20000)
            while not wlan.isconnected():
                poll_web_server()
                feed_watchdog()
                if _ticks_diff(deadline, _ticks_ms()) <= 0:
                    raise RuntimeError("Wi-Fi bağlantı timeout: {}".format(ssid))
                _sleep_ms(250)

            log("Wi-Fi bağlandı (SSID: {} / IP: {})".format(ssid, wlan.ifconfig()[0]))
            gc.collect()
            return wlan
        except Exception as exc:
            last_error = exc
            log("Wi-Fi {} başarısız: {}".format(ssid, exc))
            try:
                wlan.disconnect()
            except Exception:
                pass
            gc.collect()
            _sleep_ms(300)

    raise RuntimeError("Hiçbir Wi-Fi ağına bağlanılamadı. Son hata: {}".format(last_error))


def sync_time():
    try:
        import ntptime
        ntptime.settime()
        log("NTP senkronizasyonu başarılı.")
    except Exception as exc:
        log("NTP uyarısı: {}".format(exc))


# ============================================================
# ANA DÖNGÜ
# ============================================================

def do_login_and_check():
    monitor_state["waiting_login"] = True
    monitor_state["running"] = False

    t3_login()

    monitor_state["waiting_login"] = False
    monitor_state["running"] = True
    return perform_check()


def main():
    global web_server, http_session, wdt

    load_all_state()

    if not WIFI_PROFILES:
        raise RuntimeError(
            "Wi-Fi profili tanımlanmamış. main.py içindeki WIFI_PROFILES listesini doldurun."
        )

    log("KYS Monitor / ESP32-S3 v{} başlıyor.".format(APP_VERSION))
    log("RAM: {} bytes".format(free_ram()))

    if ENABLE_WATCHDOG and machine is not None:
        try:
            wdt = machine.WDT(timeout=WATCHDOG_TIMEOUT_MS)
            log("Watchdog aktif ({} ms).".format(WATCHDOG_TIMEOUT_MS))
        except Exception as exc:
            log("Watchdog kullanılamıyor: {}".format(exc))

    led_init()
    initialize_unread_count()

    monitor_state["started_at"] = None
    monitor_state["running"] = False
    monitor_state["waiting_login"] = True

    wlan = wifi_connect()
    sync_time()
    rebuild_cached_classification()

    monitor_state["started_at"] = unix_now()
    web_server = start_web_server()

    # İlk login + ilk tarama
    backoff = 5
    while True:
        poll_web_server()
        feed_watchdog()

        if not _credentials_configured():
            monitor_state["running"] = False
            monitor_state["waiting_login"] = True
            monitor_state["last_error"] = "T3 KYS kullanıcı adı ve parola ayarlanmamış. Ayarlar sekmesinden girin."
            led_set_error(True)
            sleep_with_web(2, interrupt_on_flags=True)
            if runtime_flags["force_relogin"]:
                runtime_flags["force_relogin"] = False
            continue

        try:
            if not wlan.isconnected():
                wlan = wifi_connect()
                sync_time()

            result = do_login_and_check()
            log("İlk kontrol: {} kayıt / {} program".format(
                result["records"], result["programs"]
            ))
            backoff = 5
            break
        except Exception as exc:
            monitor_state["running"] = False
            monitor_state["last_error"] = str(exc)
            led_set_error(True)
            save_monitor_state()
            log("Başlangıç hatası [{}]: {}".format(type(exc).__name__, exc))
            sleep_with_web(backoff, interrupt_on_flags=True)
            backoff = min(backoff * 2, 900)

    # Sürekli izleme döngüsü
    delay = schedule_next_check()
    next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))
    backoff = 5

    while True:
        poll_web_server()
        feed_watchdog()

        # Dashboard'dan Wi-Fi profilleri güncellendiyse yeniden bağlan.
        if runtime_flags["force_reconnect"]:
            runtime_flags["force_reconnect"] = False
            try:
                try:
                    wlan.disconnect()
                except Exception:
                    pass
                wlan = wifi_connect()
                sync_time()
                http_session = None
                runtime_flags["force_relogin"] = True
                monitor_state["last_error"] = None
            except Exception as exc:
                monitor_state["last_error"] = str(exc)
                monitor_state["running"] = False
                led_set_error(True)
                save_monitor_state()

        # Wi-Fi koptuysa yeniden bağlan.
        if not wlan.isconnected():
            log("Wi-Fi koptu.")
            monitor_state["running"] = False
            monitor_state["last_error"] = "Wi-Fi bağlantısı koptu."
            led_set_error(True)
            save_monitor_state()
            try:
                wlan = wifi_connect()
                sync_time()
                http_session = None
                result = do_login_and_check()
                log("Bağlantı sonrası kontrol: {} kayıt".format(result["records"]))
                backoff = 5
                delay = schedule_next_check()
                next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))
            except Exception as exc:
                log("Wi-Fi yeniden bağlanma hatası: {}".format(exc))
                monitor_state["last_error"] = str(exc)
                save_monitor_state()
                sleep_with_web(backoff, interrupt_on_flags=True)
                backoff = min(backoff * 2, 900)
            continue

        if runtime_flags["force_relogin"]:
            runtime_flags["force_relogin"] = False
            http_session = None

        force_now = runtime_flags["force_check"]
        if force_now or _ticks_diff(_ticks_ms(), next_check_ms) >= 0:
            runtime_flags["force_check"] = False
            try:
                if http_session is None or not http_session.logged_in:
                    t3_login()
                result = perform_check()
                log("Kontrol: {} kayıt / {} program / {} değişiklik".format(
                    result["records"], result["programs"], result["changes"]
                ))
                backoff = 5
                delay = schedule_next_check()
                next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))

            except PermissionError as exc:
                log("Oturum reddedildi: {}".format(exc))
                try:
                    t3_login()
                    result = perform_check()
                    backoff = 5
                    delay = schedule_next_check()
                    next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))
                except Exception as relogin_err:
                    monitor_state["running"] = False
                    monitor_state["last_error"] = str(relogin_err)
                    led_set_error(True)
                    save_monitor_state()
                    log("Yeniden login başarısız: {}".format(relogin_err))
                    delay = max(10, min(900, backoff))
                    backoff = min(backoff * 2, 900)
                    monitor_state["next_check"] = unix_now() + delay
                    monitor_state["next_check_delay"] = delay
                    next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))

            except Exception as exc:
                monitor_state["last_error"] = str(exc)
                monitor_state["running"] = False
                led_set_error(True)
                save_monitor_state()
                log("Kontrol hatası [{}]: {}".format(type(exc).__name__, exc))
                delay = max(10, min(900, backoff))
                backoff = min(backoff * 2, 900)
                monitor_state["next_check"] = unix_now() + delay
                monitor_state["next_check_delay"] = delay
                next_check_ms = _ticks_add(_ticks_ms(), int(delay * 1000))
        else:
            _sleep_ms(100)

        gc.collect()


if __name__ == "__main__":
    main()
