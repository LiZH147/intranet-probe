"""Canonical dcnX inventory and fleet config loading."""

import json
from pathlib import Path

from .util import clean_node_meta, node_sort_key, valid_node_id


# Canonical inventory: node id == display name == SSH/DC naming.
FLEET_NODE_SPECS = (
    {"id": "dcn1", "name": "dcn1", "group": "校园直连", "campus_host": "192.0.2.11", "campus_port": 22,
     "intranet": "198.51.100.11/24", "ssh_user": "probe"},
    {"id": "dcn2", "name": "dcn2", "group": "校园直连", "campus_host": "192.0.2.12", "campus_port": 22,
     "intranet": "198.51.100.12/24", "ssh_user": "probe"},
    {"id": "dcn3", "name": "dcn3", "group": "校园直连", "campus_host": "192.0.2.13", "campus_port": 22,
     "intranet": "198.51.100.13/24", "ssh_user": "probe"},
    {"id": "dcn5", "name": "dcn5", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10105,
     "intranet": "198.51.100.21/24", "ssh_user": "probe"},
    {"id": "dcn6", "name": "dcn6", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10106,
     "intranet": "198.51.100.22/24", "ssh_user": "probe"},
    {"id": "dcn7", "name": "dcn7", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10107,
     "intranet": "198.51.100.23/24", "ssh_user": "probe"},
    {"id": "dcn8", "name": "dcn8", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10108,
     "intranet": "198.51.100.24/24", "ssh_user": "probe"},
    {"id": "dcn9", "name": "dcn9", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10109,
     "intranet": "198.51.100.25/24", "ssh_user": "probe"},
    {"id": "dcn10", "name": "dcn10", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10110,
     "intranet": "198.51.100.26/24", "ssh_user": "probe"},
    {"id": "dcn11", "name": "dcn11", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10111,
     "intranet": "198.51.100.27/24", "ssh_user": "probe"},
    {"id": "dcn12", "name": "dcn12", "group": "端口映射", "campus_host": "192.0.2.20", "campus_port": 10112,
     "intranet": "198.51.100.28/24", "ssh_user": "probe"},
    {"id": "serv00", "name": "serv00", "group": "外部服务器", "campus_host": "node.example.com", "campus_port": 22,
     "intranet": "node.example.com", "ssh_user": "probe"},
)

# Only used to migrate old databases/configs and to reject legacy agent IDs.
LEGACY_NODE_IDS = {
    "campus-29": "dcn1",
    "campus-35": "dcn2",
    "campus-36": "dcn3",
    "rack-21": "dcn5",
    "rack-22": "dcn6",
    "rack-23": "dcn7",
    "rack-24": "dcn8",
    "rack-25": "dcn9",
    "rack-26": "dcn10",
    "rack-27": "dcn11",
    "rack-28": "dcn12",
}


def canonical_node_id(node_id):
    return LEGACY_NODE_IDS.get(node_id, node_id)


def default_fleet():
    """Return the canonical dcnX inventory as a plain dictionary."""
    return {
        "description": "校园网入口与机房内网地址映射；campus_port 按 SSH 端口理解，可按实际服务修改。",
        "defaults": {
            "ssh_user": "root",
            "ssh_key": "~/.ssh/qingxun_probe_ed25519",
            "interval": 60,
            "connect_timeout": 5,
        },
        "nodes": [dict(spec) for spec in FLEET_NODE_SPECS],
    }


def normalize_fleet_nodes(items):
    """Validate/normalize a list of fleet nodes (used by config files and the UI)."""
    if not isinstance(items, list):
        raise ValueError("nodes 必须是数组")
    nodes = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("nodes 中每一项必须是对象")
        requested_id = item.get("id")
        if not valid_node_id(requested_id):
            raise ValueError("非法节点 ID: %r" % (requested_id,))
        node_id = canonical_node_id(requested_id)
        if node_id in seen:
            raise ValueError("节点 ID 重复: " + node_id)
        seen.add(node_id)
        normalized = dict(item)
        normalized["id"] = node_id
        meta = clean_node_meta(normalized, fallback_id=node_id)
        meta["intranet"] = meta["intranet_ip"]
        meta["ssh_user"] = str(item.get("ssh_user") or "").strip()
        meta["ssh_key"] = str(item.get("ssh_key") or "").strip()
        nodes.append(meta)
    nodes.sort(key=lambda node: node_sort_key(node["id"]))
    return nodes


def load_fleet(path):
    """Validate and normalize a fleet JSON file (Python 3.8 compatible)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list):
        raise ValueError("fleet 配置需要一个 nodes 数组")
    nodes = normalize_fleet_nodes(raw["nodes"])
    defaults = raw.get("defaults") if isinstance(raw.get("defaults"), dict) else {}
    try:
        interval = int(defaults.get("interval") or 60)
    except (TypeError, ValueError):
        interval = 60
    try:
        connect_timeout = int(defaults.get("connect_timeout") or 5)
    except (TypeError, ValueError):
        connect_timeout = 5
    strict_host_key = str(defaults.get("strict_host_key") or "accept-new").strip().lower()
    if strict_host_key not in ("yes", "accept-new"):
        raise ValueError("defaults.strict_host_key 仅支持 yes 或 accept-new")
    return {
        "description": str(raw.get("description") or ""),
        "defaults": {
            "ssh_user": str(defaults.get("ssh_user") or "root"),
            "ssh_key": str(defaults.get("ssh_key") or "~/.ssh/id_ed25519"),
            "interval": max(5, interval),
            "connect_timeout": max(2, connect_timeout),
            "strict_host_key": strict_host_key,
            "known_hosts": str(defaults.get("known_hosts") or "").strip(),
        },
        "nodes": nodes,
    }
