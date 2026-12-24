"""Standard-library HTTP hub: ingestion API, JSON API and static dashboard."""

import base64
import copy
import gzip
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .alerts import merge_thresholds
from .fleet import LEGACY_NODE_IDS, normalize_fleet_nodes
from .notify import FeishuNotifier, parse_open_ids
from .util import (clean_node_meta, compact_json, endpoint_for, node_sort_key, now_ts, parse_range,
                   token_matches, valid_node_id)


MAX_BODY_BYTES = 262144
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
STATIC_CACHE = {}
STATIC_CACHE_LOCK = threading.Lock()
COMPRESSIBLE_TYPES = ("application/json", "application/javascript", "text/", "image/svg+xml")


class ApiError(Exception):
    def __init__(self, status, message, headers=None):
        Exception.__init__(self, message)
        self.status = status
        self.message = message
        self.headers = headers or {}


class HubApp(object):
    def __init__(self, store, secret="", thresholds=None, admin_password="", fleet=None, mode="push",
                 web_dir=None, verbose=False, allow_anonymous=False, log=None, notifier=None,
                 settings_defaults=None):
        self.store = store
        self.secret = (secret or "").strip()
        self.admin_password = admin_password or ""
        self.fleet = fleet if fleet is not None else {"nodes": [], "defaults": {}}
        self.fleet.setdefault("defaults", {})
        self.mode = mode
        self.web_dir = web_dir or WEB_DIR
        self.verbose = verbose
        self.allow_anonymous = allow_anonymous
        self.log = log or (lambda message: sys.stderr.write(message + "\n"))
        # Bootstrap the first admin from the legacy admin password; later password/role changes
        # are stored in SQLite and survive restarts. Without users (and without a password) the
        # panel stays in local open mode for backwards compatibility.
        self.auth_required = self.store.count_users() > 0
        if not self.auth_required and self.admin_password:
            self.store.create_user("admin", self.admin_password, "admin")
            self.auth_required = True
        self.poller = None
        self._settings_lock = threading.RLock()
        self._manage_notifier = notifier is None
        self.notifier = notifier
        # Defaults come from CLI/env; settings saved from the UI (SQLite) override them on restart.
        self.settings = self._load_initial_settings(thresholds, settings_defaults or {})
        self.thresholds = dict(self.settings["thresholds"])
        self.fleet["defaults"]["interval"] = self.settings["ssh_interval"]
        self.fleet_by_id = dict((node["id"], node) for node in self.fleet.get("nodes", []))
        # Store-level hook: every alert transition (ingest, poller, maintenance, or a read-triggered
        # offline sweep) is logged and forwarded exactly once.
        self.store.alert_hook = self.publish_alerts
        if self._manage_notifier:
            self._start_notifier_from_settings()

    def authenticate(self, username, password):
        """Return the public user record for valid enabled credentials, else None."""
        if not self.auth_required:
            return {"username": "admin", "role": "admin", "anonymous": True, "id": None}
        return self.store.verify_user(username, password)

    @staticmethod
    def _clean_username(username):
        text = str(username or "").strip()
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,31}$", text):
            raise ApiError(400, "用户名需为 2–32 位字母、数字、点、下划线或连字符，并以字母/数字开头")
        return text

    @staticmethod
    def _clean_user_password(password, required=False):
        text = str(password or "")
        if not text and not required:
            return None
        if len(text) < 8:
            raise ApiError(400, "密码至少 8 位")
        if len(text) > 128:
            raise ApiError(400, "密码不能超过 128 位")
        return text

    def list_users(self):
        return self.store.list_users()

    def add_user(self, payload):
        if not isinstance(payload, dict):
            raise ApiError(400, "请求体必须是 JSON 对象")
        username = self._clean_username(payload.get("username"))
        password = self._clean_user_password(payload.get("password"), required=True)
        role = str(payload.get("role") or "viewer").strip().lower()
        if role not in ("admin", "viewer"):
            raise ApiError(400, "角色仅支持 admin 或 viewer")
        if any(user["username"] == username for user in self.store.list_users()):
            raise ApiError(409, "用户名已存在")
        return self.store.create_user(username, password, role)

    def update_user(self, user_id, payload, actor_name=None):
        if not isinstance(payload, dict):
            raise ApiError(400, "请求体必须是 JSON 对象")
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            raise ApiError(404, "用户不存在")
        current = self.store.get_user(uid)
        if current is None:
            raise ApiError(404, "用户不存在")
        role = str(payload.get("role", current["role"])).strip().lower()
        if role not in ("admin", "viewer"):
            raise ApiError(400, "角色仅支持 admin 或 viewer")
        enabled = bool(payload.get("enabled", current["enabled"]))
        password = self._clean_user_password(payload.get("password"), required=False)
        losing_admin = current["role"] == "admin" and current["enabled"] and (role != "admin" or not enabled)
        if losing_admin:
            if actor_name and actor_name == current["username"]:
                raise ApiError(400, "不能禁用或降级当前登录账号")
            if self.store.count_enabled_admins(exclude_id=uid) == 0:
                raise ApiError(400, "至少保留一名启用的管理员")
        return self.store.update_user(uid, role=role, enabled=enabled, password=password)

    def delete_user(self, user_id, actor_name=None):
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            raise ApiError(404, "用户不存在")
        current = self.store.get_user(uid)
        if current is None:
            raise ApiError(404, "用户不存在")
        if actor_name and actor_name == current["username"]:
            raise ApiError(400, "不能删除当前登录账号")
        if current["role"] == "admin" and current["enabled"] and self.store.count_enabled_admins(exclude_id=uid) == 0:
            raise ApiError(400, "至少保留一名启用的管理员")
        self.store.delete_user(uid)
        return {"ok": True, "id": uid, "username": current["username"]}

    @staticmethod
    def _blank_feishu():
        return {"enabled": False, "provider": "webhook", "webhook": "", "secret": "", "keyword": "",
                "min_severity": "warning", "notify_resolved": True,
                "app_id": "", "app_secret": "", "open_ids": ""}

    @staticmethod
    def _clean_feishu_field(feishu, key, value):
        if key in ("enabled", "notify_resolved"):
            feishu[key] = bool(value)
        elif key == "min_severity":
            text = str(value or "warning").strip().lower()
            if text not in ("warning", "critical"):
                raise ValueError("feishu.min_severity 仅支持 warning 或 critical")
            feishu[key] = text
        elif key == "keyword":
            feishu[key] = str(value or "").strip()[:64]
        elif key == "provider":
            text = str(value or "webhook").strip().lower()
            if text not in ("webhook", "app"):
                raise ValueError("feishu.provider 仅支持 webhook 或 app")
            feishu[key] = text
        elif key == "open_ids":
            feishu[key] = ", ".join(parse_open_ids(value))
        elif key == "app_id":
            feishu[key] = str(value or "").strip()[:120]
        elif key == "app_secret":
            feishu[key] = str(value or "").strip()[:300]
        else:
            feishu[key] = str(value or "").strip()

    def _load_initial_settings(self, thresholds, defaults):
        settings = {
            "thresholds": merge_thresholds(thresholds),
            "ssh_interval": max(5, min(86400, int(defaults.get("ssh_interval") or self.fleet.get("defaults", {}).get("interval") or 60))),
            "feishu": self._blank_feishu(),
        }
        feishu_defaults = defaults.get("feishu") or {}
        for key in settings["feishu"]:
            if key in feishu_defaults and feishu_defaults[key] is not None:
                try:
                    self._clean_feishu_field(settings["feishu"], key, feishu_defaults[key])
                except ValueError:
                    pass
        persisted = self.store.get_setting("hub_settings")
        if isinstance(persisted, dict):
            if isinstance(persisted.get("thresholds"), dict):
                merged = dict(settings["thresholds"])
                merged.update(persisted["thresholds"])
                settings["thresholds"] = merge_thresholds(merged)
            try:
                saved_interval = int(persisted.get("ssh_interval"))
                if 5 <= saved_interval <= 86400:
                    settings["ssh_interval"] = saved_interval
            except (TypeError, ValueError):
                pass
            saved_feishu = persisted.get("feishu")
            if isinstance(saved_feishu, dict):
                for key in settings["feishu"]:
                    if key in saved_feishu:
                        try:
                            self._clean_feishu_field(settings["feishu"], key, saved_feishu[key])
                        except ValueError:
                            pass
        return settings

    def _start_notifier_from_settings(self):
        if self.notifier is not None and isinstance(self.notifier, FeishuNotifier):
            try:
                self.notifier.stop()
            except Exception:
                pass
        self.notifier = None
        feishu = self.settings.get("feishu") or {}
        if not feishu.get("enabled"):
            return
        provider = feishu.get("provider") or "webhook"
        try:
            if provider == "app":
                open_ids = parse_open_ids(feishu.get("open_ids"))
                if not (feishu.get("app_id") and feishu.get("app_secret") and open_ids):
                    self.log("[feishu] 自建应用机器人配置不完整，通知未启用")
                    return
                notifier = FeishuNotifier(
                    "", secret="", keyword=feishu.get("keyword", ""),
                    min_severity=feishu.get("min_severity", "warning"),
                    notify_resolved=bool(feishu.get("notify_resolved", True)), log=self.log,
                    app_id=feishu.get("app_id", ""), app_secret=feishu.get("app_secret", ""),
                    open_ids=open_ids)
                mode_text = "自建应用机器人，单聊 %d 人" % len(open_ids)
            else:
                if not feishu.get("webhook"):
                    self.log("[feishu] 未配置 Webhook，通知未启用")
                    return
                notifier = FeishuNotifier(
                    feishu["webhook"], secret=feishu.get("secret", ""), keyword=feishu.get("keyword", ""),
                    min_severity=feishu.get("min_severity", "warning"),
                    notify_resolved=bool(feishu.get("notify_resolved", True)), log=self.log)
                mode_text = "自定义机器人 Webhook"
            notifier.start()
            self.notifier = notifier
            self.log("[feishu] 已启用通知（%s；%s）" % (mode_text, "警告+严重" if notifier.min_severity == "warning" else "仅严重"))
        except Exception as exc:
            self.log("[feishu] 初始化失败：%s" % exc)


    def shutdown(self):
        if self._manage_notifier and self.notifier is not None:
            try:
                self.notifier.stop()
            except Exception:
                pass

    def publish_alerts(self, fired, resolved, names=None):
        """Forward alert transitions to the notifier and log them once, in one place."""
        if not fired and not resolved:
            return 0
        if names is None:
            names = {}
            try:
                for node in self.store.nodes_index():
                    names[node["id"]] = node["name"]
            except Exception:
                names = {}
        else:
            merged = {}
            try:
                for node in self.store.nodes_index():
                    merged[node["id"]] = node["name"]
            except Exception:
                pass
            merged.update(names)
            names = merged
        for item in fired or []:
            self.log("[alert] 触发 %s/%s：%s" % (item.get("node_id"), item.get("rule"), item.get("message")))
        for item in resolved or []:
            self.log("[alert] 恢复 %s/%s" % (item.get("node_id"), item.get("rule")))
        if self.notifier is None:
            return 0
        try:
            return self.notifier.submit_many(list(fired or []) + list(resolved or []), names)
        except Exception as exc:
            self.log("[feishu] 入队失败：%s" % exc)
            return 0

    def _node_summary(self, node):
        host = node.get("campus_host") or ""
        port = int(node.get("campus_port") or 22)
        return {
            "id": node["id"], "name": node.get("name") or node["id"],
            "group": node.get("group") or node.get("group_name") or "未分组",
            "campus_host": host, "campus_port": port,
            "campus_endpoint": endpoint_for(host, port),
            "intranet_ip": node.get("intranet_ip") or node.get("intranet") or "",
            "ssh_user": node.get("ssh_user") or "",
        }

    def _feishu_public(self):
        feishu = self.settings["feishu"]
        webhook = feishu.get("webhook") or ""
        return {
            "enabled": bool(feishu.get("enabled")),
            "provider": feishu.get("provider") or "webhook",
            "webhook_set": bool(webhook),
            "webhook_hint": ("…" + webhook[-8:]) if webhook else "",
            "secret_set": bool(feishu.get("secret")),
            "app_id": feishu.get("app_id") or "",
            "app_secret_set": bool(feishu.get("app_secret")),
            "open_ids": feishu.get("open_ids") or "",
            "keyword": feishu.get("keyword") or "",
            "min_severity": feishu.get("min_severity") or "warning",
            "notify_resolved": bool(feishu.get("notify_resolved", True)),
            "active": self.notifier is not None,
        }

    def settings_payload(self):
        with self._settings_lock:
            now = now_ts()
            nav = self.store.nav_counts(now=now, thresholds=self.thresholds)
            fleet_nodes = sorted(self.fleet.get("nodes", []), key=lambda node: node_sort_key(node.get("id")))
            nodes = [self._node_summary(node) for node in fleet_nodes]
            return {
                "generated_at": now, "mode": self.mode, "version": __version__,
                "thresholds": dict(self.thresholds), "ssh_interval": self.settings["ssh_interval"],
                "feishu": self._feishu_public(), "nodes": nodes, "nav": nav,
            }

    def update_settings(self, payload):
        if not isinstance(payload, dict):
            raise ApiError(400, "请求体必须是 JSON 对象")
        with self._settings_lock:
            updated = copy.deepcopy(self.settings)
            if "thresholds" in payload:
                raw = payload.get("thresholds")
                if not isinstance(raw, dict):
                    raise ApiError(400, "thresholds 必须是对象")
                merged = dict(updated["thresholds"])
                for key, value in raw.items():
                    if key not in merged:
                        raise ApiError(400, "未知的阈值字段: %s" % key)
                    merged[key] = value
                updated["thresholds"] = merge_thresholds(merged)
            if "ssh_interval" in payload:
                try:
                    interval = int(payload.get("ssh_interval"))
                except (TypeError, ValueError):
                    raise ApiError(400, "ssh_interval 必须是整数秒")
                if interval < 5 or interval > 86400:
                    raise ApiError(400, "采集间隔需在 5–86400 秒之间")
                updated["ssh_interval"] = interval
            if "feishu" in payload:
                raw = payload.get("feishu")
                if not isinstance(raw, dict):
                    raise ApiError(400, "feishu 必须是对象")
                if raw.get("clear"):
                    updated["feishu"] = self._blank_feishu()
                else:
                    feishu = updated["feishu"]
                    try:
                        if "enabled" in raw:
                            feishu["enabled"] = bool(raw.get("enabled"))
                        if raw.get("webhook"):
                            webhook = str(raw.get("webhook")).strip()
                            if not webhook.startswith(("http://", "https://")) or len(webhook) > 500:
                                raise ValueError("Webhook 必须以 http:// 或 https:// 开头，且不超过 500 字符")
                            feishu["webhook"] = webhook
                        if raw.get("secret"):
                            feishu["secret"] = str(raw.get("secret")).strip()
                        if raw.get("app_secret"):
                            feishu["app_secret"] = str(raw.get("app_secret")).strip()[:300]
                        if raw.get("clear_secret"):
                            if (feishu.get("provider") or "webhook") == "app":
                                feishu["app_secret"] = ""
                            else:
                                feishu["secret"] = ""
                        for key in ("keyword", "min_severity", "notify_resolved", "provider", "app_id", "open_ids"):
                            if key in raw:
                                self._clean_feishu_field(feishu, key, raw.get(key))
                    except ValueError as exc:
                        raise ApiError(400, str(exc))
                    provider = feishu.get("provider") or "webhook"
                    if feishu.get("enabled"):
                        if provider == "app":
                            if not (feishu.get("app_id") and feishu.get("app_secret") and parse_open_ids(feishu.get("open_ids"))):
                                raise ApiError(400, "启用自建应用机器人前请填写 App ID、App Secret 和至少一个用户 open_id")
                        elif not feishu.get("webhook"):
                            raise ApiError(400, "启用自定义机器人前请先填写 Webhook URL")
            # Persist first, then apply atomically to the running process.
            self.store.set_setting("hub_settings", updated)
            self.settings = updated
            self.thresholds = dict(updated["thresholds"])
            self.fleet.setdefault("defaults", {})["interval"] = updated["ssh_interval"]
            if self.poller is not None:
                self.poller.thresholds = self.thresholds
                self.poller.interval = updated["ssh_interval"]
            if self._manage_notifier:
                self._start_notifier_from_settings()
            self.store.refresh_offline_alerts(now=now_ts(), thresholds=self.thresholds)
            return self.settings_payload()

    def test_feishu(self):
        feishu = self.settings.get("feishu") or {}
        provider = feishu.get("provider") or "webhook"
        try:
            if provider == "app":
                open_ids = parse_open_ids(feishu.get("open_ids"))
                if not (feishu.get("app_id") and feishu.get("app_secret") and open_ids):
                    raise ApiError(400, "请先填写自建应用的 App ID、App Secret 和至少一个用户 open_id")
                notifier = FeishuNotifier(
                    "", secret="", keyword=feishu.get("keyword", ""), min_severity="warning",
                    notify_resolved=True, retries=1, retry_delay=0.4, log=self.log,
                    app_id=feishu.get("app_id", ""), app_secret=feishu.get("app_secret", ""), open_ids=open_ids)
            else:
                if not feishu.get("webhook"):
                    raise ApiError(400, "尚未配置飞书 Webhook，无法发送测试消息")
                notifier = FeishuNotifier(
                    feishu["webhook"], secret=feishu.get("secret", ""), keyword=feishu.get("keyword", ""),
                    min_severity="warning", notify_resolved=True, retries=1, retry_delay=0.4, log=self.log)
        except ValueError as exc:
            raise ApiError(400, str(exc))
        now = now_ts()
        event = {"node_id": "system", "node_name": "轻巡", "rule": "test", "rule_label": "通知测试",
                 "severity": "warning", "message": "飞书通知测试", "value": 86.0, "threshold": 85.0,
                 "unit": "%", "started_at": now, "test": True}
        ok, message = notifier.send_now(event, node_name="轻巡")
        if not ok:
            raise ApiError(502, "飞书发送失败：%s" % message)
        return {"ok": True, "message": "测试消息已发送，请检查飞书群"}

    def _persist_fleet(self):
        items = []
        for node in self.fleet.get("nodes", []):
            items.append({
                "id": node["id"], "name": node.get("name") or node["id"],
                "group": node.get("group") or node.get("group_name") or "未分组",
                "campus_host": node.get("campus_host") or "",
                "campus_port": int(node.get("campus_port") or 22),
                "intranet": node.get("intranet_ip") or node.get("intranet") or "",
                "ssh_user": node.get("ssh_user") or "", "ssh_key": node.get("ssh_key") or "",
            })
        items.sort(key=lambda item: node_sort_key(item.get("id")))
        self.store.set_setting("fleet_nodes", items)

    def add_node(self, payload):
        if not isinstance(payload, dict):
            raise ApiError(400, "请求体必须是节点对象")
        raw_id = payload.get("id")
        if not valid_node_id(raw_id):
            raise ApiError(400, "节点 ID 只能包含字母、数字、点、下划线和连字符，长度 1–48")
        if raw_id in LEGACY_NODE_IDS:
            raise ApiError(400, "节点 ID 已更名为 %s，请使用新编号" % LEGACY_NODE_IDS[raw_id])
        if any(node.get("id") == raw_id for node in self.fleet.get("nodes", [])):
            raise ApiError(409, "节点 ID 已存在")
        item = dict(payload)
        if not str(item.get("name") or "").strip():
            item["name"] = raw_id
        if not str(item.get("group") or "").strip():
            item["group"] = "未分组"
        if not str(item.get("campus_host") or "").strip():
            raise ApiError(400, "服务器地址（campus_host）不能为空")
        try:
            node = normalize_fleet_nodes([item])[0]
        except ValueError as exc:
            raise ApiError(400, str(exc))
        with self._settings_lock:
            self.fleet.setdefault("nodes", []).append(node)
            self.fleet["nodes"].sort(key=lambda item: node_sort_key(item.get("id")))
            self.fleet_by_id[node["id"]] = node
            now = now_ts()
            try:
                self.store.register_node(node, source=("ssh" if self.mode == "ssh" else "push"),
                                         now=now, first_seen=now, last_seen=None)
            except Exception:
                self.fleet["nodes"].remove(node)
                self.fleet_by_id.pop(node["id"], None)
                raise
            self._persist_fleet()
            return self._node_summary(node)

    def remove_node(self, node_id):
        with self._settings_lock:
            nodes = self.fleet.get("nodes", [])
            if not any(node.get("id") == node_id for node in nodes):
                raise ApiError(404, "节点不存在")
            self.fleet["nodes"] = [node for node in nodes if node.get("id") != node_id]
            self.fleet_by_id.pop(node_id, None)
            self.store.remove_node(node_id)
            self._persist_fleet()
            return {"ok": True, "removed": node_id}

    def enrich_node(self, raw_node):
        if not isinstance(raw_node, dict):
            raise ApiError(400, "node 必须是 JSON 对象")
        node_id = raw_node.get("id")
        if not valid_node_id(node_id):
            raise ApiError(400, "节点 ID 不合法")
        if node_id in LEGACY_NODE_IDS:
            raise ApiError(400, "节点 ID %s 已统一更名为 %s，请更新探针配置" % (node_id, LEGACY_NODE_IDS[node_id]))
        fleet_node = self.fleet_by_id.get(node_id)
        if fleet_node:
            # The inventory is authoritative for naming and campus/intranet mapping.
            # Agents may only refine runtime facts that the inventory does not know.
            merged = dict(fleet_node)
            for key in ("os", "kernel", "arch", "cpu_model", "agent_version", "hostname"):
                value = raw_node.get(key)
                if value is not None and (not isinstance(value, str) or value.strip()):
                    merged[key] = value
        else:
            merged = {}
            for key, value in raw_node.items():
                if value is None:
                    continue
                if isinstance(value, str) and not value.strip():
                    continue
                merged[key] = value
        merged["id"] = node_id
        merged.pop("ssh_user", None)
        merged.pop("ssh_key", None)
        try:
            return clean_node_meta(merged)
        except ValueError as exc:
            raise ApiError(400, str(exc))

    def ingest(self, token, body):
        if not isinstance(body, dict) or not isinstance(body.get("node"), dict) or not isinstance(body.get("sample"), dict):
            raise ApiError(400, "请求体需要包含 node 和 sample 对象")
        node_id = body["node"].get("id")
        if not valid_node_id(node_id):
            raise ApiError(400, "节点 ID 不合法")
        if self.secret:
            if not token_matches(self.secret, node_id, token):
                raise ApiError(401, "探针令牌无效")
        elif not self.allow_anonymous:
            raise ApiError(503, "中心端未配置探针密钥，已拒绝匿名写入")
        meta = self.enrich_node(body["node"])
        try:
            result = self.store.ingest(meta, body["sample"], thresholds=self.thresholds, source="push")
        except ValueError as exc:
            raise ApiError(400, str(exc))
        except Exception as exc:
            self.log("[hub] 写入采样失败: %s" % exc)
            raise
        return result

    def overview(self, range_key):
        key, _ = parse_range(range_key)
        payload = self.store.overview(now=now_ts(), thresholds=self.thresholds, range_key=key)
        payload["mode"] = self.mode
        payload["version"] = __version__
        payload["nav"] = {"total": payload["summary"]["total"], "active_alerts": payload["summary"]["active_alerts"]}
        return payload

    def node_detail(self, node_id, range_key):
        key, _ = parse_range(range_key)
        payload = self.store.node_detail(node_id, now=now_ts(), thresholds=self.thresholds, range_key=key)
        if payload is None:
            raise ApiError(404, "节点不存在")
        payload["mode"] = self.mode
        payload["version"] = __version__
        payload["nav"] = self.store.nav_counts(now=payload["generated_at"], thresholds=self.thresholds, refresh=False)
        return payload

    def alerts(self, status):
        if status not in ("active", "resolved", "all"):
            status = "all"
        payload = self.store.list_alerts(status=status, now=now_ts(), thresholds=self.thresholds)
        payload["mode"] = self.mode
        payload["version"] = __version__
        payload["nav"] = self.store.nav_counts(now=payload["generated_at"], thresholds=self.thresholds, refresh=False)
        return payload

    def health(self):
        payload = self.store.health()
        payload.update({"ok": True, "service": "qingxun-probe", "version": __version__, "mode": self.mode})
        return payload


class ProbeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "QingxunProbe/" + __version__
    sys_version = ""

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):
        if getattr(self.app, "verbose", False):
            sys.stderr.write("[http] %s %s\n" % (self.address_string(), fmt % args))

    def _send_bytes(self, status, body, content_type, extra_headers=None):
        headers = dict(extra_headers or {})
        base_type = content_type.split(";", 1)[0].strip().lower()
        accepted = (self.headers.get("Accept-Encoding") or "").lower()
        if (len(body) >= 1024 and status not in (204, 304)
                and any(base_type.startswith(prefix) for prefix in COMPRESSIBLE_TYPES)
                and "gzip" in accepted):
            body = gzip.compress(body, compresslevel=5)
            headers["Content-Encoding"] = "gzip"
            headers.setdefault("Vary", "Accept-Encoding")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        if self.close_connection:
            headers.setdefault("Connection", "close")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_not_modified(self, etag, cache_control):
        self.send_response(304)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache_control)
        self.send_header("Vary", "Accept-Encoding")
        self.end_headers()

    def _send_json(self, status, payload, extra_headers=None):
        headers = {"Cache-Control": "no-store"}
        if extra_headers:
            headers.update(extra_headers)
        self._send_bytes(status, compact_json(payload).encode("utf-8"), "application/json; charset=utf-8", headers)

    def _require_auth(self):
        """Require any enabled panel user (admin or viewer); sets self.current_user."""
        self.current_user = None
        if not self.app.auth_required:
            self.current_user = {"username": "admin", "role": "admin", "anonymous": True, "id": None}
            return True
        header = self.headers.get("Authorization") or ""
        username = supplied = ""
        sep = ""
        if header.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(header.split(None, 1)[1]).decode("utf-8")
                username, sep, supplied = decoded.partition(":")
            except Exception:
                sep = ""
        user = self.app.authenticate(username, supplied) if sep else None
        if not user:
            self.close_connection = True
            self._discard_body()
            self._send_json(401, {"ok": False, "error": "需要登录认证"},
                           {"WWW-Authenticate": 'Basic realm="Qingxun Probe", charset="UTF-8"'})
            return False
        self.current_user = user
        return True

    def _require_admin(self):
        """Require an authenticated user whose role is admin."""
        if not self._require_auth():
            return False
        if self.current_user.get("role") != "admin":
            self.close_connection = True
            self._discard_body()
            self._send_json(403, {"ok": False, "error": "需要管理员权限"})
            return False
        return True

    def _require_ui_header(self):
        """Reject cross-site form posts: UI mutations must carry this non-simple header."""
        if (self.headers.get("X-Requested-With") or "").strip() != "qingxun-probe":
            raise ApiError(403, "缺少 X-Requested-With: qingxun-probe 请求头")

    def _discard_body(self):
        """Drain an unread request body so closing the socket does not reset the response."""
        if self.command not in ("POST", "PUT", "DELETE") or getattr(self, "_body_read", False):
            return
        self._body_read = True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        # Oversized bodies are never read: responding early and closing is intentional.
        if length <= 0 or length > MAX_BODY_BYTES:
            return
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def _handle_error(self, exc):
        # An error may occur before a request body was consumed; drain it and close the
        # connection so the client can read the response instead of hitting a TCP reset.
        self._discard_body()
        self.close_connection = True
        if isinstance(exc, ApiError):
            self._send_json(exc.status, {"ok": False, "error": exc.message}, exc.headers)
            return
        self.app.log("[http] 未处理异常：\n" + traceback.format_exc())
        try:
            self._send_json(500, {"ok": False, "error": "服务器内部错误"})
        except Exception:
            pass

    def do_GET(self):
        try:
            self._handle_get()
        except ApiError as exc:
            self._handle_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self._handle_error(exc)

    def do_HEAD(self):
        self.do_GET()

    def _handle_get(self):
        parts = urlsplit(self.path)
        path = parts.path or "/"
        query = parse_qs(parts.query)
        if path == "/api/health":
            self._send_json(200, self.app.health())
            return
        if not self._require_auth():
            return
        if path == "/api/me":
            self._send_json(200, {"ok": True, "auth_required": self.app.auth_required, "user": self.current_user})
            return
        if path == "/api/users":
            if not self._require_admin():
                return
            self._send_json(200, {"ok": True, "users": self.app.list_users()})
            return
        if path == "/api/settings":
            self._send_json(200, self.app.settings_payload())
            return
        if path == "/api/overview":
            value = (query.get("range") or ["1h"])[0]
            self._send_json(200, self.app.overview(value))
            return
        if path == "/api/alerts":
            value = (query.get("status") or ["all"])[0]
            self._send_json(200, self.app.alerts(value))
            return
        match = re.match(r"^/api/nodes/([^/]+)$", path)
        if match:
            node_id = unquote(match.group(1))
            value = (query.get("range") or ["1h"])[0]
            self._send_json(200, self.app.node_detail(node_id, value))
            return
        if path.startswith("/api/"):
            raise ApiError(404, "接口不存在")
        self._serve_static(path)

    def _serve_static(self, path):
        if path == "/favicon.ico":
            self._send_bytes(204, b"", "image/x-icon")
            return
        if path == "/":
            path = "/index.html"
        relative = unquote(path).lstrip("/")
        if "\x00" in relative or ".." in relative.split("/"):
            raise ApiError(404, "文件不存在")
        web_root = os.path.realpath(self.app.web_dir)
        target = os.path.realpath(os.path.join(web_root, relative))
        if not (target == web_root or target.startswith(web_root + os.sep)):
            raise ApiError(404, "文件不存在")
        if not os.path.isfile(target):
            if "." not in os.path.basename(relative) and not relative.startswith("api/"):
                target = os.path.join(web_root, "index.html")
            else:
                raise ApiError(404, "文件不存在")
        try:
            info = os.stat(target)
        except OSError:
            raise ApiError(404, "文件不存在")
        cache_key = target
        with STATIC_CACHE_LOCK:
            cached = STATIC_CACHE.get(cache_key)
            if cached and cached[0] == info.st_mtime_ns and cached[1] == info.st_size:
                body, etag = cached[2], cached[3]
            else:
                cached = None
        if cached is None:
            try:
                with open(target, "rb") as handle:
                    body = handle.read()
            except (OSError, IOError):
                raise ApiError(404, "文件不存在")
            etag = '"' + hashlib.blake2b(body, digest_size=8).hexdigest() + '"'
            with STATIC_CACHE_LOCK:
                if len(STATIC_CACHE) >= 64:
                    STATIC_CACHE.clear()
                STATIC_CACHE[cache_key] = (info.st_mtime_ns, info.st_size, body, etag)
        if self.headers.get("If-None-Match") == etag:
            self._send_not_modified(etag, "no-cache")
            return
        content_type = MIME_TYPES.get(os.path.splitext(target)[1].lower(), "application/octet-stream")
        self._send_bytes(200, body, content_type, {"Cache-Control": "no-cache", "ETag": etag})

    def do_POST(self):
        self._body_read = False
        try:
            self._handle_post()
        except ApiError as exc:
            self._handle_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self._handle_error(exc)

    def _read_json_body(self):
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            raise ApiError(411, "缺少 Content-Length")
        try:
            length = int(length_header)
        except (TypeError, ValueError):
            raise ApiError(400, "Content-Length 不合法")
        if length < 0:
            raise ApiError(400, "Content-Length 不合法")
        if length > MAX_BODY_BYTES:
            raise ApiError(413, "请求体过大")
        raw = self.rfile.read(length) if length else b"{}"
        self._body_read = True
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "请求体不是合法 JSON")
        if not isinstance(body, dict):
            raise ApiError(400, "请求体必须是 JSON 对象")
        return body

    def _handle_post(self):
        path = urlsplit(self.path).path
        if path == "/api/ingest":
            body = self._read_json_body()
            result = self.app.ingest(self.headers.get("X-Probe-Token") or "", body)
            self._send_json(202, result)
            return
        if path in ("/api/settings/test", "/api/nodes", "/api/users"):
            if not self._require_admin():
                return
            self._require_ui_header()
            body = self._read_json_body()
            if path == "/api/settings/test":
                self._send_json(200, self.app.test_feishu())
            elif path == "/api/nodes":
                node = self.app.add_node(body)
                self._send_json(201, {"ok": True, "node": node})
            else:
                user = self.app.add_user(body)
                self._send_json(201, {"ok": True, "user": user})
            return
        raise ApiError(404, "接口不存在")

    def do_PUT(self):
        self._body_read = False
        try:
            self._handle_put()
        except ApiError as exc:
            self._handle_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self._handle_error(exc)

    def _handle_put(self):
        path = urlsplit(self.path).path
        user_match = re.match(r"^/api/users/(\d+)$", path)
        if path != "/api/settings" and not user_match:
            raise ApiError(405, "不支持的请求方法")
        if not self._require_admin():
            return
        self._require_ui_header()
        body = self._read_json_body()
        if user_match:
            user = self.app.update_user(int(user_match.group(1)), body, actor_name=self.current_user.get("username"))
            self._send_json(200, {"ok": True, "user": user})
        else:
            self._send_json(200, self.app.update_settings(body))

    def do_DELETE(self):
        try:
            self._handle_delete()
        except ApiError as exc:
            self._handle_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self._handle_error(exc)

    def _handle_delete(self):
        path = urlsplit(self.path).path
        node_match = re.match(r"^/api/nodes/([^/]+)$", path)
        user_match = re.match(r"^/api/users/(\d+)$", path)
        if not node_match and not user_match:
            raise ApiError(405, "不支持的请求方法")
        if not self._require_admin():
            return
        self._require_ui_header()
        if user_match:
            self._send_json(200, self.app.delete_user(int(user_match.group(1)), actor_name=self.current_user.get("username")))
        else:
            self._send_json(200, self.app.remove_node(unquote(node_match.group(1))))


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def create_server(app, host="127.0.0.1", port=8787):
    server = QuietThreadingHTTPServer((host, int(port)), ProbeHandler)
    server.app = app
    return server


class MaintenanceThread(threading.Thread):
    def __init__(self, app, interval=2.0, prune_every=3600, sample_days=7, alert_days=30):
        threading.Thread.__init__(self, name="qingxun-maintenance")
        self.daemon = True
        self.app = app
        self.interval = max(0.5, float(interval))
        self.prune_every = prune_every
        self.sample_days = sample_days
        self.alert_days = alert_days
        self.stop_event = threading.Event()
        self.last_prune = 0.0

    def tick(self):
        now = now_ts()
        self.app.store.refresh_offline_alerts(now=now, thresholds=self.app.thresholds)
        if time.time() - self.last_prune >= self.prune_every:
            deleted = self.app.store.prune(now=now, sample_days=self.sample_days, alert_days=self.alert_days)
            self.last_prune = time.time()
            return deleted
        return None

    def run(self):
        while not self.stop_event.wait(self.interval):
            try:
                self.tick()
            except Exception as exc:
                self.app.log("[hub] 后台维护异常：%s" % exc)

    def stop(self):
        self.stop_event.set()
