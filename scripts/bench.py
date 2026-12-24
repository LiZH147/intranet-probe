"""Latency benchmark for the read API: builds a realistic 7-day store and times calls."""

import argparse
import json
import os
import shutil
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from probe_app.alerts import merge_thresholds
from probe_app.demo import DEMO_PROFILES, _meta, _seed_row
from probe_app.fleet import default_fleet
from probe_app.storage import Store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RANGES = ("1h", "6h", "24h", "7d")


def build_store(path, days=7, interval=60):
    """Seed the requested number of days of samples for every node."""
    store = Store(path)
    fleet = default_fleet()
    now = int(time.time())
    start = now - days * 86400
    rows = []
    for node in fleet["nodes"]:
        profile = DEMO_PROFILES[node["id"]]
        store.register_node(_meta(node, profile), source="ssh", now=start, first_seen=start)
        ts = start
        while ts < now:
            rows.append(_seed_row(node, profile, ts, now))
            ts += interval
    store.seed_samples(rows)
    first = fleet["nodes"][0]
    sample = {
        "cpu": {"pct": 12.0, "cores": 8},
        "memory": {"pct": 30.0, "swap_pct": 2.0},
        "disk_pct": 40.0,
        "load": [0.5, 0.4, 0.3],
        "uptime_sec": 3600,
        "processes": {"total": 100, "top": []},
        "filesystems": [],
        "network": [],
        "counters": {},
        "collected_at": now,
    }
    store.ingest(_meta(first, DEMO_PROFILES[first["id"]]), sample,
                 thresholds=merge_thresholds(), now=now, source="ssh")
    return store, len(rows)


def timed(fn, repeats=5):
    values = []
    for _ in range(repeats):
        begin = time.perf_counter()
        fn()
        values.append((time.perf_counter() - begin) * 1000.0)
    return {"median": round(statistics.median(values), 2),
            "min": round(min(values), 2), "max": round(max(values), 2)}



def main():
    parser = argparse.ArgumentParser(description="轻巡读接口基准测试")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--workdir", default=os.path.join(ROOT, ".build", "bench"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--label", default="")
    args = parser.parse_args()

    if os.path.isdir(args.workdir):
        shutil.rmtree(args.workdir, ignore_errors=True)
    os.makedirs(args.workdir)
    path = os.path.join(args.workdir, "bench.db")

    store, seeded = build_store(path, args.days, args.interval)
    thresholds = merge_thresholds()
    results = {}
    for range_key in RANGES:
        results["overview:" + range_key] = timed(
            lambda key=range_key: store.overview(thresholds=thresholds, range_key=key), args.repeats)
    for range_key in ("1h", "7d"):
        results["detail:" + range_key] = timed(
            lambda key=range_key: store.node_detail("dcn12", thresholds=thresholds, range_key=key), args.repeats)
    results["alerts:all"] = timed(lambda: store.list_alerts(status="all", thresholds=thresholds), args.repeats)
    results["nav_counts"] = timed(lambda: store.nav_counts(thresholds=thresholds), args.repeats)
    meta = store.health()
    store.close()

    payload = {
        "label": args.label,
        "seeded_rows": seeded,
        "samples_in_db": meta["samples"],
        "nodes": meta["nodes"],
        "days": args.days,
        "interval_sec": args.interval,
        "db_bytes": os.path.getsize(path),
        "timings_ms": results,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("数据规模: %d 节点 / %d 样本 / %d 天 / %d 秒间隔 / %.1f MB" % (
            payload["nodes"], payload["samples_in_db"], args.days, args.interval, payload["db_bytes"] / 1048576.0))
        for key, value in results.items():
            print("  %-16s 中位 %7.2f ms  (min %6.2f, max %6.2f)" % (key, value["median"], value["min"], value["max"]))
    shutil.rmtree(args.workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

