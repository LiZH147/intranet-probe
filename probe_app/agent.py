"""Long-running push agent for Ubuntu hosts."""

import json
import os
import signal
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__
from .collector import ProbeCollector
from .util import clean_node_meta, compact_json, derive_agent_token, valid_node_id


def detect_intranet_ip(hub_url):
    """Best-effort local address without sending any application traffic."""
    host = hub_url.split("://", 1)[-1].split("/", 1)[0].rsplit("@", 1)[-1]
    if host.startswith("["):
        host = host[1:].split("]", 1)[0]
    elif ":" in host:
        host = host.split(":", 1)[0]
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((host, 80))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return ""


def build_payload(config, sample):
    meta = sample.get("meta") or {}
    node = {
        "id": config["id"],
        "name": config["name"],
        "group": config["group"],
        "campus_host": config["campus_host"],
        "campus_port": config["campus_port"],
        "intranet_ip": config["intranet_ip"],
        "hostname": meta.get("hostname", ""),
        "os": meta.get("os", ""),
        "kernel": meta.get("kernel", ""),
        "arch": meta.get("arch", ""),
        "cpu_model": meta.get("cpu_model", ""),
        "agent_version": meta.get("agent_version", __version__),
    }
    return {"node": clean_node_meta(node), "sample": sample}


def post_sample(hub_url, token, payload, timeout=12):
    url = hub_url.rstrip("/") + "/api/ingest"
    data = compact_json(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Probe-Token": token,
            "User-Agent": "QingxunProbe-Agent/" + __version__,
        },
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
            return response.status, json.loads(body or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:240]
        except Exception:
            pass
        raise RuntimeError("HTTP %s %s" % (exc.code, detail))


def resolve_agent_token(explicit_token, secret, node_id, allow_anonymous=False):
    """Prefer a per-node token; fall back to deriving from the master secret."""
    token = (explicit_token or "").strip()
    if token:
        return token
    secret = (secret or "").strip()
    if secret:
        return derive_agent_token(secret, node_id)
    if allow_anonymous:
        return ""
    raise ValueError("缺少每节点令牌：请设置 PROBE_NODE_TOKEN（或 --token）；也兼容 --secret 快速测试")


def run_agent(args):
    hub = (args.hub or "").strip().rstrip("/")
    if not hub.startswith("http://") and not hub.startswith("https://"):
        print("错误：--hub 必须是 http:// 或 https:// 地址", file=sys.stderr)
        return 2
    if not valid_node_id(args.id):
        print("错误：节点 ID 只能使用字母、数字、点、下划线和连字符", file=sys.stderr)
        return 2
    try:
        token = resolve_agent_token(getattr(args, "token", ""), args.secret, args.id,
                                   getattr(args, "allow_anonymous", False))
    except ValueError as exc:
        print("错误：" + str(exc), file=sys.stderr)
        return 2
    interval = max(5, int(args.interval))
    intranet = (args.intranet or "").strip() or detect_intranet_ip(hub)
    try:
        campus_port = int(args.campus_port)
    except (TypeError, ValueError):
        campus_port = 22
    config = {
        "id": args.id,
        "name": args.name or args.id,
        "group": args.group or "未分组",
        "campus_host": args.campus_host or "",
        "campus_port": campus_port,
        "intranet_ip": intranet,
    }
    collector = ProbeCollector()
    stop = threading.Event()

    def request_stop(signum, frame):
        stop.set()

    if threading.current_thread() is threading.main_thread():
        try:
            signal.signal(signal.SIGTERM, request_stop)
            signal.signal(signal.SIGINT, request_stop)
        except (ValueError, OSError):
            pass
    print("[agent] 节点 %s -> %s，每 %d 秒上报一次" % (args.id, hub, interval), flush=True)
    exit_code = 0
    first = True
    while not stop.is_set():
        started = time.monotonic()
        try:
            payload = build_payload(config, collector.sample())
            status, result = post_sample(hub, token, payload)
            events = list(result.get("fired") or []) + list(result.get("resolved") or [])
            if events:
                summary = "，".join("%s:%s%s" % (item.get("node_id", args.id), item.get("rule"), "触发" if "severity" in item else "恢复") for item in events)
                print("[agent] 告警变化 %s" % summary, flush=True)
            elif first:
                print("[agent] 首次上报成功（HTTP %s）" % status, flush=True)
            exit_code = 0
            first = False
        except Exception as exc:
            print("[agent] 上报失败：%s" % exc, file=sys.stderr, flush=True)
            exit_code = 1
        if args.once:
            break
        elapsed = time.monotonic() - started
        stop.wait(max(0.5, interval - elapsed))
    return exit_code
