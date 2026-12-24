"""Linux /proc collector, written with the standard library only.

This module is self-contained so the hub can pipe its source to a remote
Ubuntu host over SSH (`python3 -`) without installing anything there.
"""

import json
import os
import platform
import re
import socket
import time


AGENT_VERSION = "0.1.0"

try:
    CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
except (AttributeError, ValueError, OSError):
    CLOCK_TICKS = 100

VIRTUAL_IFACE_PREFIXES = (
    "lo", "docker", "veth", "br-", "virbr", "tun", "tap", "wg",
    "cni", "flannel", "kube-", "calico", "podman", "dummy",
)

PSEUDO_BLOCK_PREFIXES = ("loop", "ram", "zram", "fd", "sr")

REAL_FS_TYPES = {
    "ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "f2fs", "jfs",
    "reiserfs", "vfat", "ntfs", "ntfs3", "exfat", "overlay",
}


def _read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except (OSError, IOError):
        return default


def _round(value, digits=2):
    return round(float(value), digits)


def _clamp_pct(value):
    return max(0.0, min(100.0, float(value)))


def parse_cpu_stat(text):
    """Parse aggregate and per-core CPU tick counters from /proc/stat."""
    result = {}
    for line in text.splitlines():
        if not line.startswith("cpu"):
            continue
        parts = line.split()
        name = parts[0]
        if name != "cpu" and not name[3:].isdigit():
            continue
        try:
            values = [int(item) for item in parts[1:9]]
        except ValueError:
            continue
        while len(values) < 8:
            values.append(0)
        # user, nice, system, idle, iowait, irq, softirq, steal
        # guest time is already included in user/nice, so do not add it again.
        result[name] = {"total": sum(values), "idle": values[3] + values[4]}
    return result


def cpu_usage(previous, current):
    if not previous or not current:
        return 0.0
    total_delta = current["total"] - previous["total"]
    idle_delta = current["idle"] - previous["idle"]
    if total_delta <= 0:
        return 0.0
    return _clamp_pct(100.0 * (total_delta - idle_delta) / float(total_delta))


def parse_meminfo(text):
    info = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if not parts:
            continue
        try:
            info[key] = int(parts[0]) * 1024
        except ValueError:
            continue
    total = info.get("MemTotal", 0)
    available = info.get("MemAvailable")
    if available is None:
        available = (info.get("MemFree", 0) + info.get("Buffers", 0) +
                     info.get("Cached", 0) + info.get("SReclaimable", 0) -
                     info.get("Shmem", 0))
    available = max(0, min(total, available)) if total else 0
    used = max(0, total - available)
    swap_total = info.get("SwapTotal", 0)
    swap_free = info.get("SwapFree", 0)
    swap_used = max(0, swap_total - swap_free)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": used,
        "pct": _round(used * 100.0 / total) if total else 0.0,
        "swap_total_bytes": swap_total,
        "swap_used_bytes": swap_used,
        "swap_pct": _round(swap_used * 100.0 / swap_total) if swap_total else 0.0,
    }


def parse_loadavg(text):
    parts = text.split()
    values = []
    for item in parts[:3]:
        try:
            values.append(float(item))
        except ValueError:
            values.append(0.0)
    while len(values) < 3:
        values.append(0.0)
    return values


def parse_uptime(text):
    parts = text.split()
    try:
        return float(parts[0])
    except (ValueError, IndexError):
        return 0.0


def parse_net_dev(text):
    rows = []
    for line in text.splitlines()[2:]:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        name = name.strip()
        fields = rest.split()
        if not name or len(fields) < 16:
            continue
        try:
            rows.append({
                "name": name,
                "rx_bytes": int(fields[0]),
                "tx_bytes": int(fields[8]),
            })
        except ValueError:
            continue
    return rows


def is_virtual_interface(name):
    return any(name == prefix or name.startswith(prefix) for prefix in VIRTUAL_IFACE_PREFIXES)


def aggregate_network(interfaces):
    eligible = [item for item in interfaces if not is_virtual_interface(item["name"])]
    if not eligible:
        eligible = interfaces
    return {
        "rx_bytes": sum(item["rx_bytes"] for item in eligible),
        "tx_bytes": sum(item["tx_bytes"] for item in eligible),
    }


def parse_diskstats(text, allowed_devices=None):
    result = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 14:
            continue
        name = parts[2]
        if name.startswith(PSEUDO_BLOCK_PREFIXES):
            continue
        if allowed_devices is not None and name not in allowed_devices:
            continue
        try:
            result[name] = {
                "read_bytes": int(parts[5]) * 512,
                "write_bytes": int(parts[9]) * 512,
            }
        except ValueError:
            continue
    return result


def whole_block_devices(sys_root):
    block_dir = os.path.join(sys_root, "block")
    try:
        names = os.listdir(block_dir)
    except OSError:
        return None
    devices = set(name for name in names if not name.startswith(PSEUDO_BLOCK_PREFIXES))
    return devices or None


