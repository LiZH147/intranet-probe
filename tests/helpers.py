"""Shared fixtures for the standard-library test suite."""

import os
import uuid

GIB = 1024 ** 3


def make_tempdir(prefix="qx-test-"):
    """Keep test temp files inside the workspace and inherit its ACLs."""
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".test-tmp")
    if not os.path.isdir(base):
        os.makedirs(base)
    path = os.path.join(base, prefix + uuid.uuid4().hex[:12])
    os.makedirs(path)
    return path


def make_sample(cpu=20.0, mem=40.0, disk=50.0, load=(0.5, 0.4, 0.3), cores=4,
                counters=None, uptime=3600, filesystems=None, top=None):
    counters = counters or {"net_rx_bytes": 1000, "net_tx_bytes": 2000,
                            "disk_read_bytes": 3000, "disk_write_bytes": 4000}
    total = 8 * GIB
    used = int(total * mem / 100.0)
    if filesystems is None:
        filesystems = [{"device": "/dev/sda1", "mount": "/", "fstype": "ext4",
                        "total_bytes": 100 * GIB, "used_bytes": int(100 * GIB * disk / 100.0),
                        "available_bytes": int(100 * GIB * (100.0 - disk) / 100.0), "pct": disk}]
    per_core = [round(cpu + ((i % 3) - 1) * 2.0, 1) for i in range(cores)]
    return {
        "meta": {"hostname": "test-host", "os": "Ubuntu 20.04.6 LTS", "kernel": "5.4.0-test",
                 "arch": "x86_64", "cpu_model": "Test CPU", "cores": cores, "agent_version": "0.1.0"},
        "cpu": {"pct": cpu, "per_core": per_core, "cores": cores},
        "memory": {"total_bytes": total, "used_bytes": used, "available_bytes": total - used,
                   "pct": mem, "swap_total_bytes": 2 * GIB, "swap_used_bytes": GIB // 4, "swap_pct": 12.5},
        "load": list(load), "uptime_sec": uptime, "filesystems": filesystems,
        "disk_pct": max(f["pct"] for f in filesystems), "disk_mount": "/",
        "processes": {"total": 120, "top": top or [{"pid": 42, "name": "python3", "rss_bytes": 123 * 1024 * 1024, "cpu_pct": 3.2}]},
        "network": [{"name": "eth0", "rx_bytes": counters["net_rx_bytes"], "tx_bytes": counters["net_tx_bytes"]}],
        "counters": dict(counters), "collected_at": 1700000000,
    }


def make_meta(node_id="node-1", **overrides):
    meta = {"id": node_id, "name": "测试节点 " + node_id, "group": "测试组",
            "campus_host": "192.0.2.11", "campus_port": 22, "intranet_ip": "198.51.100.11/24"}
    meta.update(overrides)
    return meta
