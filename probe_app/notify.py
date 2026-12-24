"""Feishu (Lark) custom-bot notifications for alert transitions."""

import base64
import hashlib
import hmac
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque

from .util import compact_json

SEVERITY_RANK = {"warning": 1, "critical": 2}
SEVERITY_LABELS = {"warning": "警告", "critical": "严重"}
TEMPLATES = {"warning": "orange", "critical": "red", "resolved": "green"}
MAX_QUEUE = 200


def build_sign(secret, timestamp):
    """Feishu signature: Base64(HMAC-SHA256(key=timestamp+"\n"+secret, data=b"")) ."""
    string_to_sign = "%d\n%s" % (int(timestamp), secret)
    digest = hmac.new(string_to_sign.encode("utf-8"), b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def _field(label, value, short=True):
    return {"is_short": bool(short), "text": {"tag": "lark_md", "content": "**%s**\n%s" % (label, value)}}


def build_card(event, node_name="", keyword="", footer=""):
    """Build an interactive-card payload for one alert transition."""
    resolved = bool(event.get("resolved_at"))
    severity = str(event.get("severity") or "warning").lower()
    tone = "resolved" if resolved else ("critical" if severity == "critical" else "warning")
    node = node_name or event.get("node_name") or event.get("node_id") or "未知节点"
    rule = event.get("rule_label") or event.get("rule") or "指标"
    if resolved:
        title = "%s · %s 已恢复" % (node, rule)
    else:
        title = "%s · %s" % (node, event.get("message") or (rule + "异常"))
    if keyword:
        title = keyword + " " + title
    fields = [_field("节点", node), _field("规则", rule)]
    if event.get("value") is not None:
        unit = event.get("unit") or "%"
        threshold = event.get("threshold")
        detail = "%s%s" % (_fmt_number(event.get("value")), unit)
        if threshold is not None:
            detail += "（阈值 %s%s）" % (_fmt_number(threshold), unit)
        fields.append(_field("当前值", detail))
    fields.append(_field("级别", SEVERITY_LABELS.get(severity, severity)))
    if resolved:
        fields.append(_field("恢复时间", _fmt_time(event.get("resolved_at"))))
    else:
        fields.append(_field("触发时间", _fmt_time(event.get("started_at") or event.get("updated_at"))))
    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": TEMPLATES.get(tone, "orange"),
            "title": {"tag": "plain_text", "content": title[:120]},
        },
        "elements": [{"tag": "div", "fields": fields}],
    }
    footer_text = footer or event.get("footer") or "轻巡 · Intranet Probe"
    if footer_text:
        card["elements"].append({"tag": "note", "elements": [{"tag": "plain_text", "content": footer_text[:200]}]})
    return {"msg_type": "interactive", "card": card}


def _fmt_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == int(number):
        return str(int(number))
    return ("%.2f" % number).rstrip("0").rstrip(".")


def _fmt_time(ts):
    try:
        seconds = int(ts)
    except (TypeError, ValueError):
        return "—"
    if seconds <= 0:
        return "—"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seconds))


def event_key(event):
    resolved = event.get("resolved_at")
    if resolved:
        return "%s|%s|resolved|%s" % (event.get("node_id"), event.get("rule"), resolved)
    return "%s|%s|fired|%s|%s" % (event.get("node_id"), event.get("rule"), event.get("severity"),
                                  event.get("started_at") or event.get("updated_at") or "")


_HTTPS_OPENER = None
_HTTPS_SSL_CONTEXT = None
_HTTPS_OPENER_LOCK = threading.RLock()


