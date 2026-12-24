"""Deterministic demo fleet: eleven nodes, seven days of history, live drift."""

import hashlib
import math
import os
import signal
import sys
import threading
import time

from . import __version__
from .alerts import merge_thresholds
from .fleet import default_fleet
from .hub import HubApp, MaintenanceThread, create_server
from .storage import Store
from .util import compact_json, now_ts


GIB = 1024 ** 3
XEON_A = "Intel(R) Xeon(R) Silver 4210R CPU @ 2.40GHz"
XEON_B = "Intel(R) Xeon(R) Gold 6248 CPU @ 2.50GHz"
XEON_C = "Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz"

DEMO_PROFILES = {
    "dcn1": dict(cores=8, mem_gb=32, base_cpu=24.0, cpu_amp=(5.0, 2.2, 1.0), base_mem=47.0, mem_amp=1.2,
                      root_pct=34.0, data_pct=41.0, rx=1_800_000, tx=650_000, rd=220_000, wr=900_000,
                      cpu_model=XEON_A, kernel="5.4.0-170-generic", uptime_days=87, procs=178, nic="eth0", swap=4.0, swap_pct=3.0),
    "dcn2": dict(cores=16, mem_gb=64, base_cpu=36.0, cpu_amp=(7.0, 3.0, 1.5), base_mem=90.4, mem_amp=1.2,
                      root_pct=52.0, data_pct=47.0, rx=2_300_000, tx=800_000, rd=280_000, wr=1_100_000,
                      cpu_model=XEON_B, kernel="5.4.0-196-generic", uptime_days=143, procs=236, nic="ens192", swap=8.0, swap_pct=12.0),
    "dcn3": dict(cores=8, mem_gb=16, base_cpu=17.0, cpu_amp=(4.0, 1.8, 0.8), base_mem=35.0, mem_amp=1.0,
                      root_pct=28.0, data_pct=31.0, rx=950_000, tx=310_000, rd=110_000, wr=460_000,
                      cpu_model=XEON_A, kernel="5.4.0-170-generic", uptime_days=61, procs=154, nic="eth0", swap=2.0, swap_pct=1.0),
    "dcn5": dict(cores=16, mem_gb=64, base_cpu=43.0, cpu_amp=(8.0, 3.5, 1.5), base_mem=61.0, mem_amp=1.5,
                    root_pct=58.0, data_pct=54.0, rx=4_200_000, tx=1_900_000, rd=520_000, wr=2_100_000,
                    cpu_model=XEON_B, kernel="5.4.0-196-generic", uptime_days=212, procs=294, nic="ens192", swap=8.0, swap_pct=7.0),
    "dcn6": dict(cores=8, mem_gb=32, base_cpu=31.0, cpu_amp=(6.0, 2.5, 1.0), base_mem=54.0, mem_amp=1.3,
                    root_pct=46.0, data_pct=51.0, rx=2_700_000, tx=1_050_000, rd=310_000, wr=1_350_000,
                    cpu_model=XEON_A, kernel="5.4.0-170-generic", uptime_days=97, procs=207, nic="ens192", swap=4.0, swap_pct=5.0),
    "dcn7": dict(cores=8, mem_gb=32, base_cpu=96.6, cpu_amp=(0.8, 0.4, 0.2), base_mem=70.0, mem_amp=1.0,
                    root_pct=44.0, data_pct=39.0, rx=3_100_000, tx=1_250_000, rd=380_000, wr=1_600_000,
                    cpu_model=XEON_C, kernel="5.4.0-196-generic", uptime_days=32, procs=219, nic="ens192", swap=4.0, swap_pct=8.0),
    "dcn8": dict(cores=4, mem_gb=16, base_cpu=20.0, cpu_amp=(4.5, 2.0, 0.8), base_mem=41.0, mem_amp=1.0,
                    root_pct=39.0, data_pct=44.0, rx=1_120_000, tx=420_000, rd=150_000, wr=620_000,
                    cpu_model=XEON_C, kernel="5.4.0-170-generic", uptime_days=74, procs=149, nic="eth0", swap=2.0, swap_pct=2.0),
    "dcn9": dict(cores=8, mem_gb=32, base_cpu=54.0, cpu_amp=(8.0, 3.0, 1.2), base_mem=64.0, mem_amp=1.6,
                    root_pct=72.0, data_pct=68.0, rx=3_500_000, tx=1_400_000, rd=420_000, wr=1_800_000,
                    cpu_model=XEON_A, kernel="5.4.0-196-generic", uptime_days=156, procs=244, nic="ens192", swap=4.0, swap_pct=6.0),
    "dcn10": dict(cores=8, mem_gb=32, base_cpu=29.0, cpu_amp=(5.5, 2.0, 1.0), base_mem=50.0, mem_amp=1.2,
                    root_pct=61.0, data_pct=88.4, rx=2_050_000, tx=760_000, rd=300_000, wr=1_250_000,
                    cpu_model=XEON_A, kernel="5.4.0-170-generic", uptime_days=188, procs=223, nic="ens192", swap=4.0, swap_pct=4.0),
    "dcn11": dict(cores=8, mem_gb=16, base_cpu=13.0, cpu_amp=(3.0, 1.3, 0.6), base_mem=22.0, mem_amp=0.8,
                    root_pct=19.0, data_pct=23.0, rx=760_000, tx=240_000, rd=90_000, wr=310_000,
                    cpu_model=XEON_C, kernel="5.4.0-170-generic", uptime_days=48, procs=131, nic="eth0", swap=2.0, swap_pct=1.0),
    "dcn12": dict(cores=8, mem_gb=32, base_cpu=26.0, cpu_amp=(5.0, 2.0, 1.0), base_mem=39.0, mem_amp=1.0,
                    root_pct=37.0, data_pct=42.0, rx=1_500_000, tx=540_000, rd=180_000, wr=720_000,
                    cpu_model=XEON_A, kernel="5.4.0-196-generic", uptime_days=109, procs=186, nic="ens192", swap=4.0, swap_pct=3.0),
}

