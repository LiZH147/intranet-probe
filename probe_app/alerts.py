"""Threshold evaluation for the four resource rules and offline state."""

from .util import to_float


DEFAULT_THRESHOLDS = {
    "cpu_warn": 85.0,
    "cpu_crit": 95.0,
    "mem_warn": 85.0,
    "mem_crit": 95.0,
    "disk_warn": 85.0,
    "disk_crit": 95.0,
    "load_warn": 1.5,
    "load_crit": 3.0,
    "offline_after": 180,
}

RULE_LABELS = {
    "cpu": "CPU",
    "memory": "内存",
    "disk": "磁盘",
    "load": "负载",
    "offline": "离线",
}


def merge_thresholds(overrides=None):
    merged = dict(DEFAULT_THRESHOLDS)
    if overrides:
        for key, value in overrides.items():
            if key in merged and value is not None:
                merged[key] = round(to_float(value, merged[key], 0.0), 2)
    # Keep critical thresholds at or above warning thresholds.
    for prefix in ("cpu", "mem", "disk", "load"):
        warn_key, crit_key = prefix + "_warn", prefix + "_crit"
        if merged[crit_key] < merged[warn_key]:
            merged[crit_key] = merged[warn_key]
    merged["offline_after"] = max(10, int(merged["offline_after"]))
    return merged


def _rule(rule, value, warn, crit, label, unit="%"):
    if value >= crit:
        return {
            "rule": rule,
            "severity": "critical",
            "message": label + "使用率过高" if rule != "load" else "系统负载过高",
            "value": round(value, 2),
            "threshold": crit,
            "unit": unit,
        }
    if value >= warn:
        return {
            "rule": rule,
            "severity": "warning",
            "message": label + "使用率偏高" if rule != "load" else "系统负载偏高",
            "value": round(value, 2),
            "threshold": warn,
            "unit": unit,
        }
    return None


def evaluate_metrics(sample, thresholds):
    """Return the active metric breaches for one sample (offline is separate)."""
    cores = max(1, int((sample.get("cpu") or {}).get("cores") or 1))
    load1 = to_float((sample.get("load") or [0.0])[0])
    load_per_core = load1 / cores
    candidates = [
        _rule("cpu", to_float((sample.get("cpu") or {}).get("pct")), thresholds["cpu_warn"], thresholds["cpu_crit"], "CPU"),
        _rule("memory", to_float((sample.get("memory") or {}).get("pct")), thresholds["mem_warn"], thresholds["mem_crit"], "内存"),
        _rule("disk", to_float(sample.get("disk_pct")), thresholds["disk_warn"], thresholds["disk_crit"], "磁盘"),
        _rule("load", load_per_core, thresholds["load_warn"], thresholds["load_crit"], "负载", "x/核"),
    ]
    return [item for item in candidates if item is not None]


def severity_rank(severity):
    return {"critical": 0, "warning": 1, "info": 2}.get(severity, 3)
