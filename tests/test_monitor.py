import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

import main


class FakeSocket:
    """In-memory socket for testing HTTP request/response handling."""

    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.sent = bytearray()
        self.closed = False
        self.timeout = None

    def settimeout(self, t):
        self.timeout = t

    def recv(self, n):
        if not self._chunks:
            return b""
        head = self._chunks.pop(0)
        if len(head) <= n:
            return head
        self._chunks.insert(0, head[n:])
        return head[:n]

    def sendall(self, data):
        self.sent.extend(data)

    def send(self, data):
        self.sent.extend(data)
        return len(data)

    def close(self):
        self.closed = True


class TestMonitorCore(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old_cwd = os.getcwd()
        os.chdir(self.tmpdir.name)
        # Copy index.html into temp dir for HTML endpoint tests
        src_html = os.path.join(self.old_cwd, "index.html")
        with open(src_html, "rb") as src, open("index.html", "wb") as dst:
            dst.write(src.read())

        main._unread_changes = 0
        main._last_saved_system_snapshot = None
        main._led_state.update({"error": False, "login": False, "check": False})
        main.runtime_flags.update({
            "force_check": False,
            "force_reconnect": False,
            "force_relogin": False,
        })
        main.settings.update({
            "wifi_profiles": [{"ssid": "HomeWiFi", "password": "secret"}],
            "t3_email": "user@example.com",
            "t3_password": "initial_password",
            "check_interval": 1200,
            "min_check_interval": 840,
            "max_check_interval": 3000,
        })
        main._sync_globals_from_settings()

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tmpdir.cleanup()

    # --------------------------------------------------------
    # 1. URL / HTML / CSRF / Cookie parsing
    # --------------------------------------------------------

    def test_url_encode_decode_roundtrip(self):
        sample = "T3 KYS / Başvuru #42 & 100% + test"
        encoded = main.url_encode(sample)
        self.assertEqual(main.url_decode(encoded), sample)

    def test_extract_csrf_both_attribute_orders(self):
        html1 = '<form><input type="hidden" name="csrfmiddlewaretoken" value="tok_abc123"></form>'
        html2 = "<form><input value='tok_xyz789' type='hidden' name='csrfmiddlewaretoken'></form>"
        self.assertEqual(main.extract_csrf(html1), "tok_abc123")
        self.assertEqual(main.extract_csrf(html2), "tok_xyz789")
        self.assertIsNone(main.extract_csrf("<html>no token</html>"))

    def test_cookie_parsing_ignores_attributes_and_expires_commas(self):
        s = main.T3Session()
        s.add_set_cookie_header(
            "csrftoken=abc123; Expires=Thu, 17-Dec-2026 12:00:00 GMT; Max-Age=31449600; Path=/; SameSite=Lax"
        )
        s.add_set_cookie_header(
            "sessionid=sess999; HttpOnly; Path=/; Secure"
        )
        self.assertEqual(s.cookies, {"csrftoken": "abc123", "sessionid": "sess999"})

        s2 = main.T3Session()
        s2.update_cookies_from_combined(
            "csrftoken=c1; Expires=Thu, 17-Dec-2026 12:00:00 GMT; Path=/, sessionid=s2; Path=/; HttpOnly"
        )
        self.assertEqual(s2.cookies.get("csrftoken"), "c1")
        self.assertEqual(s2.cookies.get("sessionid"), "s2")
        self.assertNotIn("Expires", s2.cookies)
        self.assertNotIn("Path", s2.cookies)

    def test_extract_url_prefers_pdf_certificate_over_login(self):
        html = (
            '<a href="/en/accounts/login/">Giriş</a>'
            '<a href="/media/certificates/team_42.pdf">Sertifika İndir</a>'
        )
        self.assertEqual(
            main.extract_url(html),
            "https://t3kys.com/media/certificates/team_42.pdf",
        )

    # --------------------------------------------------------
    # 2. Classification fixes (including Turkish false-positives)
    # --------------------------------------------------------

    def test_classify_inceleniyor_not_false_fail(self):
        with mock.patch.object(main, "current_year", return_value=2026):
            key, year, _, _ = main.classify_competition(
                "TEKNOFEST 2026 İHA Yarışması",
                "Başvurunuz İnceleniyor",
                "Belgelendirme süreci devam ediyor",
            )
            self.assertEqual(key, "evaluation")
            self.assertEqual(year, 2026)

            # Real T3 KYS "Elenenler" wording must classify as fail, while NBSP cleans cleanly
            k_elim, _, _, _ = main.classify_competition(
                "2026\xa0FPV Drone İzleme Yarışması",
                "2026 Proje Raporu Elenenler Durumu",
                "",
            )
            self.assertEqual(k_elim, "fail")
            self.assertEqual(main.clean_html("2026\xa0FPV\xa0Drone"), "2026 FPV Drone")

    def test_classify_status_fail_overrides_old_movement_success(self):
        with mock.patch.object(main, "current_year", return_value=2026):
            key, _, _, _ = main.classify_competition(
                "TEKNOFEST 2026 Roket Yarışması",
                "Elendi",
                "ÖDR Değerlendirme: Başarılı",
                is_eliminated=True,
            )
            self.assertEqual(key, "fail")

    def test_classify_is_eliminated_flag(self):
        with mock.patch.object(main, "current_year", return_value=2026):
            key, _, _, _ = main.classify_competition(
                "TEKNOFEST 2026 Savaşan İHA",
                "Değerlendirme Tamamlandı",
                "",
                is_eliminated=True,
            )
            self.assertEqual(key, "fail")

    def test_classify_past_vs_future_year(self):
        with mock.patch.object(main, "current_year", return_value=2026):
            # Past year without explicit outcome -> fail
            k_past, y_past, _, _ = main.classify_competition(
                "TEKNOFEST 2025 Sağlıkta Yapay Zeka",
                "Final Değerlendirme Durumu",
                "",
            )
            self.assertEqual(k_past, "fail")
            self.assertEqual(y_past, 2025)

            # Future year opened early -> evaluation (NOT fail!)
            k_future, y_future, _, _ = main.classify_competition(
                "TEKNOFEST 2027 Ulaşım Yarışması",
                "Değerlendirme Aşamasında",
                "",
            )
            self.assertEqual(k_future, "evaluation")
            self.assertEqual(y_future, 2027)

            # Explicit BAŞVURU ALINDI stays applied even for past year
            k_applied, _, _, _ = main.classify_competition(
                "TEKNOFEST 2025 Deneyap",
                "BAŞVURU ALINDI",
                "",
            )
            self.assertEqual(k_applied, "applied")

    def test_classify_appeal_and_winner_priority(self):
        with mock.patch.object(main, "current_year", return_value=2026):
            k1, _, _, _ = main.classify_competition("TEKNOFEST 2026", "İtiraz Değerlendirme", "Başarısız")
            k2, _, _, _ = main.classify_competition("TEKNOFEST 2026", "1. Derece Kazanan", "Finalist")
            self.assertEqual(k1, "appeal")
            self.assertEqual(k2, "winner")

    # --------------------------------------------------------
    # 3. Date parsing & sorting (ISO + Turkish DD.MM.YYYY)
    # --------------------------------------------------------

    def test_parse_record_timestamp_formats(self):
        t_iso = main.parse_record_timestamp("2026-05-10T14:30:00Z")
        t_tr_old = main.parse_record_timestamp("09.05.2026 18:00")
        t_tr_new = main.parse_record_timestamp("11.05.2026 09:15")
        self.assertGreater(t_iso, t_tr_old)
        self.assertGreater(t_tr_new, t_iso)

    # --------------------------------------------------------
    # 4. Competition detail HTML parsing (multi-stage + newline feedback)
    # --------------------------------------------------------

    def test_parse_competition_detail_multi_stage_and_feedback_newlines(self):
        sample_html = """
        <div class="timeline-item">
          <div class="text-dark-75 fw-bold">DTR Hakem Değerlendirme Durumu</div>
          <span style="color:#9d9999">15.06.2026 10:00</span>
          <div>Puan : 84.5</div>
          <button data-bs-target="#kt_tab_pane_3_101">Hakem Formu</button>
        </div>
        <div class="timeline-item">
          <div class="text-dark-75 fw-bold">ÖDR Hakem Değerlendirme Durumu</div>
          <span style="color:#9d9999">01.04.2026 12:00</span>
          <div>Puan: 91</div>
          <button data-bs-target="#kt_tab_pane_3_100">Hakem Formu</button>
        </div>
        <div id="kt_tab_pane_3_101">
          <h5 class="modal-title">DTR Hakem Değerlendirme Durumu</h5>
          <div>Hakem Puanı: 84.5</div>
          <div class="card">
            <span class="card-label">Mekanik Tasarım</span>
            <div class="card-body">42.5</div>
          </div>
          <div class="card border-top-0">
            <span class="card-label">Hakem Geri Bildirimi</span>
            <div class="card-body">Satır 1: Çok iyi.<br/>Satır 2: Test verisi ekleyin.</div>
          </div>
        </div>
        <div id="kt_tab_pane_3_100">
          <h5 class="modal-title">ÖDR Hakem Değerlendirme Durumu</h5>
          <div>Hakem Puanı: 91</div>
          <div class="card">
            <span class="card-label">Özgünlük</span>
            <div class="card-body">91</div>
          </div>
        </div>
        """
        detail = main.parse_competition_detail_html(sample_html, "TEKNOFEST 2026 Roket")
        self.assertEqual(detail["title"], "TEKNOFEST 2026 Roket")
        self.assertEqual(len(detail["events"]), 2)
        self.assertEqual(len(detail["stages"]), 2)
        self.assertEqual(detail["stages"][0]["key"], "DTR")
        self.assertEqual(detail["stages"][0]["score"], "84.5")
        self.assertEqual(detail["stages"][0]["evaluations"][0]["name"], "Mekanik Tasarım")
        self.assertEqual(detail["stages"][0]["evaluations"][0]["score"], "42.5")
        # Feedback newlines preserved!
        self.assertIn("\n", detail["stages"][0]["notes"][0])
        self.assertEqual(detail["stages"][1]["key"], "ÖDR")
        self.assertEqual(detail["stages"][1]["score"], "91")

    # --------------------------------------------------------
    # 5. Settings, HTTP server, split TCP packets, no double-del crash
    # --------------------------------------------------------

    def test_http_post_settings_split_packets_and_password_update(self):
        payload = json.dumps({
            "t3_email": "new@example.com",
            "t3_password": "new_secret_password",
            "check_interval": 900,
            "min_check_interval": 600,
            "max_check_interval": 1800,
            "wifi_profiles": [
                {"ssid": "HomeWiFi"},
                {"ssid": "OfficeWiFi", "password": "office_pw"},
            ],
        }).encode("utf-8")
        headers = (
            "POST /api/settings?v=1 HTTP/1.1\r\n"
            "Host: 192.168.1.50\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: {}\r\n"
            "\r\n"
        ).format(len(payload)).encode("utf-8")

        # Split headers and body across multiple TCP recv() chunks
        sock = FakeSocket([headers[:40], headers[40:], payload[:20], payload[20:]])
        main.handle_client(sock)

        raw_resp = bytes(sock.sent).decode("utf-8")
        self.assertTrue(raw_resp.startswith("HTTP/1.1 200 OK\r\n"))
        # Must NOT have a second 500 response appended (was caused by double `del payload`)
        self.assertEqual(raw_resp.count("HTTP/1.1 "), 1)

        body = json.loads(raw_resp.split("\r\n\r\n", 1)[1])
        self.assertTrue(body["ok"])
        self.assertTrue(body["credentials_changed"])
        self.assertTrue(body["wifi_changed"])
        self.assertEqual(main.T3_EMAIL, "new@example.com")
        self.assertEqual(main.T3_PASSWORD, "new_secret_password")
        # HomeWiFi omitted password -> preserved old password!
        self.assertEqual(main.WIFI_PROFILES[0], {"ssid": "HomeWiFi", "password": "secret"})
        self.assertEqual(main.WIFI_PROFILES[1], {"ssid": "OfficeWiFi", "password": "office_pw"})

        # GET /api/settings must NEVER leak passwords
        sock2 = FakeSocket([b"GET /api/settings HTTP/1.1\r\nHost: x\r\n\r\n"])
        main.handle_client(sock2)
        resp2 = json.loads(bytes(sock2.sent).decode("utf-8").split("\r\n\r\n", 1)[1])
        self.assertNotIn("t3_password", resp2)
        self.assertTrue(resp2["t3_password_configured"])
        for p in resp2["wifi_profiles"]:
            self.assertNotIn("password", p)
            self.assertTrue(p["password_configured"])

    def test_http_query_string_favicon_and_404(self):
        sock_root = FakeSocket([b"GET /?t=123 HTTP/1.1\r\nHost: x\r\n\r\n"])
        main.handle_client(sock_root)
        self.assertTrue(bytes(sock_root.sent).startswith(b"HTTP/1.1 200 OK\r\n"))

        sock_fav = FakeSocket([b"GET /favicon.ico HTTP/1.1\r\nHost: x\r\n\r\n"])
        main.handle_client(sock_fav)
        self.assertTrue(bytes(sock_fav.sent).startswith(b"HTTP/1.1 204 No Content\r\n"))

        sock_404 = FakeSocket([b"GET /api/unknown HTTP/1.1\r\nHost: x\r\n\r\n"])
        main.handle_client(sock_404)
        self.assertTrue(bytes(sock_404.sent).startswith(b"HTTP/1.1 404 Not Found\r\n"))

    # --------------------------------------------------------
    # 6. Changes persistence preserves histogram + mark read/clear
    # --------------------------------------------------------

    def test_changes_preserve_history_for_histogram_and_clear(self):
        now = main.unix_now()
        main.save_changes([
            {"id": "1_100_1", "timestamp": now, "read": False, "record_id": "1", "program": "P1", "changes": []},
            {"id": "2_200_1", "timestamp": now, "read": False, "record_id": "2", "program": "P2", "changes": []},
        ])
        main.initialize_unread_count()
        self.assertEqual(main._unread_changes, 2)

        main.mark_one_read("1_100_1")
        self.assertEqual(main._unread_changes, 1)
        # History still has 2 entries -> histogram keeps learning!
        self.assertEqual(len(main.load_changes()), 2)
        self.assertEqual(sum(main.announcement_hour_histogram()), 2)

        main.mark_all_read()
        self.assertEqual(main._unread_changes, 0)
        self.assertEqual(len(main.load_changes()), 2)
        self.assertEqual(sum(main.announcement_hour_histogram()), 2)

        # Explicit clear removes history
        main.clear_changes()
        self.assertEqual(main.load_changes(), [])
        self.assertEqual(main._unread_changes, 0)

    # --------------------------------------------------------
    # 7. Certificate filename safety & hide/restore
    # --------------------------------------------------------

    def test_safe_certificate_filename(self):
        fn = main._safe_certificate_filename({
            "applicant_or_team": "Şahin Takımı",
            "program": "İnsansız Hava Aracı / 2026",
            "competition_year": 2026,
            "id": "555",
            "status_label": "Başarılı",
        })
        self.assertEqual(fn, "Sahin_Takimi_Insansiz_Hava_Araci_2026_2026_555_Basarili.pdf")
        self.assertEqual(main._safe_certificate_filename({"program": "!!!"}), "T3_KYS_Sertifika.pdf")

    def test_end_to_end_check_and_api_endpoints(self):
        rows_first = [
            {
                "id": "101",
                "program": "TEKNOFEST 2026 İHA Yarışması",
                "status": "Başvurunuz İnceleniyor",
                "is_eliminated": False,
                "certificate_url": "",
                "form_link": "",
                "movements": "",
                "created_at": "10.03.2026 12:00",
                "applicant_or_team": "Kartal Takımı",
            },
            {
                "id": "102",
                "program": "TEKNOFEST 2025 Roket Yarışması",
                "status": "Finalist",
                "is_eliminated": False,
                "certificate_url": '<a href="/media/cert_102.pdf">İndir</a>',
                "form_link": "",
                "movements": "ÖDR Başarılı",
                "created_at": "01.02.2025 09:30",
                "applicant_or_team": "Yıldız Takımı",
            },
        ]
        with mock.patch.object(main, "iter_application_rows", return_value=iter(rows_first)), \
             mock.patch.object(main, "sync_competition_details"):
            res1 = main.perform_check()
        self.assertEqual(res1["records"], 2)
        self.assertEqual(res1["programs"], 2)
        self.assertEqual(res1["changes"], 0)

        # Second check: status of 101 changes -> generates unread change!
        rows_second = [dict(rows_first[0], status="Başarılı"), rows_first[1]]
        with mock.patch.object(main, "iter_application_rows", return_value=iter(rows_second)), \
             mock.patch.object(main, "sync_competition_details"):
            res2 = main.perform_check()
        self.assertEqual(res2["changes"], 1)
        self.assertEqual(main._unread_changes, 1)

        # Check certificates API + hide/restore
        certs = main.certificate_records()
        self.assertEqual(len(certs["visible"]), 1)
        self.assertEqual(certs["visible"][0]["id"], "102")
        main.hide_certificate("102")
        certs2 = main.certificate_records()
        self.assertEqual(len(certs2["visible"]), 0)
        self.assertEqual(len(certs2["hidden"]), 1)
        main.restore_certificate("102")
        self.assertEqual(len(main.certificate_records()["visible"]), 1)

    # --------------------------------------------------------
    # 8. perform_check protects cache from empty API glitch
    # --------------------------------------------------------

    def test_perform_check_empty_api_does_not_wipe_cache(self):
        main.save_json(main.STATE_FILE, {"1": {"id": "1", "program": "Test 2026", "status": "Başarılı"}})
        with mock.patch.object(main, "iter_application_rows", return_value=iter([])):
            with self.assertRaises(RuntimeError):
                main.perform_check()
        # State file must remain intact
        self.assertIn("1", main.load_json(main.STATE_FILE, {}))

    # --------------------------------------------------------
    # 9. LED priority state machine
    # --------------------------------------------------------

    def test_led_priority_order(self):
        sent_colors = []
        with mock.patch.object(main, "_led_send_spi", side_effect=lambda r, g, b, force=False: sent_colors.append((r, g, b))):
            main.led_set_check(True)
            self.assertEqual(sent_colors[-1], (0, 0, 255))
            main.led_set_login(True)
            self.assertEqual(sent_colors[-1], (255, 255, 0))
            main.led_set_error(True)
            self.assertEqual(sent_colors[-1], (255, 0, 0))
            main._unread_changes = 1
            main.led_sync()
            self.assertEqual(sent_colors[-1], (0, 255, 0))
            main._unread_changes = 0
            main.led_set_error(False)
            main.led_set_login(False)
            main.led_set_check(False)
            self.assertEqual(sent_colors[-1], (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