OFFLINE_NODE = "dcn12"
DEMO_ORIGIN = int(time.time()) - 8 * 86400


def _phase(node_id):
    digest = hashlib.sha256(node_id.encode("utf-8")).digest()
    return (digest[0] / 255.0) * math.pi * 2.0


def _stream(ts, base, period, phase):
    """Cumulative counter and instantaneous byte/s for a smooth traffic wave."""
    amplitude = 0.22
    omega = 2.0 * math.pi / float(period)
    u = max(0.0, float(ts) - DEMO_ORIGIN)
    angle = omega * u + phase
    counter = base * (u - amplitude / omega * (math.cos(angle) - math.cos(phase)))
    rate = base * (1.0 + amplitude * math.sin(angle))
    return max(0, int(counter)), round(max(0.0, rate), 1)


def _values(profile, ts, now, phase):
    wave = lambda period, offset: math.sin(2.0 * math.pi * (ts - now) / float(period) + phase + offset)
    cpu_amp = profile["cpu_amp"]
    cpu = profile["base_cpu"] + cpu_amp[0] * wave(22800, 0.0) + cpu_amp[1] * wave(3900, 0.8) + cpu_amp[2] * wave(420, 1.7)
    cpu = max(1.0, min(99.7, cpu))
    cores = profile["cores"]
    per_core = []
    for index in range(cores):
        value = cpu + 4.2 * math.sin(ts / 710.0 + index * 0.93 + phase) + 1.2 * math.sin(ts / 233.0 + index * 1.9)
        per_core.append(round(max(0.2, min(100.0, value)), 1))
    mem_pct = profile["base_mem"] + profile["mem_amp"] * wave(24600, 0.4) + 0.45 * math.sin(ts / 520.0 + phase)
    mem_pct = max(1.0, min(99.0, mem_pct))
    total_mem = profile["mem_gb"] * GIB
    used_mem = int(total_mem * mem_pct / 100.0)
    swap_total = int(profile["swap"] * GIB)
    swap_pct = max(0.0, profile["swap_pct"] + 0.8 * math.sin(ts / 5100.0 + phase))
    swap_used = int(swap_total * swap_pct / 100.0)
    drift_days = (ts - now) / 86400.0
    root_pct = round(max(1.0, min(99.0, profile["root_pct"] + 0.05 * drift_days + 0.12 * wave(36000, 0.3))), 2)
    data_pct = round(max(1.0, min(99.0, profile["data_pct"] + 0.10 * drift_days + 0.10 * wave(36000, 1.0))), 2)
    load1 = cores * (cpu / 100.0) * (0.93 + 0.04 * wave(900, 0.2))
    load5 = load1 * 0.91 + 0.05
    load15 = load1 * 0.84 + 0.08
    rx_counter, rx_rate = _stream(ts, profile["rx"], 2100 + cores * 37, phase)
    tx_counter, tx_rate = _stream(ts, profile["tx"], 1740 + cores * 29, phase + 0.7)
    rd_counter, rd_rate = _stream(ts, profile["rd"], 3300, phase + 1.1)
    wr_counter, wr_rate = _stream(ts, profile["wr"], 2700, phase + 1.8)
    boot_time = now - profile["uptime_days"] * 86400
    uptime = max(60, int(ts - boot_time))
    return {
        "cpu": round(cpu, 2), "per_core": per_core, "mem_pct": round(mem_pct, 2),
        "used_mem": used_mem, "swap_pct": round(swap_pct, 2), "swap_used": swap_used,
        "root_pct": root_pct, "data_pct": data_pct, "load": [round(load1, 2), round(load5, 2), round(load15, 2)],
        "uptime": uptime, "boot_time": boot_time,
        "counters": {"net_rx_bytes": rx_counter, "net_tx_bytes": tx_counter,
                     "disk_read_bytes": rd_counter, "disk_write_bytes": wr_counter},
        "rates": {"net_rx_bps": rx_rate, "net_tx_bps": tx_rate, "disk_read_bps": rd_rate, "disk_write_bps": wr_rate},
        "swap_total": swap_total, "total_mem": total_mem,
    }