def _unescape_mount(value):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), value)


def parse_mounts(text):
    rows = []
    seen_mounts = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mount, fstype = parts[0], _unescape_mount(parts[1]), parts[2]
        if fstype not in REAL_FS_TYPES or mount in seen_mounts:
            continue
        seen_mounts.add(mount)
        rows.append({"device": device, "mount": mount, "fstype": fstype})
    return rows


def _default_fs_probe(mount):
    stats = os.statvfs(mount)
    total = stats.f_blocks * stats.f_frsize
    used = (stats.f_blocks - stats.f_bfree) * stats.f_frsize
    available = stats.f_bavail * stats.f_frsize
    return total, used, available


def collect_filesystems(mounts, fs_probe=None):
    probe = fs_probe or _default_fs_probe
    rows = []
    for entry in mounts:
        try:
            total, used, available = probe(entry["mount"])
        except (OSError, IOError, ValueError):
            continue
        total = int(total)
        used = max(0, int(used))
        available = max(0, int(available))
        if total <= 0:
            continue
        denominator = used + available
        pct = (used * 100.0 / denominator) if denominator > 0 else 0.0
        rows.append({
            "device": entry["device"],
            "mount": entry["mount"],
            "fstype": entry["fstype"],
            "total_bytes": total,
            "used_bytes": used,
            "available_bytes": available,
            "pct": _round(_clamp_pct(pct)),
        })
    rows.sort(key=lambda item: (item["mount"] != "/", item["mount"]))
    return rows


