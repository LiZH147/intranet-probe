"""Feishu custom-bot notification tests: signature, payload, queue and HTTP delivery."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from probe_app.notify import FeishuNotifier, build_card, build_sign, post_webhook


class _FakeFeishuHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            payload = None
        self.server.received.append({"payload": payload, "path": self.path,
                                     "content_type": self.headers.get("Content-Type")})
        body = json.dumps({"code": 0, "msg": "success", "data": {}}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FeishuNotifyTest(unittest.TestCase):
    def start_fake_feishu(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeFeishuHandler)
        server.received = []
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_signature_matches_official_algorithm(self):
        # Independently verified vector for timestamp=1599360473 and secret="demo".
        self.assertEqual(build_sign("demo", 1599360473), "l1N0gAcBjdwBvGm1xMjOF0XSyaLRpR7tuO5dHfhAYc8=")
        changed = build_sign("demo", 1599360474)
        self.assertNotEqual(changed, build_sign("demo", 1599360473))
        self.assertNotEqual(build_sign("other-secret", 1599360473), build_sign("demo", 1599360473))

    def test_card_payload_for_fired_and_resolved_alerts(self):
        fired = {"node_id": "dcn7", "rule": "cpu", "rule_label": "CPU", "severity": "critical",
                 "message": "CPU 使用率过高", "value": 97.7, "threshold": 95.0, "unit": "%",
                 "started_at": 1797942702}
        payload = build_card(fired, node_name="dcn7")
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertEqual(payload["card"]["header"]["template"], "red")
        self.assertIn("dcn7", payload["card"]["header"]["title"]["content"])
        self.assertIn("CPU 使用率过高", payload["card"]["header"]["title"]["content"])
        body = json.dumps(payload, ensure_ascii=False)
        self.assertIn("97.7%", body)
        self.assertIn("阈值 95%", body)
        resolved = dict(fired, resolved_at=1797942800)
        card = build_card(resolved, node_name="dcn7")
        self.assertEqual(card["card"]["header"]["template"], "green")
        self.assertIn("已恢复", card["card"]["header"]["title"]["content"])
        self.assertNotIn("timestamp", payload)

    def test_http_delivery_with_signature_and_queue(self):
        server = self.start_fake_feishu()
        url = "http://127.0.0.1:%d/open-apis/bot/v2/hook/test" % server.server_address[1]
        logs = []
        notifier = FeishuNotifier(url, secret="demo-secret", clock=lambda: 1599360473,
                                  retries=0, retry_delay=0, log=logs.append)
        notifier.start()
        self.addCleanup(notifier.stop)
        submitted = notifier.submit({"node_id": "dcn7", "rule": "cpu", "rule_label": "CPU",
                                     "severity": "critical", "message": "CPU 使用率过高",
                                     "value": 97.7, "threshold": 95.0, "unit": "%", "started_at": 100})
        self.assertTrue(submitted)
        # Duplicate transitions are dropped (same node/rule/started_at).
        self.assertFalse(notifier.submit({"node_id": "dcn7", "rule": "cpu", "rule_label": "CPU",
                                          "severity": "critical", "message": "CPU 使用率过高",
                                          "value": 97.7, "threshold": 95.0, "unit": "%", "started_at": 100}))
        self.assertTrue(notifier.flush(3))
        for _ in range(30):
            if server.received:
                break
            import time
            time.sleep(0.05)
        self.assertEqual(len(server.received), 1)
        request = server.received[0]
        self.assertEqual(request["content_type"], "application/json")
        payload = request["payload"]
        self.assertEqual(payload["timestamp"], "1599360473")
        self.assertEqual(payload["sign"], build_sign("demo-secret", 1599360473))
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertTrue(any("已推送" in line for line in logs))
        self.assertEqual(notifier.stats["sent"], 1)
        self.assertEqual(notifier.stats["skipped"], 1)

    def test_app_bot_delivery_uses_tenant_token_and_open_ids(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                self.server.requests.append((self.path, body, dict(self.headers)))
                if self.path == "/open-apis/auth/v3/tenant_access_token/internal":
                    payload = {"code": 0, "msg": "ok", "tenant_access_token": "t-unit-token", "expire": 7200}
                elif self.path.startswith("/open-apis/im/v1/messages"):
                    payload = {"code": 0, "msg": "success", "data": {"message_id": "om_unit"}}
                else:
                    payload = {"code": 404, "msg": "not found"}
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = "http://127.0.0.1:%d" % server.server_address[1]
        logs = []
        notifier = FeishuNotifier(app_id="cli_unit", app_secret="secret_unit", open_ids="ou_aaa, ou_bbb",
                                  api_base=base, retries=0, retry_delay=0, log=logs.append)
        self.assertEqual(notifier.provider, "app")
        event = {"node_id": "dcn7", "rule": "cpu", "rule_label": "CPU", "severity": "critical",
                 "message": "CPU 使用率过高", "value": 97.7, "threshold": 95.0, "unit": "%", "started_at": 100}
        ok, message = notifier.send_now(event, "dcn7")
        self.assertTrue(ok, message)
        ok2, _ = notifier.send_now(dict(event, started_at=101, severity="warning"), "dcn7")
        self.assertTrue(ok2)
        token_requests = [r for r in server.requests if r[0] == "/open-apis/auth/v3/tenant_access_token/internal"]
        self.assertEqual(len(token_requests), 1)
        self.assertEqual(token_requests[0][1], {"app_id": "cli_unit", "app_secret": "secret_unit"})
        messages = [r for r in server.requests if r[0].startswith("/open-apis/im/v1/messages")]
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[0][0], "/open-apis/im/v1/messages?receive_id_type=open_id")
        self.assertEqual(messages[0][2].get("Authorization"), "Bearer t-unit-token")
        self.assertEqual(sorted(m[1]["receive_id"] for m in messages[:2]), ["ou_aaa", "ou_bbb"])
        self.assertEqual(messages[0][1]["msg_type"], "interactive")
        card = json.loads(messages[0][1]["content"])
        self.assertEqual(card["header"]["template"], "red")
        self.assertIn("CPU 使用率过高", card["header"]["title"]["content"])
        from probe_app.notify import parse_open_ids
        self.assertEqual(parse_open_ids("ou_aaa, ou_bbb;ou_aaa"), ["ou_aaa", "ou_bbb"])
        with self.assertRaises(ValueError):
            parse_open_ids("not-an-open-id")
        # Background worker must also start in app mode (regression: start() previously required webhook).
        notifier.start()
        self.assertTrue(notifier._thread is not None and notifier._thread.is_alive())
        self.assertTrue(notifier.submit({"node_id": "dcn7", "rule": "cpu", "rule_label": "CPU",
                                        "severity": "critical", "message": "队列发送测试", "value": 96.0,
                                        "threshold": 95.0, "unit": "%", "started_at": 102}))
        self.assertTrue(notifier.flush(3))
        for _ in range(40):
            messages_now = [r for r in server.requests if r[0].startswith("/open-apis/im/v1/messages")]
            if len(messages_now) >= 6:
                break
            import time
            time.sleep(0.05)
        messages = [r for r in server.requests if r[0].startswith("/open-apis/im/v1/messages")]
        self.assertEqual(len(messages), 6)
        self.assertTrue(any("队列发送测试" in json.loads(m[1]["content"])["header"]["title"]["content"] for m in messages))
        notifier.stop()

    def test_https_opener_lock_is_reentrant(self):
        # Regression guard: _open_url holds the opener lock while _https_ssl_context() may
        # acquire it again on first use. A plain Lock deadlocks the Feishu worker forever.
        from probe_app import notify as notify_module
        lock = notify_module._HTTPS_OPENER_LOCK
        self.assertTrue(lock.acquire())
        try:
            second = lock.acquire(timeout=0.2)
            if second:
                lock.release()
            self.assertTrue(second, "HTTPS opener lock must be reentrant")
        finally:
            lock.release()

    def test_severity_filter_resolved_switch_and_dry_post(self):
        warning = {"node_id": "dcn2", "rule": "memory", "severity": "warning", "message": "内存使用率偏高",
                   "started_at": 100}
        critical = {"node_id": "dcn7", "rule": "cpu", "severity": "critical", "message": "CPU 使用率过高",
                    "started_at": 100}
        resolved = dict(critical, resolved_at=200)
        sent = lambda url, payload, timeout: (True, "success")
        notifier = FeishuNotifier("https://open.feishu.cn/open-apis/bot/v2/hook/x",
                                  min_severity="critical", notify_resolved=False, sender=sent)
        self.assertFalse(notifier.should_send(warning))
        self.assertTrue(notifier.should_send(critical))
        self.assertFalse(notifier.should_send(resolved))
        ok, message = post_webhook("http://127.0.0.1:1/hook", {"msg_type": "text"}, timeout=1,
                                   opener=lambda request, timeout=0: _FakeResponse(b"{\"code\": 9499, \"msg\": \"Bad Request\"}"))
        self.assertFalse(ok)
        self.assertIn("9499", message)


class _FakeResponse(object):
    def __init__(self, body):
        self.body = body
    def read(self):
        return self.body
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