def _meta(node, profile):
    return {
        "id": node["id"], "name": node["name"], "group": node["group"],
        "campus_host": node["campus_host"], "campus_port": node["campus_port"],
        "intranet_ip": node["intranet"], "hostname": "srv-" + node["id"],
        "os": "Ubuntu 20.04.6 LTS", "kernel": profile["kernel"], "arch": "x86_64",
        "cpu_model": profile["cpu_model"], "agent_version": __version__,
    }


def _filesystems(profile, values):
    root_total = 120 * GIB
    data_total = 500 * GIB
    def entry(mount, device, total, pct):
        used = int(total * pct / 100.0)
        return {"device": device, "mount": mount, "fstype": "ext4", "total_bytes": total,
                "used_bytes": used, "available_bytes": max(0, total - used), "pct": round(pct, 2)}
    return [
        entry("/", "/dev/mapper/ubuntu--vg-ubuntu--lv", root_total, values["root_pct"]),
        entry("/data", "/dev/sdb1", data_total, values["data_pct"]),
    ]


def _top_processes(profile, node_id, cpu):
    templates = [
        ("python3", 420, 16.0), ("nginx", 92, 0.6), ("mysqld", 1180, 3.4),
        ("node", 310, 2.1), ("sshd", 14, 0.0), ("systemd-journald", 48, 0.2),
        ("redis-server", 76, 0.5), ("containerd", 116, 0.4),
    ]
    digest = hashlib.sha256(node_id.encode("utf-8")).digest()
    rss_scale = (profile["mem_gb"] / 32.0) ** 0.35
    rows = []
    for index, (name, rss_mb, cpu_base) in enumerate(templates):
        jitter = 0.86 + digest[index] / 255.0 * 0.28
        rows.append({
            "pid": 700 + digest[index] * 5 + index * 17,
            "name": name,
            "rss_bytes": int(rss_mb * 1024 * 1024 * rss_scale * jitter),
            "cpu_pct": round(min(240.0, cpu_base * (0.6 + cpu / 90.0) + (digest[index + 8] % 15) / 10.0), 1),
        })
    rows.sort(key=lambda item: item["rss_bytes"], reverse=True)
    return rows[:6]