def _ca_bundle_candidates():
    """Known CA bundle locations, including MSYS2's usr/ssl sibling for its UCRT64 Python."""
    candidates = []
    for name in ("PROBE_FEISHU_CA_BUNDLE", "PROBE_CA_BUNDLE", "SSL_CERT_FILE",
                 "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        value = os.environ.get(name)
        if value:
            candidates.append(value)
    try:
        import certifi  # optional; never required
        candidates.append(certifi.where())
    except Exception:
        pass
    if os.name == "nt":
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        msys_root = os.path.dirname(os.path.dirname(exe_dir))
        candidates.extend([
            os.path.join(msys_root, "usr", "ssl", "certs", "ca-bundle.crt"),
            os.path.join(msys_root, "usr", "ssl", "cert.pem"),
            os.path.join(msys_root, "mingw64", "etc", "ssl", "certs", "ca-bundle.crt"),
            os.path.join(msys_root, "ucrt64", "etc", "ssl", "certs", "ca-bundle.crt"),
        ])
    candidates.extend([
        "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem", "/etc/ssl/certs/ca-bundle.crt", "/usr/local/etc/openssl/cert.pem",
    ])
    seen = set()
    result = []
    for path in candidates:
        if path and path not in seen and os.path.isfile(path):
            seen.add(path)
            result.append(path)
    return result


def _https_ssl_context():
    """Return an SSL context with real CA roots; MSYS2 UCRT64 Python ships an empty cert dir."""
    global _HTTPS_SSL_CONTEXT
    if _HTTPS_SSL_CONTEXT is not None:
        return _HTTPS_SSL_CONTEXT
    with _HTTPS_OPENER_LOCK:
        if _HTTPS_SSL_CONTEXT is not None:
            return _HTTPS_SSL_CONTEXT
        context = ssl.create_default_context()
        if not context.get_ca_certs():
            for candidate in _ca_bundle_candidates():
                try:
                    loaded = ssl.create_default_context(cafile=candidate)
                    if loaded.get_ca_certs():
                        context = loaded
                        break
                except (OSError, ssl.SSLError):
                    continue
        _HTTPS_SSL_CONTEXT = context
        return context


def _open_url(request, timeout=5.0, opener=None):
    """Open an HTTP(S) request with verified TLS; custom openers are kept for tests/callers."""
    global _HTTPS_OPENER
    if opener is not None:
        return opener(request, timeout=timeout)
    if request.full_url.lower().startswith("https://"):
        with _HTTPS_OPENER_LOCK:
            if _HTTPS_OPENER is None:
                # The Windows registry/system proxy (e.g. a local Clash instance) made urllib
                # stall on Feishu requests. Connect directly by default; set PROBE_FEISHU_PROXY
                # explicitly when an outbound HTTP proxy is actually required.
                proxy = (os.environ.get("PROBE_FEISHU_PROXY") or "").strip()
                proxy_handler = (urllib.request.ProxyHandler({"http": proxy, "https": proxy})
                                 if proxy else urllib.request.ProxyHandler({}))
                _HTTPS_OPENER = urllib.request.build_opener(
                    proxy_handler, urllib.request.HTTPSHandler(context=_https_ssl_context()))
            https_opener = _HTTPS_OPENER
        return https_opener.open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)


def parse_open_ids(value):
    """Accept a comma/space separated string or list and return unique open_id values."""
    if isinstance(value, (list, tuple)):
        parts = []
        for item in value:
            parts.extend(str(item or "").replace(",", " ").replace(";", " ").split())
    else:
        parts = str(value or "").replace(",", " ").replace(";", " ").split()
    result = []
    seen = set()
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not part.startswith("ou_") or len(part) > 80:
            raise ValueError("open_id 格式不正确（应以 ou_ 开头）: %s" % part[:32])
        if part not in seen:
            seen.add(part)
            result.append(part)
    return result


def post_webhook(url, payload, timeout=5.0, opener=None):
    """POST one JSON payload and return (ok, message)."""
    body = compact_json(payload).encode("utf-8")
    if len(body) > 20000:
        return False, "请求体超过飞书 20 KB 限制"
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with _open_url(request, timeout=timeout, opener=opener) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return False, "HTTP %s" % exc.code
    except Exception as exc:
        return False, str(exc) or exc.__class__.__name__
    try:
        data = json.loads(raw)
    except ValueError:
        return False, raw[:160]
    code = data.get("code", data.get("StatusCode"))
    if code in (0, None) and data.get("msg", data.get("StatusMessage", "success")) in ("success", None):
        return True, "success"
    if code == 0:
        return True, "success"
    return False, "code=%s msg=%s" % (code, data.get("msg") or data.get("StatusMessage") or "")


