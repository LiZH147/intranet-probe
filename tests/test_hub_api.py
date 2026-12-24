"""End-to-end HTTP tests for ingestion, auth, JSON API and static delivery."""

import base64
import http.client
import json
import threading
import time
import unittest
import urllib.error
import urllib.request

from probe_app.agent import build_payload, post_sample
from probe_app.alerts import merge_thresholds
from probe_app.fleet import default_fleet
from probe_app.hub import HubApp, MaintenanceThread, ProbeHandler, create_server
from probe_app.storage import Store
from probe_app.util import compact_json, derive_agent_token, now_ts
from tests.helpers import make_meta, make_sample


class Response(object):
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self.body = body

    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.body.decode("utf-8"))


class HttpClient(object):
    def __init__(self, port):
        self.base = "http://127.0.0.1:%d" % port

    def request(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        data = None
        if body is not None:
            if isinstance(body, bytes):
                data = body
            elif isinstance(body, str):
                data = body.encode("utf-8")
            else:
                data = compact_json(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=6) as response:
                return Response(response.status, response.headers, response.read())
        except urllib.error.HTTPError as exc:
            return Response(exc.code, exc.headers, exc.read())


class HubApiTest(unittest.TestCase):
    def setUp(self):
        self.app, self.server, self.thread, self.store = self.make_server()
        self.client = HttpClient(self.server.server_address[1])
        self.secret = "unit-secret"

    def make_server(self, admin_password="", secret="unit-secret", fleet=None, allow_anonymous=False, notifier=None):
        store = Store(":memory:")
        app = HubApp(store, secret=secret, thresholds=merge_thresholds(), admin_password=admin_password,
                     fleet=fleet if fleet is not None else default_fleet(), mode="push", allow_anonymous=allow_anonymous,
                     log=lambda message: None, notifier=notifier)
        server = create_server(app, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        return app, server, thread, store

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.store.close()

    def signed_ingest(self, node_id="node-1", sample=None, meta=None, token=None):
        headers = {}
        if token is not False:
            headers["X-Probe-Token"] = token or derive_agent_token(self.secret, node_id)
        body = {"node": meta if meta is not None else make_meta(node_id),
                "sample": sample if sample is not None else make_sample()}
        return self.client.request("POST", "/api/ingest", body, headers)

    def test_health_static_assets_headers_and_traversal(self):
        health = self.client.request("GET", "/api/health")
        self.assertEqual(health.status, 200)
        payload = health.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["service"], "qingxun-probe")
        self.assertEqual(payload["mode"], "push")
        self.assertIn("Content-Security-Policy", health.headers)
        self.assertEqual(health.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(health.headers.get("X-Frame-Options"), "DENY")
        index = self.client.request("GET", "/")
        self.assertEqual(index.status, 200)
        self.assertIn("text/html", index.headers.get("Content-Type"))
        self.assertIn("轻巡", index.text())
        self.assertIn("script-src 'self'", index.headers.get("Content-Security-Policy"))
        script = self.client.request("GET", "/app.js")
        self.assertEqual(script.status, 200)
        self.assertIn("javascript", script.headers.get("Content-Type"))
        styles = self.client.request("GET", "/styles.css")
        self.assertEqual(styles.status, 200)
        self.assertIn("text/css", styles.headers.get("Content-Type"))
        favicon = self.client.request("GET", "/favicon.svg")
        self.assertEqual(favicon.status, 200)
        self.assertIn("image/svg", favicon.headers.get("Content-Type"))
        for path in ("/missing.js", "/api/unknown", "/api/nodes/missing", "/..%2f..%2fprobe.py", "/%2e%2e/app.py"):
            response = self.client.request("GET", path)
            self.assertEqual(response.status, 404, path)
            self.assertTrue(response.json().get("error"), path)
        self.assertEqual(self.client.request("GET", "/api/overview").status, 200)

    def test_ingest_authentication_validation_and_fleet_enrichment(self):
        sample = make_sample(cpu=26.0)
        self.assertEqual(self.signed_ingest(token=False, sample=sample).status, 401)
        self.assertEqual(self.signed_ingest(token="wrong", sample=sample).status, 401)
        self.assertEqual(self.signed_ingest(node_id="bad id", sample=sample, token="x").status, 400)
        response = self.signed_ingest(node_id="dcn5", sample=sample,
                                      meta={"id": "dcn5", "name": "不应覆盖清单", "campus_host": "203.0.113.9",
                                            "campus_port": 2222, "intranet_ip": "192.0.2.8/24"})
        self.assertEqual(response.status, 202)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["node_id"], "dcn5")
        overview = self.client.request("GET", "/api/overview?range=1h").json()
        self.assertEqual(overview["summary"]["total"], 1)
        node = overview["nodes"][0]
        self.assertEqual(node["campus_endpoint"], "192.0.2.20:10105")
        self.assertEqual(node["campus_port"], 10105)
        self.assertEqual(node["intranet_ip"], "198.51.100.21/24")
        self.assertEqual(node["name"], "dcn5")
        self.assertEqual(node["group"], "端口映射")
        self.assertEqual(node["source"], "push")
        self.assertEqual(node["status"], "online")
        self.assertEqual(node["latest"]["cpu_pct"], 26.0)
        # The real agent payload builder + HTTP client should work against the hub.
        config = {"id": "dcn5", "name": "机房节点 .21", "group": "端口映射",
                  "campus_host": "192.0.2.20", "campus_port": 10105, "intranet_ip": "198.51.100.21/24"}
        second_sample = make_sample(cpu=34.0, counters={"net_rx_bytes": 1200, "net_tx_bytes": 2500,
                                                       "disk_read_bytes": 3400, "disk_write_bytes": 4700})
        payload = build_payload(config, second_sample)
        token = derive_agent_token(self.secret, "dcn5")
        time.sleep(1.05)
        status, result = post_sample(self.client.base, token, payload)
        self.assertEqual(status, 202)
        self.assertTrue(result["ok"])
        detail = self.client.request("GET", "/api/nodes/dcn5?range=1h").json()
        self.assertEqual(detail["node"]["latest"]["cpu_pct"], 34.0)
        self.assertGreater(detail["node"]["latest"]["net_rx_bps"], 0)
        self.assertEqual(detail["node"]["latest"]["detail"]["cpu"]["cores"], 4)
        self.assertEqual(detail["node"]["os"], "Ubuntu 20.04.6 LTS")
        self.assertGreaterEqual(len(detail["series"]["points"]), 1)
        self.assertLessEqual(len(detail["series"]["points"]), 2)

    def test_anonymous_mode_is_explicit(self):
        app, server, thread, store = self.make_server(secret="", allow_anonymous=True)
        try:
            client = HttpClient(server.server_address[1])
            response = client.request("POST", "/api/ingest", {"node": make_meta("anon-1"), "sample": make_sample()})
            self.assertEqual(response.status, 202)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)
            store.close()
        app2, server2, thread2, store2 = self.make_server(secret="", allow_anonymous=False)
        try:
            client2 = HttpClient(server2.server_address[1])
            response = client2.request("POST", "/api/ingest", {"node": make_meta("anon-2"), "sample": make_sample()})
            self.assertEqual(response.status, 503)
        finally:
            server2.shutdown()
            server2.server_close()
            thread2.join(2)
            store2.close()

    def test_basic_auth_protects_dashboard_and_read_api_not_ingest(self):
        app, server, thread, store = self.make_server(admin_password="s3cret-pass")
        try:
            client = HttpClient(server.server_address[1])
            self.assertEqual(client.request("GET", "/api/health").status, 200)
            denied = client.request("GET", "/api/overview")
            self.assertEqual(denied.status, 401)
            self.assertIn("Basic", denied.headers.get("WWW-Authenticate", ""))
            self.assertEqual(client.request("GET", "/").status, 401)
            wrong = "Basic " + base64.b64encode(b"admin:wrong").decode("ascii")
            wrong_user = "Basic " + base64.b64encode(b"root:s3cret-pass").decode("ascii")
            good = "Basic " + base64.b64encode(b"admin:s3cret-pass").decode("ascii")
            self.assertEqual(client.request("GET", "/api/overview", headers={"Authorization": wrong}).status, 401)
            self.assertEqual(client.request("GET", "/api/overview", headers={"Authorization": wrong_user}).status, 401)
            self.assertEqual(client.request("GET", "/api/overview", headers={"Authorization": good}).status, 200)
            self.assertEqual(client.request("GET", "/", headers={"Authorization": good}).status, 200)
            token = derive_agent_token("unit-secret", "auth-node")
            ingest = client.request("POST", "/api/ingest", {"node": make_meta("auth-node"), "sample": make_sample()},
                                    {"X-Probe-Token": token})
            self.assertEqual(ingest.status, 202)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)
            store.close()

    def test_overview_detail_and_alert_endpoints(self):
        self.assertEqual(self.signed_ingest("hot-1", make_sample(cpu=97.0, mem=50.0)).status, 202)
        time.sleep(0.02)
        self.assertEqual(self.signed_ingest("cool-2", make_sample(cpu=22.0, mem=40.0)).status, 202)
        overview_response = self.client.request("GET", "/api/overview?range=6h")
        self.assertEqual(overview_response.status, 200)
        overview = overview_response.json()
        self.assertEqual(overview["range"], "6h")
        self.assertEqual(overview["mode"], "push")
        self.assertIn("version", overview)
        self.assertEqual(overview["summary"]["total"], 2)
        self.assertEqual(overview["summary"]["online"], 2)
        self.assertEqual(overview["summary"]["critical"], 1)
        self.assertEqual(overview["summary"]["healthy"], 1)
        self.assertEqual(overview["summary"]["active_alerts"], 1)
        self.assertEqual(overview["summary"]["metric_critical"], 1)
        self.assertEqual(overview["nav"], {"total": 2, "active_alerts": 1})
        self.assertEqual(overview["alerts"][0]["node_name"], "测试节点 hot-1")
        self.assertEqual(overview["alerts"][0]["rule"], "cpu")
        self.assertEqual(overview["series"]["range_sec"], 21600)
        self.assertGreaterEqual(len(overview["series"]["points"]), 1)
        self.assertLessEqual(len(overview["series"]["points"]), 2)
        self.assertEqual(overview["thresholds"]["cpu_crit"], 95.0)
        detail = self.client.request("GET", "/api/nodes/hot-1?range=7d").json()
        self.assertEqual(detail["range"], "7d")
        self.assertEqual(detail["node"]["name"], "测试节点 hot-1")
        self.assertEqual(detail["node"]["status"], "critical")
        self.assertEqual(detail["nav"], {"total": 2, "active_alerts": 1})
        self.assertEqual(detail["node"]["latest"]["detail"]["memory"]["pct"], 50.0)
        self.assertEqual(len(detail["node"]["alerts"]), 1)
        self.assertEqual(detail["node"]["resolved_alerts"], [])
        cool = self.client.request("GET", "/api/nodes/cool-2?range=1h").json()
        self.assertEqual(cool["node"]["status"], "online")
        self.assertEqual(cool["node"]["alerts"], [])
        active = self.client.request("GET", "/api/alerts?status=active").json()
        self.assertEqual(active["counts"]["active"], 1)
        self.assertEqual(active["nav"], {"total": 2, "active_alerts": 1})
        self.assertEqual(active["counts"]["resolved"], 0)
        self.assertEqual(len(active["alerts"]), 1)
        resolved = self.client.request("GET", "/api/alerts?status=resolved").json()
        self.assertEqual(resolved["alerts"], [])
        everything = self.client.request("GET", "/api/alerts?status=weird").json()
        self.assertEqual(everything["status"], "all")
        self.assertEqual(len(everything["alerts"]), 1)
        fallback = self.client.request("GET", "/api/overview?range=nonsense").json()
        self.assertEqual(fallback["range"], "1h")

    def test_alert_transitions_are_forwarded_to_notifier(self):
        captured = []

        class CaptureNotifier(object):
            def submit_many(self, events, names=None):
                names = names or {}
                for event in events or []:
                    captured.append((dict(event), names.get(event.get("node_id"))))
                return len(events or [])

        app, server, thread, store = self.make_server(notifier=CaptureNotifier())
        try:
            client = HttpClient(server.server_address[1])
            headers = {"X-Probe-Token": derive_agent_token(self.secret, "notify-node")}
            meta = make_meta("notify-node")
            hot = client.request("POST", "/api/ingest", {"node": meta, "sample": make_sample(cpu=97.0)}, headers)
            self.assertEqual(hot.status, 202)
            fired = [item for item, name in captured if item.get("rule") == "cpu" and not item.get("resolved_at")]
            self.assertEqual(len(fired), 1)
            self.assertEqual(fired[0]["node_id"], "notify-node")
            self.assertEqual(fired[0]["severity"], "critical")
            self.assertEqual(fired[0]["value"], 97.0)
            self.assertEqual(fired[0]["threshold"], 95.0)
            self.assertIn("started_at", fired[0])
            names_by_id = dict((item.get("node_id"), name) for item, name in captured)
            self.assertEqual(names_by_id["notify-node"], meta["name"])
            cool = client.request("POST", "/api/ingest", {"node": meta, "sample": make_sample(cpu=20.0)}, headers)
            self.assertEqual(cool.status, 202)
            resolved = [item for item, name in captured if item.get("rule") == "cpu" and item.get("resolved_at")]
            self.assertEqual(len(resolved), 1)
            self.assertIn("value", resolved[0])
            # Offline alerts are produced by the maintenance thread and must go through the same path.
            store.register_node(make_meta("ghost-node"), source="ssh")
            MaintenanceThread(app, interval=10).tick()
            offline = [item for item, name in captured if item.get("rule") == "offline" and item.get("node_id") == "ghost-node"]
            self.assertEqual(len(offline), 1)
            ghost_names = dict((item.get("node_id"), name) for item, name in captured)
            self.assertEqual(ghost_names["ghost-node"], "测试节点 ghost-node")
            self.assertIn("threshold", offline[0])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)
            store.close()

    def test_compression_etag_and_legacy_id_rejection(self):
        self.signed_ingest("node-1")
        import gzip as gzip_module
        request = urllib.request.Request(self.client.base + "/api/overview?range=1h",
                                         headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(request, timeout=6) as response:
            self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
            payload = json.loads(gzip_module.decompress(response.read()).decode("utf-8"))
        self.assertEqual(payload["summary"]["total"], 1)
        plain = self.client.request("GET", "/api/overview?range=1h")
        self.assertIsNone(plain.headers.get("Content-Encoding"))
        self.assertGreater(len(plain.body), 0)
        script = self.client.request("GET", "/app.js")
        self.assertEqual(script.status, 200)
        etag = script.headers.get("ETag")
        self.assertTrue(etag)
        cached = self.client.request("GET", "/app.js", headers={"If-None-Match": etag})
        self.assertEqual(cached.status, 304)
        self.assertEqual(cached.body, b"")
        legacy = self.client.request("POST", "/api/ingest",
                                    {"node": make_meta("rack-21"), "sample": make_sample()},
                                    {"X-Probe-Token": derive_agent_token(self.secret, "rack-21")})
        self.assertEqual(legacy.status, 400)
        self.assertIn("dcn5", legacy.json()["error"])

    def test_settings_api_masks_secrets_and_persists(self):
        headers = {"X-Requested-With": "qingxun-probe"}
        initial = self.client.request("GET", "/api/settings").json()
        self.assertEqual(initial["ssh_interval"], 60)
        self.assertEqual(initial["thresholds"]["offline_after"], 180)
        self.assertFalse(initial["feishu"]["webhook_set"])
        self.assertEqual(len(initial["nodes"]), 12)
        denied = self.client.request("PUT", "/api/settings", {"ssh_interval": 30})
        self.assertEqual(denied.status, 403)
        updated = self.client.request("PUT", "/api/settings", {
            "ssh_interval": 30,
            "thresholds": {"cpu_warn": 80, "offline_after": 120},
            "feishu": {"enabled": False, "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/unit-test",
                       "secret": "s3cret-value", "keyword": "轻巡", "min_severity": "critical",
                       "notify_resolved": False},
        }, headers)
        self.assertEqual(updated.status, 200, updated.text())
        payload = updated.json()
        self.assertEqual(payload["ssh_interval"], 30)
        self.assertEqual(payload["thresholds"]["cpu_warn"], 80)
        self.assertEqual(payload["thresholds"]["offline_after"], 120)
        self.assertEqual(payload["thresholds"]["load_warn"], 1.5)
        self.assertTrue(payload["feishu"]["webhook_set"])
        self.assertTrue(payload["feishu"]["secret_set"])
        self.assertEqual(payload["feishu"]["keyword"], "轻巡")
        self.assertIn("nit-test", payload["feishu"]["webhook_hint"])
        self.assertNotIn("s3cret-value", updated.text())
        saved = self.store.get_setting("hub_settings")
        self.assertEqual(saved["ssh_interval"], 30)
        self.assertEqual(saved["feishu"]["secret"], "s3cret-value")
        # Blank webhook/secret keeps the existing values; keyword can be changed.
        kept = self.client.request("PUT", "/api/settings", {"feishu": {"keyword": "", "webhook": "", "secret": ""}}, headers)
        self.assertEqual(kept.status, 200)
        self.assertTrue(kept.json()["feishu"]["webhook_set"])
        self.assertTrue(kept.json()["feishu"]["secret_set"])
        cleared = self.client.request("PUT", "/api/settings", {"feishu": {"clear": True}}, headers)
        self.assertEqual(cleared.status, 200)
        self.assertFalse(cleared.json()["feishu"]["webhook_set"])
        self.assertFalse(cleared.json()["feishu"]["secret_set"])
        app_saved = self.client.request("PUT", "/api/settings", {"feishu": {"enabled": False, "provider": "app",
            "app_id": "cli_unit", "app_secret": "app-secret-unit", "open_ids": "ou_aaa,ou_bbb",
            "min_severity": "warning"}}, headers)
        self.assertEqual(app_saved.status, 200, app_saved.text())
        app_payload = app_saved.json()
        self.assertEqual(app_payload["feishu"]["provider"], "app")
        self.assertEqual(app_payload["feishu"]["app_id"], "cli_unit")
        self.assertTrue(app_payload["feishu"]["app_secret_set"])
        self.assertEqual(app_payload["feishu"]["open_ids"], "ou_aaa, ou_bbb")
        self.assertNotIn("app-secret-unit", app_saved.text())
        bad_open_id = self.client.request("PUT", "/api/settings", {"feishu": {"open_ids": "not-an-openid"}}, headers)
        self.assertEqual(bad_open_id.status, 400)

        # Threshold validation rejects unknown keys.
        bad = self.client.request("PUT", "/api/settings", {"thresholds": {"not_a_rule": 1}}, headers)
        self.assertEqual(bad.status, 400)

    def test_node_management_api_persists_and_rejects_old_ids(self):
        headers = {"X-Requested-With": "qingxun-probe"}
        node = {"id": "serv01", "name": "serv01", "group": "外部服务器", "campus_host": "example.org",
                "campus_port": 2222, "intranet": "example.org", "ssh_user": "ops"}
        self.assertEqual(self.client.request("POST", "/api/nodes", node).status, 403)
        created = self.client.request("POST", "/api/nodes", node, headers)
        self.assertEqual(created.status, 201, created.text())
        self.assertEqual(created.json()["node"]["campus_endpoint"], "example.org:2222")
        self.assertIn("serv01", [item["id"] for item in self.app.fleet["nodes"]])
        self.assertIn("serv01", self.store.get_setting("fleet_nodes")[-1]["id"])
        listed = self.client.request("GET", "/api/settings").json()["nodes"]
        self.assertEqual(len(listed), 13)
        self.assertEqual(listed[-1]["ssh_user"], "ops")
        self.assertEqual(self.client.request("POST", "/api/nodes", node, headers).status, 409)
        legacy = dict(node, id="rack-21")
        self.assertEqual(self.client.request("POST", "/api/nodes", legacy, headers).status, 400)
        self.assertEqual(self.client.request("DELETE", "/api/nodes/serv01").status, 403)
        removed = self.client.request("DELETE", "/api/nodes/serv01", headers=headers)
        self.assertEqual(removed.status, 200, removed.text())
        self.assertEqual(len(self.client.request("GET", "/api/settings").json()["nodes"]), 12)
        self.assertEqual(self.client.request("GET", "/api/nodes/serv01").status, 404)

    def test_roles_and_admin_user_management(self):
        app, server, thread, store = self.make_server(admin_password="admin-pass-123")
        try:
            client = HttpClient(server.server_address[1])
            def basic(username, password):
                return "Basic " + base64.b64encode((username + ":" + password).encode("utf-8")).decode("ascii")
            admin = {"Authorization": basic("admin", "admin-pass-123")}
            write = {"Authorization": admin["Authorization"], "X-Requested-With": "qingxun-probe"}
            self.assertEqual(client.request("GET", "/api/overview").status, 401)
            self.assertEqual(client.request("GET", "/api/overview", headers=admin).status, 200)
            me = client.request("GET", "/api/me", headers=admin).json()
            self.assertEqual(me["user"]["role"], "admin")
            self.assertEqual(me["user"]["username"], "admin")
            self.assertNotIn("password", json.dumps(me).lower())
            users = client.request("GET", "/api/users", headers=admin).json()["users"]
            self.assertEqual(len(users), 1)
            created = client.request("POST", "/api/users", {"username": "viewer1", "password": "viewer-pass-1", "role": "viewer"}, write)
            self.assertEqual(created.status, 201, created.text())
            viewer_id = created.json()["user"]["id"]
            self.assertNotIn("password_hash", created.text())
            viewer = {"Authorization": basic("viewer1", "viewer-pass-1")}
            self.assertEqual(client.request("GET", "/api/overview", headers=viewer).status, 200)
            self.assertEqual(client.request("GET", "/api/settings", headers=viewer).status, 200)
            self.assertEqual(client.request("GET", "/api/users", headers=viewer).status, 403)
            self.assertEqual(client.request("GET", "/api/users", headers={"Authorization": basic("viewer1", "wrong")}).status, 401)
            viewer_write = {"Authorization": viewer["Authorization"], "X-Requested-With": "qingxun-probe"}
            self.assertEqual(client.request("PUT", "/api/settings", {"ssh_interval": 30}, viewer_write).status, 403)
            self.assertEqual(client.request("POST", "/api/nodes", {"id": "nope", "campus_host": "x"}, viewer_write).status, 403)
            # Self-protection and last-admin guard.
            self.assertEqual(client.request("PUT", "/api/users/1", {"role": "viewer"}, write).status, 400)
            self.assertEqual(client.request("DELETE", "/api/users/1", headers=write).status, 400)
            # Admin can change role and password of another user.
            changed = client.request("PUT", "/api/users/%d" % viewer_id, {"role": "admin", "password": "viewer-new-pass"}, write)
            self.assertEqual(changed.status, 200, changed.text())
            self.assertEqual(changed.json()["user"]["role"], "admin")
            new_login = {"Authorization": basic("viewer1", "viewer-new-pass")}
            self.assertEqual(client.request("GET", "/api/overview", headers=new_login).status, 200)
            self.assertEqual(client.request("GET", "/api/overview", headers=viewer).status, 401)
            # Disable and delete another admin while admin remains.
            disabled = client.request("PUT", "/api/users/%d" % viewer_id, {"enabled": False}, write)
            self.assertEqual(disabled.status, 200)
            self.assertEqual(client.request("GET", "/api/overview", headers=new_login).status, 401)
            deleted = client.request("DELETE", "/api/users/%d" % viewer_id, headers=write)
            self.assertEqual(deleted.status, 200)
            self.assertEqual(len(client.request("GET", "/api/users", headers=admin).json()["users"]), 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)
            store.close()

    def test_ingest_rejects_malformed_and_oversized_bodies(self):
        token = derive_agent_token(self.secret, "node-1")
        headers = {"X-Probe-Token": token, "Content-Type": "application/json"}
        bad_json = self.client.request("POST", "/api/ingest", b"{not json", headers)
        self.assertEqual(bad_json.status, 400)
        not_object = self.client.request("POST", "/api/ingest", b"[]", headers)
        self.assertEqual(not_object.status, 400)
        missing = self.client.request("POST", "/api/ingest", {"node": {"id": "node-1"}}, headers)
        self.assertEqual(missing.status, 400)
        wrong_shape = self.client.request("POST", "/api/ingest", {"node": [], "sample": {}}, headers)
        self.assertEqual(wrong_shape.status, 400)
        self.assertEqual(self.client.request("POST", "/other", {}).status, 404)
        self.assertEqual(self.client.request("PUT", "/api/ingest", {}).status, 405)
        port = self.server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.putrequest("POST", "/api/ingest")
            conn.putheader("Content-Length", "999999")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("X-Probe-Token", token)
            conn.endheaders()
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, 413)
            self.assertIn(b"error", body)
        finally:
            conn.close()
        self.assertEqual(self.client.request("GET", "/api/health").status, 200)
        # A token for another node must not write this node.
        other_token = derive_agent_token(self.secret, "other-node")
        rejected = self.client.request("POST", "/api/ingest",
                                       {"node": make_meta("node-1"), "sample": make_sample()},
                                       {"X-Probe-Token": other_token})
        self.assertEqual(rejected.status, 401)

    def test_maintenance_thread_creates_offline_alert_and_prunes(self):
        self.app.store.register_node(make_meta("ghost"), source="push", now=now_ts())
        maintenance = MaintenanceThread(self.app, interval=0.05, prune_every=0, sample_days=7, alert_days=30)
        deleted = maintenance.tick()
        self.assertIsNotNone(deleted)
        alerts = self.app.store.list_alerts(status="active", thresholds=self.app.thresholds)
        self.assertEqual(alerts["counts"]["active"], 1)
        self.assertEqual(alerts["alerts"][0]["rule"], "offline")
        self.assertEqual(alerts["alerts"][0]["node_id"], "ghost")
        # tick again: one active offline alert, no duplicate rows
        maintenance.tick()
        alerts = self.app.store.list_alerts(status="all", thresholds=self.app.thresholds)
        self.assertEqual(alerts["counts"]["active"], 1)
        self.assertEqual(alerts["counts"]["resolved"], 0)


if __name__ == "__main__":
    unittest.main()