def build_demo_sample(node, profile, ts, now, detailed=True):
    values = _values(profile, ts, now, _phase(node["id"]))
    filesystems = _filesystems(profile, values) if detailed else []
    disk_pct = max(f["pct"] for f in filesystems) if filesystems else max(values["root_pct"], values["data_pct"])
    disk_mount = "/data" if values["data_pct"] >= values["root_pct"] else "/" if detailed else ("/data" if values["data_pct"] >= values["root_pct"] else "/")
    processes = {"total": profile["procs"] + int(3 * math.sin(ts / 190.0 + _phase(node["id"]))), "top": _top_processes(profile, node["id"], values["cpu"])} if detailed else {"total": profile["procs"], "top": []}
    network = [{"name": profile["nic"], "rx_bytes": values["counters"]["net_rx_bytes"], "tx_bytes": values["counters"]["net_tx_bytes"]}] if detailed else []
    return {
        "meta": _meta(node, profile),
        "cpu": {"pct": values["cpu"], "per_core": values["per_core"], "cores": profile["cores"]},
        "memory": {"total_bytes": values["total_mem"], "used_bytes": values["used_mem"],
                   "available_bytes": max(0, values["total_mem"] - values["used_mem"]), "pct": values["mem_pct"],
                   "swap_total_bytes": values["swap_total"], "swap_used_bytes": values["swap_used"], "swap_pct": values["swap_pct"]},
        "load": values["load"], "uptime_sec": values["uptime"],
        "filesystems": filesystems, "disk_pct": round(disk_pct, 2), "disk_mount": disk_mount,
        "processes": processes, "network": network, "counters": values["counters"],
        "collected_at": int(ts),
    }


def _seed_row(node, profile, ts, now):
    values = _values(profile, ts, now, _phase(node["id"]))
    disk_pct = max(values["root_pct"], values["data_pct"])
    return {
        "node_id": node["id"], "ts": int(ts), "cpu_pct": values["cpu"], "mem_pct": values["mem_pct"],
        "swap_pct": values["swap_pct"], "disk_pct": disk_pct, "load1": values["load"][0],
        "load5": values["load"][1], "load15": values["load"][2], "net_rx_bps": values["rates"]["net_rx_bps"],
        "net_tx_bps": values["rates"]["net_tx_bps"], "disk_read_bps": values["rates"]["disk_read_bps"],
        "disk_write_bps": values["rates"]["disk_write_bps"], "uptime_sec": values["uptime"],
        "proc_count": profile["procs"], "detail_json": "{}", "counters_json": compact_json(values["counters"]),
    }


class DemoSimulator(threading.Thread):
    def __init__(self, app, nodes, profiles, interval=60.0, log=None):
        threading.Thread.__init__(self, name="qingxun-demo-sim")
        self.daemon = True
        self.app = app
        self.nodes = nodes
        self.profiles = profiles
        self.interval = interval
        self.stop_event = threading.Event()
        self.log = log or (lambda message: None)

    def run(self):
        while not self.stop_event.wait(self.interval):
            now = now_ts()
            for node in self.nodes:
                if node["id"] == OFFLINE_NODE:
                    continue
                try:
                    profile = self.profiles[node["id"]]
                    sample = build_demo_sample(node, profile, now, now)
                    self.app.store.ingest(_meta(node, profile), sample, thresholds=self.app.thresholds, now=now, source="demo")
                except Exception as exc:
                    self.log("[demo] 模拟采样失败 %s: %s" % (node["id"], exc))

    def stop(self):
        self.stop_event.set()