class FeishuNotifier(object):
    """Queue alert transitions and deliver them as Feishu cards in a worker thread."""

    def __init__(self, webhook="", secret="", min_severity="warning", notify_resolved=True, keyword="",
                 timeout=5.0, retries=2, retry_delay=1.5, footer="", opener=None, log=None,
                 clock=None, sender=None, app_id="", app_secret="", open_ids=None,
                 api_base="https://open.feishu.cn"):
        self.webhook = (webhook or "").strip()
        if self.webhook and not self.webhook.startswith(("http://", "https://")):
            raise ValueError("飞书 Webhook 必须以 http:// 或 https:// 开头")
        self.app_id = (app_id or "").strip()
        self.app_secret = (app_secret or "").strip()
        try:
            self.open_ids = parse_open_ids(open_ids)
        except ValueError:
            raise
        if self.open_ids and not self.open_ids:
            self.open_ids = []
        if self.open_ids or self.app_id or self.app_secret:
            self.provider = "app"
            if not (self.app_id and self.app_secret and self.open_ids):
                raise ValueError("自建应用模式需要 App ID、App Secret 和至少一个用户 open_id")
        else:
            self.provider = "webhook" if self.webhook else ""
        self.api_base = (api_base or "https://open.feishu.cn").rstrip("/")
        self._tenant_token = ""
        self._tenant_token_expire = 0.0
        self.secret = (secret or "").strip()
        self.min_severity = (min_severity or "warning").strip().lower()
        if self.min_severity not in SEVERITY_RANK:
            raise ValueError("min_severity 仅支持 warning 或 critical")
        self.notify_resolved = bool(notify_resolved)
        self.keyword = (keyword or "").strip()
        self.timeout = max(1.0, float(timeout))
        self.retries = max(0, int(retries))
        self.retry_delay = max(0.0, float(retry_delay))
        self.footer = footer
        self.opener = opener
        self.log = log or (lambda message: None)
        self.clock = clock or (lambda: int(time.time()))
        self.sender = sender or post_webhook
        self._queue = deque()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._seen = set()
        self._seen_order = deque(maxlen=512)
        self.stats = {"queued": 0, "sent": 0, "failed": 0, "skipped": 0, "dropped": 0}

    def enabled(self):
        return self.provider in ("webhook", "app")

    def should_send(self, event):
        if not self.enabled():
            return False
        if event.get("resolved_at") and not self.notify_resolved:
            return False
        if event.get("resolved_at"):
            return True
        severity = str(event.get("severity") or "warning").lower()
        return SEVERITY_RANK.get(severity, 1) >= SEVERITY_RANK[self.min_severity]

    def submit(self, event, node_name=""):
        """Queue one transition; duplicates (same node/rule/state) are dropped."""
        if not self.should_send(event):
            with self._lock:
                self.stats["skipped"] += 1
            return False
        key = event_key(event)
        with self._lock:
            if key in self._seen:
                self.stats["skipped"] += 1
                return False
            if len(self._seen_order) == self._seen_order.maxlen:
                oldest = self._seen_order[0]
                self._seen.discard(oldest)
            self._seen_order.append(key)
            self._seen.add(key)
            if len(self._queue) >= MAX_QUEUE:
                self._queue.popleft()
                self.stats["dropped"] += 1
            self._queue.append((dict(event), node_name))
            self.stats["queued"] += 1
        self._wake.set()
        return True

    def submit_many(self, events, names=None):
        names = names or {}
        sent = 0
        for event in events or []:
            if self.submit(event, names.get(event.get("node_id"), "")):
                sent += 1
        return sent

    def build_payload(self, event, node_name=""):
        payload = build_card(event, node_name=node_name, keyword=self.keyword, footer=self.footer)
        if self.secret:
            timestamp = int(self.clock())
            payload["timestamp"] = str(timestamp)
            payload["sign"] = build_sign(self.secret, timestamp)
        return payload

    def _post_api_json(self, url, payload, headers=None):
        """POST JSON for the app-bot Open API; returns (ok, parsed, message)."""
        data = compact_json(payload).encode("utf-8")
        all_headers = {"Content-Type": "application/json; charset=utf-8"}
        all_headers.update(headers or {})
        request = urllib.request.Request(url, data=data, method="POST", headers=all_headers)
        try:
            with _open_url(request, timeout=self.timeout, opener=self.opener) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read().decode("utf-8", "replace")
                parsed = json.loads(raw)
            except Exception:
                parsed = None
            return False, parsed, "HTTP %s" % exc.code
        except Exception as exc:
            return False, None, str(exc) or exc.__class__.__name__
        try:
            parsed = json.loads(raw)
        except ValueError:
            return False, None, raw[:160]
        if parsed.get("code") == 0:
            return True, parsed, "success"
        return False, parsed, "code=%s msg=%s" % (parsed.get("code"), parsed.get("msg") or "")

    def _get_tenant_token(self, force=False):
        if not force and self._tenant_token and time.time() < self._tenant_token_expire:
            return self._tenant_token
        ok, parsed, message = self._post_api_json(
            self.api_base + "/open-apis/auth/v3/tenant_access_token/internal",
            {"app_id": self.app_id, "app_secret": self.app_secret},
        )
        if not ok or not isinstance(parsed, dict):
            self._last_app_error = "获取 tenant_access_token 失败：%s" % message
            return ""
        token = parsed.get("tenant_access_token") or ""
        if not token:
            self._last_app_error = "获取 tenant_access_token 失败：响应中没有 token"
            return ""
        try:
            expire = int(parsed.get("expire") or 7200)
        except (TypeError, ValueError):
            expire = 7200
        self._tenant_token = token
        self._tenant_token_expire = time.time() + max(60, expire - 300)
        return token

    def build_app_message(self, event, node_name="", open_id=""):
        card = build_card(event, node_name=node_name, keyword=self.keyword, footer=self.footer)["card"]
        return {"receive_id": open_id, "msg_type": "interactive", "content": compact_json(card)}

    def _send_app_once(self, event, node_name=""):
        token = self._get_tenant_token()
        if not token:
            return False, getattr(self, "_last_app_error", "获取 tenant_access_token 失败")
        url = self.api_base + "/open-apis/im/v1/messages?receive_id_type=open_id"
        errors = []
        sent = 0
        for open_id in self.open_ids:
            payload = self.build_app_message(event, node_name, open_id)
            ok, parsed, message = self._post_api_json(url, payload, {"Authorization": "Bearer " + token})
            code = parsed.get("code") if isinstance(parsed, dict) else None
            if not ok and code in (99991661, 99991663, 99991664, 99991668, 99991669):
                token = self._get_tenant_token(force=True)
                if token:
                    ok, parsed, message = self._post_api_json(url, payload, {"Authorization": "Bearer " + token})
            if ok:
                sent += 1
            else:
                errors.append("%s: %s" % (open_id, message))
        if errors:
            return False, "；".join(errors)
        return True, "success"

    def send_now(self, event, node_name=""):
        """Deliver synchronously (used by the CLI test command and the worker)."""
        if self.provider == "app":
            attempt = 0
            while True:
                ok, message = self._send_app_once(event, node_name)
                if ok:
                    return True, "success"
                attempt += 1
                if attempt > self.retries:
                    return False, message
                if self.retry_delay:
                    time.sleep(self.retry_delay * attempt)
        payload = self.build_payload(event, node_name)
        attempt = 0
        while True:
            ok, message = self.sender(self.webhook, payload, self.timeout)
            if ok:
                return True, "success"
            attempt += 1
            if attempt > self.retries:
                return False, message
            if self.retry_delay:
                time.sleep(self.retry_delay * attempt)

    def _run(self):
        while not self._stop.is_set():
            with self._lock:
                item = self._queue.popleft() if self._queue else None
            if item is None:
                self._wake.wait(0.5)
                self._wake.clear()
                continue
            event, node_name = item
            ok, message = self.send_now(event, node_name)
            with self._lock:
                self.stats["sent" if ok else "failed"] += 1
            if ok:
                self.log("[feishu] 已推送 %s/%s %s" % (event.get("node_id"), event.get("rule"),
                                                       "恢复" if event.get("resolved_at") else "告警"))
            else:
                self.log("[feishu] 推送失败 %s/%s：%s" % (event.get("node_id"), event.get("rule"), message))

    def start(self):
        # App-bot mode has no webhook URL, but still needs the background worker.
        if self._thread is None and self.enabled():
            self._thread = threading.Thread(target=self._run, name="qingxun-feishu", daemon=True)
            self._thread.start()
        return self._thread

    def stop(self):
        self._stop.set()
        self._wake.set()

    def flush(self, timeout=5.0):
        """Wait until the queue drains or the timeout elapses (used in tests)."""
        deadline = time.time() + float(timeout)
        while time.time() < deadline:
            with self._lock:
                if not self._queue:
                    return True
            time.sleep(0.02)
        return False
