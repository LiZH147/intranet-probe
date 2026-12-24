"""Small shared helpers that stay compatible with Python 3.8."""

import hashlib
import hmac
import json
import re
import time


NODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$")
RANGE_SECONDS = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800}


def now_ts():
    return int(time.time())


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def derive_agent_token(secret, node_id):
    """Derive one token per node so agents never share a fleet-wide secret."""
    return hmac.new(secret.encode("utf-8"), node_id.encode("utf-8"), hashlib.sha256).hexdigest()


def token_matches(secret, node_id, supplied):
    if not supplied:
        return False
    expected = derive_agent_token(secret, node_id)
    return hmac.compare_digest(expected, str(supplied).strip())


def valid_node_id(node_id):
    return bool(isinstance(node_id, str) and NODE_ID_RE.match(node_id))


def node_sort_key(node_id):
    """Natural ordering: dcn1, dcn2, ..., dcn10, dcn12, then external nodes such as serv00."""
    text = str(node_id or "")
    match = re.match(r"^dcn(\d+)$", text, re.IGNORECASE)
    if match:
        return (0, int(match.group(1)), text.casefold())
    return (1, text.casefold(), text)


def clean_text(value, limit=160, default=""):
    if value is None:
        return default
    if not isinstance(value, (str, int, float)):
        return default
    text = str(value).replace("\x00", "").strip()
    return text[:limit]


def clean_node_meta(raw, fallback_id=None):
    """Normalize untrusted agent metadata before it is stored or displayed."""
    if not isinstance(raw, dict):
        raw = {}
    node_id = clean_text(raw.get("id") or fallback_id, 48)
    if not valid_node_id(node_id):
        raise ValueError("节点 ID 只能包含字母、数字、点、下划线和连字符，长度 1–48")
    try:
        port = int(raw.get("campus_port") or raw.get("ssh_port") or 22)
    except (TypeError, ValueError):
        port = 22
    if port < 1 or port > 65535:
        port = 22
    return {
        "id": node_id,
        "name": clean_text(raw.get("name") or node_id, 80),
        "group": clean_text(raw.get("group") or raw.get("group_name") or "未分组", 40),
        "campus_host": clean_text(raw.get("campus_host") or "", 120),
        "campus_port": port,
        "intranet_ip": clean_text(raw.get("intranet_ip") or raw.get("intranet") or "", 80),
        "os": clean_text(raw.get("os") or "", 120),
        "kernel": clean_text(raw.get("kernel") or "", 120),
        "arch": clean_text(raw.get("arch") or "", 40),
        "cpu_model": clean_text(raw.get("cpu_model") or "", 160),
        "agent_version": clean_text(raw.get("agent_version") or "", 32),
        "hostname": clean_text(raw.get("hostname") or "", 80),
    }


def parse_range(value, default="1h"):
    key = value if value in RANGE_SECONDS else default
    if key not in RANGE_SECONDS:
        key = "1h"
    return key, RANGE_SECONDS[key]


def to_float(value, default=0.0, minimum=None, maximum=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def endpoint_for(campus_host, campus_port):
    host = clean_text(campus_host, 120)
    if not host:
        return "未配置入口"
    try:
        port = int(campus_port)
    except (TypeError, ValueError):
        port = 22
    return "%s:%d" % (host, port) if port != 22 else host