def run_demo(args):
    path = os.path.abspath(args.db or os.path.join(".data", "demo.db"))
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    for suffix in ("", "-wal", "-shm"):
        try:
            if os.path.isfile(path + suffix):
                os.remove(path + suffix)
        except OSError as exc:
            sys.stderr.write("无法重置演示数据库 %s: %s\n" % (path + suffix, exc))
            return 2
    store = Store(path)
    thresholds = merge_thresholds()
    fleet = default_fleet()
    # Demo models the 11 Linux dcn hosts only; external nodes such as serv00 are real inventory entries.
    fleet["nodes"] = [node for node in fleet["nodes"] if node["id"] in DEMO_PROFILES]
    now = now_ts()
    start = now - 7 * 86400
    for node in fleet["nodes"]:
        profile = DEMO_PROFILES[node["id"]]
        store.register_node(_meta(node, profile), source="demo", now=start, first_seen=start, last_seen=None)
    rows = []
    offline_last = now - 10 * 60
    for node in fleet["nodes"]:
        profile = DEMO_PROFILES[node["id"]]
        end = offline_last if node["id"] == OFFLINE_NODE else now - 20
        ts = start
        while ts < now - 86400:
            if ts <= end:
                rows.append(_seed_row(node, profile, ts, now))
            ts += 300
        ts = now - 86400
        while ts <= end:
            rows.append(_seed_row(node, profile, ts, now))
            ts += 60
    store.seed_samples(rows)
    store.seed_resolved_alert(
        "dcn3", "cpu", "warning", "CPU 使用率偏高", 87.6, 85.0,
        now - 5 * 3600 - 600, now - 4 * 3600 - 1200,
    )
    store.seed_resolved_alert(
        "dcn9", "memory", "warning", "内存使用率偏高", 88.9, 85.0,
        now - 2 * 86400 - 3600, now - 2 * 86400 + 1500,
    )
    for node in fleet["nodes"]:
        profile = DEMO_PROFILES[node["id"]]
        meta = _meta(node, profile)
        if node["id"] == OFFLINE_NODE:
            store.set_node_last_seen(node["id"], offline_last)
        else:
            sample = build_demo_sample(node, profile, now, now)
            store.ingest(meta, sample, thresholds=thresholds, now=now, source="demo")
    app = HubApp(store, secret="", thresholds=thresholds, fleet=fleet, mode="demo",
                 web_dir=args.web_dir if hasattr(args, "web_dir") else None, verbose=args.verbose)
    app.store.refresh_offline_alerts(now=now, thresholds=thresholds)
    server = create_server(app, args.host, args.port)
    maintenance = MaintenanceThread(app, interval=2.0, sample_days=7, alert_days=30)
    simulator = DemoSimulator(app, fleet["nodes"], DEMO_PROFILES, interval=60.0, log=app.log)
    maintenance.start()
    simulator.start()
    print("轻巡 · Intranet Probe v%s（演示模式）" % __version__, flush=True)
    print("面板地址: http://%s:%d" % (args.host, args.port), flush=True)
    print("演示数据库: %s（启动时重置，写入 %d 条历史样本）" % (path, len(rows)), flush=True)
    stop_signal = {"raised": False}
    def on_signal(signum, frame):
        stop_signal["raised"] = True
        raise KeyboardInterrupt()
    if threading.current_thread() is threading.main_thread():
        try:
            signal.signal(signal.SIGTERM, on_signal)
            signal.signal(signal.SIGINT, on_signal)
        except (ValueError, OSError):
            pass
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        simulator.stop()
        maintenance.stop()
        server.server_close()
        store.close()
    return 0
