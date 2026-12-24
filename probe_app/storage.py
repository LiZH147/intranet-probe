"""SQLite storage and read models for nodes, samples and alert state."""

import json
import math
import os
import sqlite3
import threading

from .alerts import DEFAULT_THRESHOLDS, evaluate_metrics, merge_thresholds, RULE_LABELS, severity_rank
from .auth import hash_password, verify_password
from .fleet import LEGACY_NODE_IDS
from .util import (RANGE_SECONDS, clean_node_meta, clean_text, compact_json, node_sort_key, now_ts,
                   parse_range, to_float)


ROLLUP_SECONDS = 300

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    group_name TEXT NOT NULL DEFAULT '未分组',
    campus_host TEXT NOT NULL DEFAULT '',
    campus_port INTEGER NOT NULL DEFAULT 22,
    intranet_ip TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'push',
    os TEXT NOT NULL DEFAULT '',
    kernel TEXT NOT NULL DEFAULT '',
    arch TEXT NOT NULL DEFAULT '',
    cpu_model TEXT NOT NULL DEFAULT '',
    cores INTEGER NOT NULL DEFAULT 0,
    agent_version TEXT NOT NULL DEFAULT '',
    hostname TEXT NOT NULL DEFAULT '',
    first_seen INTEGER,
    last_seen INTEGER,
    last_error TEXT,
    boot_time INTEGER
);
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL,
    cpu_pct REAL NOT NULL DEFAULT 0,
    mem_pct REAL NOT NULL DEFAULT 0,
    swap_pct REAL NOT NULL DEFAULT 0,
    disk_pct REAL NOT NULL DEFAULT 0,
    load1 REAL NOT NULL DEFAULT 0,
    load5 REAL NOT NULL DEFAULT 0,
    load15 REAL NOT NULL DEFAULT 0,
    net_rx_bps REAL NOT NULL DEFAULT 0,
    net_tx_bps REAL NOT NULL DEFAULT 0,
    disk_read_bps REAL NOT NULL DEFAULT 0,
    disk_write_bps REAL NOT NULL DEFAULT 0,
    uptime_sec INTEGER NOT NULL DEFAULT 0,
    proc_count INTEGER NOT NULL DEFAULT 0,
    detail_json TEXT NOT NULL DEFAULT '{}',
    counters_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_samples_node_ts ON samples(node_id, ts);
CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);
CREATE INDEX IF NOT EXISTS idx_samples_node_id ON samples(node_id, id);
CREATE INDEX IF NOT EXISTS idx_samples_series ON samples(ts, cpu_pct, mem_pct, disk_pct, load1, net_rx_bps, net_tx_bps);
CREATE TABLE IF NOT EXISTS sample_rollup (
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    bucket INTEGER NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,
    cpu_sum REAL NOT NULL DEFAULT 0,
    mem_sum REAL NOT NULL DEFAULT 0,
    disk_sum REAL NOT NULL DEFAULT 0,
    load_sum REAL NOT NULL DEFAULT 0,
    rx_sum REAL NOT NULL DEFAULT 0,
    tx_sum REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (node_id, bucket)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    rule TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    value REAL NOT NULL DEFAULT 0,
    threshold REAL NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT '%',
    started_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    resolved_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_active ON alerts(node_id, rule) WHERE resolved_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_alerts_resolved ON alerts(resolved_at);
CREATE INDEX IF NOT EXISTS idx_rollup_bucket ON sample_rollup(bucket);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    last_login INTEGER
);
"""


def _pct(value):
    return round(max(0.0, min(100.0, to_float(value))), 2)


def _counter(value):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return 0
    return max(0, number)


def _transition(row, node_id, rule, resolved_at=None):
    """Shape one alert transition for logging and notifications."""
    event = {
        "id": row["id"],
        "node_id": node_id,
        "rule": rule,
        "rule_label": RULE_LABELS.get(rule, rule),
        "severity": row["severity"],
        "message": row["message"],
        "value": round(to_float(row["value"]), 2),
        "threshold": round(to_float(row["threshold"]), 2),
        "unit": row["unit"],
        "started_at": row["started_at"],
    }
    if resolved_at is not None:
        event["resolved_at"] = int(resolved_at)
    return event


def _rate(current, previous, dt):
    if dt <= 0:
        return 0.0
    delta = current - previous
    if delta < 0:
        return 0.0
    return round(delta / float(dt), 1)


class Store(object):
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            parent = os.path.dirname(os.path.abspath(path))
            if parent and not os.path.isdir(parent):
                os.makedirs(parent)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=8000")
            if path != ":memory:":
                try:
                    self._conn.execute("PRAGMA journal_mode=WAL")
                except sqlite3.DatabaseError:
                    pass
            self._conn.execute("PRAGMA synchronous=NORMAL")
            for pragma in ("PRAGMA temp_store=MEMORY", "PRAGMA cache_size=-65536",
                           "PRAGMA mmap_size=268435456"):
                try:
                    self._conn.execute(pragma)
                except sqlite3.DatabaseError:
                    pass
            self._conn.executescript(SCHEMA)
            self._conn.commit()
            self.migrated_node_ids = []
            self._migrate_legacy_ids_locked()
            self._ensure_rollups_locked()
            self._conn.commit()
        self.alert_hook = None

    def _emit_alert_events(self, fired, resolved):
        """Invoke the optional hub listener for every transition, regardless of caller."""
        if not fired and not resolved:
            return
        hook = getattr(self, "alert_hook", None)
        if hook is None:
            return
        try:
            hook(fired, resolved)
        except Exception:
            pass

    def _migrate_legacy_ids_locked(self):
        """One-time idempotent rename of legacy campus-*/rack-* ids to dcnX.

        Samples and alerts move with the node so history is not lost. When both the
        legacy and the new id already exist, history is merged into the new node and
        duplicate active alerts for the same rule are closed.
        """
        conn = self._conn
        existing = set(row["id"] for row in conn.execute("SELECT id FROM nodes"))
        pending = [(old, new) for old, new in LEGACY_NODE_IDS.items() if old in existing]
        if not pending:
            return
        now = now_ts()
        columns = ("id,name,group_name,campus_host,campus_port,intranet_ip,source,os,kernel,arch,"
                   "cpu_model,cores,agent_version,hostname,first_seen,last_seen,last_error,boot_time").split(",")
        select_list = ",".join(columns)
        insert_sql = ("INSERT INTO nodes (" + select_list + ") SELECT ?,"
                      + ",".join(columns[1:]) + " FROM nodes WHERE id=?")
        with conn:
            for old, new in pending:
                if not conn.execute("SELECT 1 FROM nodes WHERE id=?", (old,)).fetchone():
                    continue
                if conn.execute("SELECT 1 FROM nodes WHERE id=?", (new,)).fetchone():
                    # Both ids exist: keep the new node's metadata and fold the old history into it.
                    new_rules = set(row["rule"] for row in conn.execute(
                        "SELECT rule FROM alerts WHERE node_id=? AND resolved_at IS NULL", (new,)))
                    for row in conn.execute(
                            "SELECT id, rule FROM alerts WHERE node_id=? AND resolved_at IS NULL", (old,)).fetchall():
                        if row["rule"] in new_rules:
                            conn.execute("UPDATE alerts SET resolved_at=?, updated_at=? WHERE id=?",
                                         (now, now, row["id"]))
                else:
                    # Children must move after the new parent row exists, then the old row can go;
                    # this keeps every statement FK-valid without deferred constraint checks.
                    conn.execute(insert_sql, (new, old))
                    conn.execute("UPDATE nodes SET name=? WHERE id=?", (new, new))
                conn.execute("UPDATE samples SET node_id=? WHERE node_id=?", (new, old))
                conn.execute("UPDATE alerts SET node_id=? WHERE node_id=?", (new, old))
                conn.execute("DELETE FROM nodes WHERE id=?", (old,))
                self.migrated_node_ids.append((old, new))

    def close(self):
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ write side
    def register_node(self, meta, source="push", now=None, first_seen=None, last_seen=None):
        """Insert an inventory node without changing its contact state by default."""
        clean = clean_node_meta(meta)
        if clean["id"] in LEGACY_NODE_IDS:
            raise ValueError("节点 ID %s 已统一更名为 %s，请更新节点配置" % (clean["id"], LEGACY_NODE_IDS[clean["id"]]))
        now = int(now if now is not None else now_ts())
        with self._lock:
            conn = self._conn
            existing = conn.execute("SELECT * FROM nodes WHERE id=?", (clean["id"],)).fetchone()
            with conn:
                if existing:
                    conn.execute(
                        "UPDATE nodes SET name=?, group_name=?, campus_host=?, campus_port=?, intranet_ip=? WHERE id=?",
                        (clean["name"], clean["group"], clean["campus_host"], clean["campus_port"],
                         clean["intranet_ip"], clean["id"]),
                    )
                else:
                    conn.execute(
                        "INSERT INTO nodes (id,name,group_name,campus_host,campus_port,intranet_ip,source,first_seen,last_seen) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (clean["id"], clean["name"], clean["group"], clean["campus_host"],
                         clean["campus_port"], clean["intranet_ip"], source, first_seen or now, last_seen),
                    )
        return clean["id"]

    def set_node_last_seen(self, node_id, last_seen):
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE nodes SET last_seen=?, last_error=NULL WHERE id=?", (int(last_seen), node_id))

    def record_poll_error(self, node_id, message):
        clean = clean_text(message, 300, "未知连接错误")
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE nodes SET last_error=? WHERE id=?", (clean, node_id))

    def ingest(self, raw_meta, sample, thresholds=None, now=None, source="push"):
        """Persist one sample, derive rates and update alert state atomically."""
        meta = clean_node_meta(raw_meta)
        if meta["id"] in LEGACY_NODE_IDS:
            raise ValueError("节点 ID %s 已统一更名为 %s，请更新节点配置" % (meta["id"], LEGACY_NODE_IDS[meta["id"]]))
        if not isinstance(sample, dict):
            raise ValueError("sample 必须是 JSON 对象")
        thresholds = merge_thresholds(thresholds)
        now = int(now if now is not None else now_ts())
        node_id = meta["id"]
        cpu = sample.get("cpu") if isinstance(sample.get("cpu"), dict) else {}
        memory = sample.get("memory") if isinstance(sample.get("memory"), dict) else {}
        load_raw = sample.get("load") if isinstance(sample.get("load"), list) else []
        load = [round(to_float(load_raw[i]) if i < len(load_raw) else 0.0, 2) for i in range(3)]
        counters_raw = sample.get("counters") if isinstance(sample.get("counters"), dict) else {}
        counters = {
            "net_rx_bytes": _counter(counters_raw.get("net_rx_bytes")),
            "net_tx_bytes": _counter(counters_raw.get("net_tx_bytes")),
            "disk_read_bytes": _counter(counters_raw.get("disk_read_bytes")),
            "disk_write_bytes": _counter(counters_raw.get("disk_write_bytes")),
        }
        cpu_pct = _pct(cpu.get("pct"))
        mem_pct = _pct(memory.get("pct"))
        swap_pct = _pct(memory.get("swap_pct"))
        disk_pct = _pct(sample.get("disk_pct"))
        uptime_sec = max(0, int(to_float(sample.get("uptime_sec"), 0.0)))
        processes = sample.get("processes") if isinstance(sample.get("processes"), dict) else {}
        proc_count = max(0, int(to_float(processes.get("total"), 0.0)))
        detail = dict(sample)
        detail.pop("counters", None)
        try:
            detail_json = json.dumps(detail, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("指标详情包含无法序列化的数值")
        if len(detail_json.encode("utf-8")) > 240000:
            raise ValueError("指标详情过大")
        with self._lock:
            conn = self._conn
            existing = conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
            merged = dict(meta)
            if existing:
                for key, column in (("campus_host", "campus_host"), ("intranet_ip", "intranet_ip"),
                                    ("os", "os"), ("kernel", "kernel"), ("arch", "arch"),
                                    ("cpu_model", "cpu_model"), ("agent_version", "agent_version"),
                                    ("hostname", "hostname")):
                    if not merged.get(key) and existing[column]:
                        merged[key] = existing[column]
                if not raw_group_present(raw_meta) and existing["group_name"]:
                    merged["group"] = existing["group_name"]
                if not raw_field_present(raw_meta, "name") and existing["name"]:
                    merged["name"] = existing["name"]
                if not raw_field_present(raw_meta, "campus_port", "ssh_port") and existing["campus_port"]:
                    merged["campus_port"] = existing["campus_port"]
            cores = max(0, int(to_float(cpu.get("cores") or meta.get("cores") or 1, 1.0)))
            previous = conn.execute(
                "SELECT ts, counters_json FROM samples WHERE node_id=? ORDER BY id DESC LIMIT 1", (node_id,)
            ).fetchone()
            prev_counters = {}
            prev_ts = None
            if previous:
                prev_ts = int(previous["ts"])
                try:
                    prev_counters = json.loads(previous["counters_json"] or "{}")
                except (TypeError, ValueError):
                    prev_counters = {}
            dt = (now - prev_ts) if prev_ts is not None else 0
            rates = {}
            for key in ("net_rx_bytes", "net_tx_bytes", "disk_read_bytes", "disk_write_bytes"):
                if prev_counters and key in prev_counters:
                    rates[key] = _rate(counters[key], _counter(prev_counters.get(key)), dt)
                else:
                    rates[key] = 0.0
            metric_alerts = evaluate_metrics({
                "cpu": {"pct": cpu_pct, "cores": cores},
                "memory": {"pct": mem_pct},
                "disk_pct": disk_pct,
                "load": load,
            }, thresholds)
            desired = dict((item["rule"], item) for item in metric_alerts)
            first_seen = existing["first_seen"] if existing and existing["first_seen"] else now
            boot_time = now - uptime_sec if uptime_sec > 0 else (existing["boot_time"] if existing else None)
            with conn:
                if existing:
                    conn.execute(
                        "UPDATE nodes SET name=?, group_name=?, campus_host=?, campus_port=?, intranet_ip=?, "
                        "source=?, os=?, kernel=?, arch=?, cpu_model=?, cores=?, agent_version=?, hostname=?, "
                        "last_seen=?, last_error=NULL, boot_time=COALESCE(?, boot_time) WHERE id=?",
                        (merged["name"], merged["group"], merged["campus_host"], merged["campus_port"], merged["intranet_ip"],
                         source, merged["os"], merged["kernel"], merged["arch"], merged["cpu_model"], cores,
                         merged["agent_version"], merged["hostname"], now, boot_time, node_id),
                    )
                else:
                    conn.execute(
                        "INSERT INTO nodes (id,name,group_name,campus_host,campus_port,intranet_ip,source,os,kernel,arch,"
                        "cpu_model,cores,agent_version,hostname,first_seen,last_seen,boot_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (node_id, merged["name"], merged["group"], merged["campus_host"], merged["campus_port"],
                         merged["intranet_ip"], source, merged["os"], merged["kernel"], merged["arch"],
                         merged["cpu_model"], cores, merged["agent_version"], merged["hostname"], first_seen, now, boot_time),
                    )
                fired, resolved = self._apply_alerts_locked(conn, node_id, now, desired)
                conn.execute(
                    "INSERT INTO samples (node_id,ts,cpu_pct,mem_pct,swap_pct,disk_pct,load1,load5,load15,"
                    "net_rx_bps,net_tx_bps,disk_read_bps,disk_write_bps,uptime_sec,proc_count,detail_json,counters_json) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (node_id, now, cpu_pct, mem_pct, swap_pct, disk_pct, load[0], load[1], load[2],
                     rates["net_rx_bytes"], rates["net_tx_bytes"], rates["disk_read_bytes"], rates["disk_write_bytes"],
                     uptime_sec, proc_count, detail_json, compact_json(counters)),
                )
                self._rollup_ingest_locked(conn, node_id, now, cpu_pct, mem_pct, disk_pct, load[0],
                                           rates["net_rx_bytes"], rates["net_tx_bytes"])
        self._emit_alert_events(fired, resolved)
        return {
            "ok": True,
            "node_id": node_id,
            "ts": now,
            "rates": {"rx_bps": rates["net_rx_bytes"], "tx_bps": rates["net_tx_bytes"],
                      "read_bps": rates["disk_read_bytes"], "write_bps": rates["disk_write_bytes"]},
            "fired": fired,
            "resolved": resolved,
        }

    @staticmethod
    def _rollup_ingest_locked(conn, node_id, ts, cpu, mem, disk, load, rx, tx):
        bucket = (int(ts) // ROLLUP_SECONDS) * ROLLUP_SECONDS
        conn.execute(
            "INSERT INTO sample_rollup (node_id,bucket,n,cpu_sum,mem_sum,disk_sum,load_sum,rx_sum,tx_sum) "
            "VALUES (?,?,1,?,?,?,?,?,?) "
            "ON CONFLICT(node_id,bucket) DO UPDATE SET n=n+1, cpu_sum=cpu_sum+excluded.cpu_sum, "
            "mem_sum=mem_sum+excluded.mem_sum, disk_sum=disk_sum+excluded.disk_sum, "
            "load_sum=load_sum+excluded.load_sum, rx_sum=rx_sum+excluded.rx_sum, tx_sum=tx_sum+excluded.tx_sum",
            (node_id, bucket, cpu, mem, disk, load, rx, tx),
        )

    def _rebuild_rollups_locked(self, conn):
        conn.execute("DELETE FROM sample_rollup")
        conn.execute(
            "INSERT INTO sample_rollup (node_id,bucket,n,cpu_sum,mem_sum,disk_sum,load_sum,rx_sum,tx_sum) "
            "SELECT node_id, (ts / ?)*?, COUNT(*), SUM(cpu_pct), SUM(mem_pct), SUM(disk_pct), SUM(load1), "
            "SUM(net_rx_bps), SUM(net_tx_bps) FROM samples GROUP BY node_id, (ts / ?)*?",
            (ROLLUP_SECONDS, ROLLUP_SECONDS, ROLLUP_SECONDS, ROLLUP_SECONDS),
        )

    def _ensure_rollups_locked(self):
        conn = self._conn
        has_samples = conn.execute("SELECT 1 FROM samples LIMIT 1").fetchone()
        has_rollup = conn.execute("SELECT 1 FROM sample_rollup LIMIT 1").fetchone()
        if has_samples and not has_rollup:
            with conn:
                self._rebuild_rollups_locked(conn)

    def _apply_alerts_locked(self, conn, node_id, now, desired):
        """Synchronise active alerts with desired {rule: alert} and return transitions."""
        active_rows = conn.execute(
            "SELECT * FROM alerts WHERE node_id=? AND resolved_at IS NULL", (node_id,)
        ).fetchall()
        active = dict((row["rule"], row) for row in active_rows)
        fired = []
        resolved = []
        for rule, row in active.items():
            if rule not in desired:
                conn.execute("UPDATE alerts SET resolved_at=?, updated_at=? WHERE id=?", (now, now, row["id"]))
                resolved.append(_transition(row, node_id, rule, resolved_at=now))
        for rule, item in desired.items():
            if rule in active:
                conn.execute(
                    "UPDATE alerts SET severity=?, message=?, value=?, threshold=?, unit=?, updated_at=? WHERE id=?",
                    (item["severity"], item["message"], item["value"], item["threshold"], item.get("unit", "%"), now, active[rule]["id"]),
                )
            else:
                cursor = conn.execute(
                    "INSERT INTO alerts (node_id,rule,severity,message,value,threshold,unit,started_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (node_id, rule, item["severity"], item["message"], item["value"], item["threshold"],
                     item.get("unit", "%"), now, now),
                )
                fired.append({"id": cursor.lastrowid, "node_id": node_id, "rule": rule,
                              "rule_label": RULE_LABELS.get(rule, rule),
                              "severity": item["severity"], "message": item["message"],
                              "value": item["value"], "threshold": item["threshold"],
                              "unit": item.get("unit", "%"), "started_at": now})
        return fired, resolved

    def refresh_offline_alerts(self, now=None, thresholds=None):
        thresholds = merge_thresholds(thresholds)
        offline_after = int(thresholds["offline_after"])
        now = int(now if now is not None else now_ts())
        fired = []
        resolved = []
        with self._lock:
            conn = self._conn
            nodes = conn.execute("SELECT id,last_seen FROM nodes").fetchall()
            with conn:
                for node in nodes:
                    node_id = node["id"]
                    last_seen = node["last_seen"]
                    is_offline = last_seen is None or (now - int(last_seen)) > offline_after
                    row = conn.execute(
                        "SELECT * FROM alerts WHERE node_id=? AND rule='offline' AND resolved_at IS NULL", (node_id,)
                    ).fetchone()
                    if is_offline:
                        elapsed = 0 if last_seen is None else max(0, now - int(last_seen))
                        message = "节点离线" if last_seen is not None else "等待首次上报"
                        if row:
                            conn.execute(
                                "UPDATE alerts SET value=?, threshold=?, severity='critical', message=?, updated_at=? WHERE id=?",
                                (elapsed, offline_after, message, now, row["id"]),
                            )
                        else:
                            cursor = conn.execute(
                                "INSERT INTO alerts (node_id,rule,severity,message,value,threshold,unit,started_at,updated_at) "
                                "VALUES (?,?,?,?,?,?,?,?,?)",
                                (node_id, "offline", "critical", message, elapsed, offline_after, "秒", now, now),
                            )
                            fired.append({"id": cursor.lastrowid, "node_id": node_id, "rule": "offline",
                                          "rule_label": RULE_LABELS.get("offline", "离线"),
                                          "severity": "critical", "message": message,
                                          "value": elapsed, "threshold": offline_after,
                                          "unit": "秒", "started_at": now})
                    elif row:
                        conn.execute("UPDATE alerts SET resolved_at=?, updated_at=? WHERE id=?", (now, now, row["id"]))
                        resolved.append(_transition(row, node_id, "offline", resolved_at=now))
        self._emit_alert_events(fired, resolved)
        return {"fired": fired, "resolved": resolved}

    def seed_samples(self, rows):
        """Bulk-insert demo history rows (already shaped like samples columns)."""
        if not rows:
            return 0
        columns = ("node_id", "ts", "cpu_pct", "mem_pct", "swap_pct", "disk_pct", "load1", "load5", "load15",
                   "net_rx_bps", "net_tx_bps", "disk_read_bps", "disk_write_bps", "uptime_sec", "proc_count",
                   "detail_json", "counters_json")
        placeholders = ",".join(["?"] * len(columns))
        values = [tuple(row.get(column) for column in columns) for row in rows]
        with self._lock:
            with self._conn:
                self._conn.executemany("INSERT INTO samples (" + ",".join(columns) + ") VALUES (" + placeholders + ")", values)
                self._rebuild_rollups_locked(self._conn)
        return len(values)

    def seed_resolved_alert(self, node_id, rule, severity, message, value, threshold, started_at, resolved_at, unit="%"):
        """Add an already recovered alert for demo history (not used by ingestion)."""
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO alerts (node_id,rule,severity,message,value,threshold,unit,started_at,updated_at,resolved_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (node_id, rule, severity, message, value, threshold, unit, int(started_at), int(resolved_at), int(resolved_at)),
                )

    def prune(self, now=None, sample_days=7, alert_days=30):
        now = int(now if now is not None else now_ts())
        sample_cutoff = now - int(sample_days * 86400)
        alert_cutoff = now - int(alert_days * 86400)
        with self._lock:
            with self._conn:
                cur1 = self._conn.execute("DELETE FROM samples WHERE ts < ?", (sample_cutoff,))
                # Keep the boundary rollup bucket: raw samples in it may still be inside the window.
                self._conn.execute("DELETE FROM sample_rollup WHERE bucket < ?",
                                   (((sample_cutoff // ROLLUP_SECONDS) - 1) * ROLLUP_SECONDS,))
                cur2 = self._conn.execute(
                    "DELETE FROM alerts WHERE resolved_at IS NOT NULL AND resolved_at < ?", (alert_cutoff,)
                )
        return {"samples_deleted": cur1.rowcount, "alerts_deleted": cur2.rowcount}

    # ------------------------------------------------------------------ read side
    def _node_from_row(self, row, now, offline_after, active_alerts):
        last_seen = row["last_seen"]
        last_ts = row["latest_ts"]
        effective_last = last_ts if last_ts is not None and (last_seen is None or last_ts > last_seen) else last_seen
        if effective_last is None or (now - int(effective_last)) > offline_after:
            status = "offline"
        elif any(alert["severity"] == "critical" and alert["rule"] != "offline" for alert in active_alerts):
            status = "critical"
        elif active_alerts:
            status = "warning"
        else:
            status = "online"
        campus_host = row["campus_host"] or ""
        campus_port = row["campus_port"] or 22
        campus_endpoint = ("%s:%d" % (campus_host, campus_port)) if campus_host and campus_port != 22 else (campus_host or "未配置入口")
        result = {
            "id": row["id"],
            "name": row["name"],
            "group": row["group_name"],
            "campus_host": campus_host,
            "campus_port": campus_port,
            "campus_endpoint": campus_endpoint,
            "intranet_ip": row["intranet_ip"],
            "source": row["source"],
            "os": row["os"],
            "kernel": row["kernel"],
            "arch": row["arch"],
            "cpu_model": row["cpu_model"],
            "cores": row["cores"],
            "agent_version": row["agent_version"],
            "hostname": row["hostname"],
            "first_seen": row["first_seen"],
            "last_seen": last_seen,
            "last_error": row["last_error"],
            "boot_time": row["boot_time"],
            "status": status,
            "active_alerts": active_alerts,
            "latest": None,
        }
        if last_ts is not None:
            result["latest"] = {
                "ts": last_ts,
                "cpu_pct": round(to_float(row["cpu_pct"]), 2),
                "mem_pct": round(to_float(row["mem_pct"]), 2),
                "swap_pct": round(to_float(row["swap_pct"]), 2),
                "disk_pct": round(to_float(row["disk_pct"]), 2),
                "load1": round(to_float(row["load1"]), 2),
                "load5": round(to_float(row["load5"]), 2),
                "load15": round(to_float(row["load15"]), 2),
                "net_rx_bps": round(to_float(row["net_rx_bps"]), 1),
                "net_tx_bps": round(to_float(row["net_tx_bps"]), 1),
                "disk_read_bps": round(to_float(row["disk_read_bps"]), 1),
                "disk_write_bps": round(to_float(row["disk_write_bps"]), 1),
                "uptime_sec": int(to_float(row["uptime_sec"])),
                "proc_count": int(to_float(row["proc_count"])),
            }
        return result

    def _fetch_nodes(self, now, thresholds, node_id=None):
        thresholds = merge_thresholds(thresholds)
        offline_after = int(thresholds["offline_after"])
        conn = self._conn
        sql = (
            "SELECT n.*, s.ts AS latest_ts, s.cpu_pct, s.mem_pct, s.swap_pct, s.disk_pct, "
            "s.load1, s.load5, s.load15, s.net_rx_bps, s.net_tx_bps, s.disk_read_bps, s.disk_write_bps, "
            "s.uptime_sec, s.proc_count FROM nodes n LEFT JOIN samples s ON s.id = "
            "(SELECT s2.id FROM samples s2 WHERE s2.node_id = n.id ORDER BY s2.id DESC LIMIT 1)"
        )
        params = []
        if node_id is not None:
            sql += " WHERE n.id=?"
            params.append(node_id)
        sql += " ORDER BY n.id"
        rows = conn.execute(sql, params).fetchall()
        # SQL TEXT ordering gives dcn1, dcn10, dcn11...; sort naturally for every UI/API consumer.
        rows.sort(key=lambda row: node_sort_key(row["id"]))
        active_rows = conn.execute("SELECT * FROM alerts WHERE resolved_at IS NULL").fetchall()
        by_node = {}
        for alert in active_rows:
            item = self._alert_dict(alert)
            by_node.setdefault(alert["node_id"], []).append(item)
        for items in by_node.values():
            items.sort(key=lambda item: (severity_rank(item["severity"]), -int(item["started_at"] or 0)))
        return [self._node_from_row(row, now, offline_after, by_node.get(row["id"], [])) for row in rows]

    @staticmethod
    def _alert_dict(row, node_name=None):
        result = {
            "id": row["id"],
            "node_id": row["node_id"],
            "rule": row["rule"],
            "rule_label": RULE_LABELS.get(row["rule"], row["rule"]),
            "severity": row["severity"],
            "message": row["message"],
            "value": round(to_float(row["value"]), 2),
            "threshold": round(to_float(row["threshold"]), 2),
            "unit": row["unit"],
            "started_at": row["started_at"],
            "updated_at": row["updated_at"],
            "resolved_at": row["resolved_at"],
        }
        if node_name is not None:
            result["node_name"] = node_name
        return result

    def _series(self, now, range_key, node_id=None):
        key, seconds = parse_range(range_key)
        bucket = max(5, int(math.ceil(seconds / 120.0)))
        start = now - seconds
        conn = self._conn
        use_rollup = seconds > 21600
        node_filter = ""
        if node_id is not None:
            node_filter = " AND node_id=?"
        if use_rollup:
            # Long ranges aggregate the 5-minute rollups: ~2k rows instead of scanning 7 days of raw samples.
            bucket = max(ROLLUP_SECONDS, bucket)
            aligned = start - (start % ROLLUP_SECONDS)
            params = [aligned, bucket, aligned, now]
            if node_id is not None:
                params.append(node_id)
            rows = conn.execute(
                "SELECT CAST((bucket - ?) / ? AS INTEGER) AS b, "
                "SUM(cpu_sum) / SUM(n) AS cpu, SUM(mem_sum) / SUM(n) AS mem, SUM(disk_sum) / SUM(n) AS disk, "
                "SUM(load_sum) / SUM(n) AS load, SUM(rx_sum) / SUM(n) AS rx, SUM(tx_sum) / SUM(n) AS tx "
                "FROM sample_rollup WHERE bucket >= ? AND bucket <= ?" + node_filter + " GROUP BY b ORDER BY b",
                params,
            ).fetchall()
            ts_base = aligned
        else:
            params = [start, bucket, start, now]
            if node_id is not None:
                params.append(node_id)
            rows = conn.execute(
                "SELECT CAST((ts - ?) / ? AS INTEGER) AS b, "
                "AVG(cpu_pct) AS cpu, AVG(mem_pct) AS mem, AVG(disk_pct) AS disk, "
                "AVG(load1) AS load, AVG(net_rx_bps) AS rx, AVG(net_tx_bps) AS tx "
                "FROM samples WHERE ts >= ? AND ts <= ?" + node_filter + " GROUP BY b ORDER BY b",
                params,
            ).fetchall()
            ts_base = start
        points = []
        for row in rows:
            index = int(row["b"] or 0)
            ts = ts_base + index * bucket + bucket // 2
            if ts > now:
                ts = now
            points.append({
                "ts": int(ts),
                "cpu": round(to_float(row["cpu"]), 2),
                "mem": round(to_float(row["mem"]), 2),
                "disk": round(to_float(row["disk"]), 2),
                "load": round(to_float(row["load"]), 2),
                "rx": round(to_float(row["rx"]), 1),
                "tx": round(to_float(row["tx"]), 1),
            })
        return {"range": key, "range_sec": seconds, "bucket_sec": bucket, "from": int(start), "to": int(now), "points": points}

    def overview(self, now=None, thresholds=None, range_key="1h"):
        thresholds = merge_thresholds(thresholds)
        now = int(now if now is not None else now_ts())
        self.refresh_offline_alerts(now=now, thresholds=thresholds)
        with self._lock:
            nodes = self._fetch_nodes(now, thresholds)
            series = self._series(now, range_key)
            active_rows = self._conn.execute("SELECT * FROM alerts WHERE resolved_at IS NULL").fetchall()
        latest_nodes = [node for node in nodes if node["latest"] is not None]
        online_nodes = [node for node in nodes if node["status"] != "offline"]
        metrics_nodes = [node for node in online_nodes if node["latest"] is not None] or latest_nodes
        def avg(field):
            if not metrics_nodes:
                return 0.0
            return round(sum(node["latest"][field] for node in metrics_nodes) / float(len(metrics_nodes)), 1)
        active_alerts = [self._alert_dict(row) for row in active_rows]
        active_alerts.sort(key=lambda item: (severity_rank(item["severity"]), -int(item["started_at"] or 0)))
        node_names = dict((node["id"], node["name"]) for node in nodes)
        top_alerts = []
        for alert in active_alerts[:10]:
            item = dict(alert)
            item["node_name"] = node_names.get(alert["node_id"], alert["node_id"])
            top_alerts.append(item)
        status_counts = {"online": 0, "warning": 0, "critical": 0, "offline": 0}
        for node in nodes:
            status_counts[node["status"]] = status_counts.get(node["status"], 0) + 1
        summary = {
            "total": len(nodes),
            "online": len(online_nodes),
            "healthy": status_counts.get("online", 0),
            "warning": status_counts.get("warning", 0),
            "critical": status_counts.get("critical", 0),
            "offline": status_counts.get("offline", 0),
            "avg_cpu": avg("cpu_pct"),
            "avg_mem": avg("mem_pct"),
            "avg_disk": avg("disk_pct"),
            "net_rx_bps": round(sum(node["latest"]["net_rx_bps"] for node in metrics_nodes), 1),
            "net_tx_bps": round(sum(node["latest"]["net_tx_bps"] for node in metrics_nodes), 1),
            "active_alerts": len(active_alerts),
            "metric_critical": sum(1 for alert in active_alerts if alert["severity"] == "critical" and alert["rule"] != "offline"),
            "metric_warning": sum(1 for alert in active_alerts if alert["severity"] == "warning"),
        }
        return {
            "generated_at": now,
            "range": series["range"],
            "thresholds": thresholds,
            "summary": summary,
            "nodes": nodes,
            "series": series,
            "alerts": top_alerts,
        }

    def node_detail(self, node_id, now=None, thresholds=None, range_key="1h"):
        thresholds = merge_thresholds(thresholds)
        now = int(now if now is not None else now_ts())
        self.refresh_offline_alerts(now=now, thresholds=thresholds)
        with self._lock:
            matches = self._fetch_nodes(now, thresholds, node_id=node_id)
            if not matches:
                return None
            node = matches[0]
            series = self._series(now, range_key, node_id=node_id)
            latest_row = self._conn.execute(
                "SELECT * FROM samples WHERE node_id=? ORDER BY id DESC LIMIT 1", (node_id,)
            ).fetchone()
            if latest_row is not None:
                detail = {}
                try:
                    parsed = json.loads(latest_row["detail_json"] or "{}")
                    if isinstance(parsed, dict):
                        detail = parsed
                except (TypeError, ValueError):
                    detail = {}
                node["latest"]["detail"] = detail
                node["latest"]["counters"] = self._safe_json(latest_row["counters_json"])
            alerts_rows = self._conn.execute(
                "SELECT * FROM alerts WHERE node_id=? ORDER BY CASE WHEN resolved_at IS NULL THEN 0 ELSE 1 END, "
                "CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, started_at DESC LIMIT 30",
                (node_id,),
            ).fetchall()
        node["alerts"] = [self._alert_dict(row, node_name=node["name"]) for row in alerts_rows if row["resolved_at"] is None]
        node["resolved_alerts"] = [self._alert_dict(row, node_name=node["name"]) for row in alerts_rows if row["resolved_at"] is not None][:12]
        node["series"] = series
        return {
            "generated_at": now,
            "range": series["range"],
            "thresholds": thresholds,
            "node": node,
            "series": series,
        }

    @staticmethod
    def _safe_json(text):
        try:
            value = json.loads(text or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError):
            return {}

    def list_alerts(self, status="all", now=None, thresholds=None, limit=200):
        thresholds = merge_thresholds(thresholds)
        now = int(now if now is not None else now_ts())
        self.refresh_offline_alerts(now=now, thresholds=thresholds)
        with self._lock:
            rows = self._conn.execute(
                "SELECT a.*, n.name AS node_name FROM alerts a JOIN nodes n ON n.id = a.node_id ORDER BY a.started_at DESC LIMIT 600"
            ).fetchall()
        all_alerts = [self._alert_dict(row, node_name=row["node_name"]) for row in rows]
        active = [alert for alert in all_alerts if alert["resolved_at"] is None]
        resolved = [alert for alert in all_alerts if alert["resolved_at"] is not None]
        active.sort(key=lambda item: (severity_rank(item["severity"]), -int(item["started_at"] or 0)))
        resolved.sort(key=lambda item: -int(item["resolved_at"] or 0))
        if status == "active":
            selected = active
        elif status == "resolved":
            selected = resolved
        else:
            selected = active + resolved
        return {
            "generated_at": now,
            "status": status if status in ("active", "resolved", "all") else "all",
            "alerts": selected[:limit],
            "counts": {
                "active": len(active),
                "resolved": len(resolved),
                "metric_critical": sum(1 for alert in active if alert["severity"] == "critical" and alert["rule"] != "offline"),
                "metric_warning": sum(1 for alert in active if alert["severity"] == "warning"),
                "offline": sum(1 for alert in active if alert["rule"] == "offline"),
            },
            "thresholds": thresholds,
        }

    def health(self, now=None):
        now = int(now if now is not None else now_ts())
        with self._lock:
            node_count = self._conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()["c"]
            sample_count = self._conn.execute("SELECT COUNT(*) AS c FROM samples").fetchone()["c"]
            last_sample = self._conn.execute("SELECT MAX(ts) AS t FROM samples").fetchone()["t"]
        return {"nodes": int(node_count), "samples": int(sample_count), "last_sample_at": last_sample, "time": now}

    # ------------------------------------------------------------------ users / auth
    def _user_from_row(self, row):
        if row is None:
            return None
        return {"id": row["id"], "username": row["username"], "role": row["role"],
                "enabled": bool(row["enabled"]), "created_at": row["created_at"],
                "updated_at": row["updated_at"], "last_login": row["last_login"]}

    def count_users(self):
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])

    def list_users(self):
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY id").fetchall()
        return [self._user_from_row(row) for row in rows]

    def get_user(self, user_id):
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE id=?", (int(user_id),)).fetchone()
        return self._user_from_row(row)

    def create_user(self, username, password, role="viewer", now=None):
        now = int(now if now is not None else now_ts())
        username = str(username or "").strip()
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO users (username,password_hash,role,enabled,created_at,updated_at) VALUES (?,?,?,1,?,?)",
                    (username, hash_password(password), role, now, now),
                )
        return self.get_user(cur.lastrowid)

    def update_user(self, user_id, role=None, enabled=None, password=None, now=None):
        now = int(now if now is not None else now_ts())
        fields = []
        params = []
        if role is not None:
            fields.append("role=?")
            params.append(role)
        if enabled is not None:
            fields.append("enabled=?")
            params.append(1 if enabled else 0)
        if password is not None:
            fields.append("password_hash=?")
            params.append(hash_password(password))
        if not fields:
            return self.get_user(user_id)
        fields.append("updated_at=?")
        params.append(now)
        params.append(int(user_id))
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE users SET " + ", ".join(fields) + " WHERE id=?", params)
        return self.get_user(user_id)

    def delete_user(self, user_id):
        with self._lock:
            with self._conn:
                cur = self._conn.execute("DELETE FROM users WHERE id=?", (int(user_id),))
        return cur.rowcount > 0

    def verify_user(self, username, password):
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE username=?", (str(username or ""),)).fetchone()
        if row is None or not row["enabled"]:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        now = now_ts()
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE users SET last_login=? WHERE id=?", (now, row["id"]))
        return self._user_from_row(row)

    def count_enabled_admins(self, exclude_id=None):
        with self._lock:
            sql = "SELECT COUNT(*) AS c FROM users WHERE role='admin' AND enabled=1"
            params = []
            if exclude_id is not None:
                sql += " AND id<>?"
                params.append(int(exclude_id))
            return int(self._conn.execute(sql, params).fetchone()["c"])

    def get_setting(self, key, default=None):
        """Read one JSON setting (e.g. hub_settings or fleet_nodes)."""
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            return default

    def set_setting(self, key, value):
        """Persist one JSON setting; values are written atomically with the DB."""
        text = compact_json(value)
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO settings (key,value) VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, text),
                )

    def remove_node(self, node_id):
        """Delete a node and all of its history/alerts (FK cascade). Returns True if it existed."""
        with self._lock:
            with self._conn:
                cur = self._conn.execute("DELETE FROM nodes WHERE id=?", (node_id,))
        return cur.rowcount > 0

    def nodes_index(self):
        """Light id/name pairs for logs and notifications (no metrics, no refresh)."""
        with self._lock:
            rows = self._conn.execute("SELECT id, name FROM nodes").fetchall()
        rows = sorted(rows, key=lambda row: node_sort_key(row["id"]))
        return [{"id": row["id"], "name": row["name"]} for row in rows]

    def nav_counts(self, now=None, thresholds=None, refresh=True):
        """Small badge counts so every standalone view can show correct navigation totals."""
        thresholds = merge_thresholds(thresholds)
        now = int(now if now is not None else now_ts())
        if refresh:
            self.refresh_offline_alerts(now=now, thresholds=thresholds)
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()["c"]
            active = self._conn.execute("SELECT COUNT(*) AS c FROM alerts WHERE resolved_at IS NULL").fetchone()["c"]
        return {"total": int(total), "active_alerts": int(active)}


def raw_group_present(raw):
    if not isinstance(raw, dict):
        return False
    return bool(clean_text(raw.get("group") or raw.get("group_name"), 40))


def raw_field_present(raw, *keys):
    if not isinstance(raw, dict):
        return False
    for key in keys:
        value = raw.get(key)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return True
    return False
