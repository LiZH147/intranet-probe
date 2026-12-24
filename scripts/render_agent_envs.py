#!/usr/bin/env python3
"""Render one systemd EnvironmentFile per node, each with its own derived token."""

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from probe_app.fleet import load_fleet  # noqa: E402
from probe_app.util import derive_agent_token  # noqa: E402


def render_env(node, token, hub, interval):
    lines = [
        "# 轻巡 agent 配置 — " + node["id"],
        "# 由 scripts/render_agent_envs.py 生成；只含该节点的独立令牌。",
        "# 请将本文件安装为 /etc/qingxun-probe/agent.env（chmod 600），不要提交到版本库。",
        "PROBE_HUB=" + hub,
        "PROBE_NODE_TOKEN=" + token,
        "PROBE_NODE_ID=" + node["id"],
        "PROBE_NODE_NAME=" + node["name"].replace("\n", " "),
        "PROBE_GROUP=" + node["group"].replace("\n", " "),
        "PROBE_CAMPUS_HOST=" + node["campus_host"],
        "PROBE_CAMPUS_PORT=" + str(node["campus_port"]),
        "PROBE_INTRANET_IP=" + node["intranet_ip"],
        "PROBE_INTERVAL=" + str(interval),
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="为清单中的每台服务器生成独立 agent 环境文件")
    parser.add_argument("--fleet", default=os.path.join(ROOT, "config", "fleet.example.json"))
    parser.add_argument("--hub", required=True, help="agent 可访问的中心端地址，例如 http://198.51.100.21:8787")
    parser.add_argument("--outdir", required=True, help="输出目录，例如 deploy/generated")
    parser.add_argument("--secret", default=os.environ.get("PROBE_HUB_SECRET", ""),
                        help="中心端主密钥；推荐通过 PROBE_HUB_SECRET 环境变量传入")
    parser.add_argument("--interval", type=int, default=None, help="覆盖清单中的上报间隔（秒）")
    args = parser.parse_args(argv)
    secret = (args.secret or "").strip()
    if not secret:
        print("错误：请通过 PROBE_HUB_SECRET 或 --secret 提供中心端主密钥", file=sys.stderr)
        return 2
    hub = (args.hub or "").strip().rstrip("/")
    if not hub.startswith("http://") and not hub.startswith("https://"):
        print("错误：--hub 必须是 http:// 或 https:// 地址", file=sys.stderr)
        return 2
    try:
        fleet = load_fleet(args.fleet)
    except (OSError, ValueError) as exc:
        print("节点清单无效：%s" % exc, file=sys.stderr)
        return 2
    interval = max(5, args.interval if args.interval is not None else fleet["defaults"]["interval"])
    outdir = os.path.abspath(args.outdir)
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
        try:
            os.chmod(outdir, 0o700)
        except OSError:
            pass
    for node in fleet["nodes"]:
        token = derive_agent_token(secret, node["id"])
        content = render_env(node, token, hub, interval)
        path = os.path.join(outdir, node["id"] + ".env")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(path, flags, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        print("%-10s -> %s" % (node["id"], path))
    print("已生成 %d 份独立环境文件。请逐个复制到对应节点的 /etc/qingxun-probe/agent.env。" % len(fleet["nodes"]))
    print("注意：主密钥只保留在中心端；每个 agent 仅拿到自己节点的令牌。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