def read_processes(proc_root):
    """Return process count and the eight largest RSS processes."""
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return 0, []
    page_size = getattr(os, "sysconf", lambda name: 4096)("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    if not isinstance(page_size, int) or page_size <= 0:
        page_size = 4096
    total = 0
    rows = []
    for entry in entries:
        if not entry.isdigit():
            continue
        total += 1
        text = _read_text(os.path.join(proc_root, entry, "stat"))
        if not text:
            continue
        match = re.match(r"^(\d+) \((.*)\) (\S.*)$", text)
        if not match:
            continue
        rest = match.group(3).split()
        if len(rest) < 22:
            continue
        try:
            ticks = int(rest[11]) + int(rest[12])
            rss_pages = int(rest[21])
        except ValueError:
            continue
        if rss_pages <= 0:
            continue
        rows.append({
            "pid": int(entry),
            "name": match.group(2)[:64],
            "ticks": ticks,
            "rss_bytes": rss_pages * page_size,
        })
    rows.sort(key=lambda item: item["rss_bytes"], reverse=True)
    return total, rows[:8]


def parse_os_release(text):
    data = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip(chr(34)).strip(chr(39))
    return data


def read_cpu_model(text):
    for line in text.splitlines():
        if line.lower().startswith("model name"):
            _, value = line.split(":", 1)
            return value.strip()[:160]
    return ""


def read_snapshot(proc_root="/proc", sys_root="/sys", etc_root="/etc", fs_probe=None, collect_processes=True):
    """Read one instant of counters and gauges from a Linux-like file tree."""
    cpu = parse_cpu_stat(_read_text(os.path.join(proc_root, "stat")))
    memory = parse_meminfo(_read_text(os.path.join(proc_root, "meminfo")))
    load = parse_loadavg(_read_text(os.path.join(proc_root, "loadavg")))
    uptime = parse_uptime(_read_text(os.path.join(proc_root, "uptime")))
    network = [item for item in parse_net_dev(_read_text(os.path.join(proc_root, "net", "dev"))) if item["name"] != "lo"]
    disk_all = parse_diskstats(_read_text(os.path.join(proc_root, "diskstats")), whole_block_devices(sys_root))
    disk_totals = {
        "read_bytes": sum(item["read_bytes"] for item in disk_all.values()),
        "write_bytes": sum(item["write_bytes"] for item in disk_all.values()),
    }
    filesystems = []
    if fs_probe is not None or os.path.isdir(proc_root):
        mounts = parse_mounts(_read_text(os.path.join(proc_root, "mounts")))
        filesystems = collect_filesystems(mounts, fs_probe)
    proc_total, proc_top = (0, [])
    if collect_processes:
        proc_total, proc_top = read_processes(proc_root)
    os_release = parse_os_release(_read_text(os.path.join(etc_root, "os-release")))
    os_name = os_release.get("PRETTY_NAME") or os_release.get("NAME") or "Linux"
    cpuinfo = _read_text(os.path.join(proc_root, "cpuinfo"))
    per_core_names = sorted(
        (name for name in cpu if name != "cpu"),
        key=lambda name: int(name[3:]) if name[3:].isdigit() else 0,
    )
    meta = {
        "hostname": socket.gethostname()[:80],
        "os": os_name[:120],
        "kernel": platform.release()[:120],
        "arch": platform.machine()[:40],
        "cpu_model": read_cpu_model(cpuinfo),
        "cores": len(per_core_names) or (os.cpu_count() or 1),
        "agent_version": AGENT_VERSION,
    }
    return {
        "ts": time.monotonic(),
        "cpu": cpu,
        "per_core_names": per_core_names,
        "memory": memory,
        "load": load,
        "uptime": uptime,
        "network": network,
        "disk_totals": disk_totals,
        "filesystems": filesystems,
        "process_total": proc_total,
        "process_top": proc_top,
        "meta": meta,
    }


def build_sample(previous, current):
    """Turn two raw snapshots into one JSON-friendly sample for the hub."""
    dt = max(0.0, current["ts"] - previous["ts"]) if previous else 0.0
    cpu_prev = (previous or {}).get("cpu") or {}
    cpu_cur = current.get("cpu") or {}
    per_core = []
    for name in current.get("per_core_names", []):
        per_core.append(_round(cpu_usage(cpu_prev.get(name), cpu_cur.get(name))))
    overall_cpu = cpu_usage(cpu_prev.get("cpu"), cpu_cur.get("cpu"))
    prev_procs = {}
    if previous:
        prev_procs = dict((item["pid"], item["ticks"]) for item in previous.get("process_top", []))
    top = []
    for item in current.get("process_top", []):
        proc_cpu = 0.0
        if previous and dt > 0 and item["pid"] in prev_procs:
            delta = item["ticks"] - prev_procs[item["pid"]]
            if delta > 0:
                proc_cpu = _clamp_pct(delta * 100.0 / (CLOCK_TICKS * dt))
        top.append({
            "pid": item["pid"],
            "name": item["name"],
            "rss_bytes": item["rss_bytes"],
            "cpu_pct": _round(proc_cpu, 1),
        })
    filesystems = current.get("filesystems", [])
    disk_pct = max([entry["pct"] for entry in filesystems] or [0.0])
    peak_mount = ""
    for entry in filesystems:
        if entry["pct"] == disk_pct:
            peak_mount = entry["mount"]
            break
    memory = current.get("memory") or {}
    net_totals = aggregate_network(current.get("network", []))
    disk_totals = current.get("disk_totals") or {"read_bytes": 0, "write_bytes": 0}
    return {
        "meta": current.get("meta", {}),
        "cpu": {
            "pct": _round(overall_cpu),
            "per_core": per_core,
            "cores": int((current.get("meta") or {}).get("cores") or len(per_core) or 1),
        },
        "memory": memory,
        "load": [_round(value, 2) for value in current.get("load", [])],
        "uptime_sec": int(current.get("uptime", 0)),
        "filesystems": filesystems,
        "disk_pct": _round(disk_pct),
        "disk_mount": peak_mount,
        "processes": {
            "total": int(current.get("process_total", 0)),
            "top": top,
        },
        "network": current.get("network", []),
        "counters": {
            "net_rx_bytes": int(net_totals["rx_bytes"]),
            "net_tx_bytes": int(net_totals["tx_bytes"]),
            "disk_read_bytes": int(disk_totals["read_bytes"]),
            "disk_write_bytes": int(disk_totals["write_bytes"]),
        },
    }


def collect_once(wait=0.4, proc_root="/proc", sys_root="/sys", etc_root="/etc", fs_probe=None, collect_processes=True):
    """One-shot collection for debugging and SSH pull mode."""
    first = read_snapshot(proc_root, sys_root, etc_root, fs_probe, collect_processes)
    time.sleep(max(0.05, wait))
    second = read_snapshot(proc_root, sys_root, etc_root, fs_probe, collect_processes)
    sample = build_sample(first, second)
    sample["collected_at"] = int(time.time())
    return sample


class ProbeCollector(object):
    """Stateful collector used by the long-running agent."""

    def __init__(self, proc_root="/proc", sys_root="/sys", etc_root="/etc", fs_probe=None, first_wait=0.35):
        self.proc_root = proc_root
        self.sys_root = sys_root
        self.etc_root = etc_root
        self.fs_probe = fs_probe
        self.first_wait = max(0.05, float(first_wait))
        self.previous = None

    def sample(self):
        current = read_snapshot(self.proc_root, self.sys_root, self.etc_root, self.fs_probe)
        if self.previous is None:
            time.sleep(self.first_wait)
            previous = current
            current = read_snapshot(self.proc_root, self.sys_root, self.etc_root, self.fs_probe)
        else:
            previous = self.previous
            if current["ts"] - previous["ts"] < 0.05:
                time.sleep(0.05)
                current = read_snapshot(self.proc_root, self.sys_root, self.etc_root, self.fs_probe)
        self.previous = current
        sample = build_sample(previous, current)
        sample["collected_at"] = int(time.time())
        return sample


def main():
    print(json.dumps(collect_once(wait=0.55), ensure_ascii=False))


if __name__ == "__main__":
    main()
