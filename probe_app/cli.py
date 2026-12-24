"""Command-line entry points for hub, demo, push agent and helper tools."""

import argparse
import json
import os
import re
import signal
import socket
import sys
import threading
import time
import traceback

from . import __version__
from .agent import run_agent
from .alerts import DEFAULT_THRESHOLDS, merge_thresholds
from .collector import collect_once
from .demo import run_demo
from .fleet import load_fleet, normalize_fleet_nodes
from .hub import HubApp, MaintenanceThread, create_server
from .notify import FeishuNotifier
from .ssh_pull import SshPoller, build_remote_source
from .storage import Store
from .util import derive_agent_token, now_ts, valid_node_id


THRESHOLD_FLAGS = (
    ("cpu_warn", "CPU 警告阈值（%）"), ("cpu_crit", "CPU 严重阈值（%）"),
    ("mem_warn", "内存警告阈值（%）"), ("mem_crit", "内存严重阈值（%）"),
    ("disk_warn", "磁盘警告阈值（%）"), ("disk_crit", "磁盘严重阈值（%）"),
    ("load_warn", "每核 Load 警告阈值"), ("load_crit", "每核 Load 严重阈值"),
    ("offline_after", "离线判定秒数"),
)


def _add_threshold_args(parser):
    for name, help_text in THRESHOLD_FLAGS:
        parser.add_argument("--" + name.replace("_", "-"), dest=name, type=float if name != "offline_after" else int,
                            default=None, help=help_text + "，默认 %s" % DEFAULT_THRESHOLDS[name])


def _threshold_overrides(args):
    return dict((name, getattr(args, name)) for name, _ in THRESHOLD_FLAGS if getattr(args, name, None) is not None)


def _default_node_id():
    raw = socket.gethostname() or "ubuntu-host"
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw).strip("-._")
    return cleaned[:48] or "ubuntu-host"


def _env_int_or_none(name):
    value = os.environ.get(name)
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def build_parser():
    parser = argparse.ArgumentParser(
        prog="probe.py",
        description="轻巡：零第三方依赖的内网服务器资源探针（Ubuntu 20.04 / Python 3.8+）",
    )
    parser.add_argument("--version", action="version", version="轻巡 Intranet Probe " + __version__)
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="启动中心端（主动上报或 SSH 拉取）")
    serve.add_argument("--host", default=os.environ.get("PROBE_HOST", "127.0.0.1"), help="监听地址，跨机上报请设为 0.0.0.0")
    serve.add_argument("--port", type=int, default=int(os.environ.get("PROBE_PORT", "8787")), help="监听端口")
    serve.add_argument("--db", default=os.environ.get("PROBE_DB", os.path.join(".data", "probe.db")), help="SQLite 数据库路径")
    serve.add_argument("--secret", default=os.environ.get("PROBE_HUB_SECRET", ""), help="探针令牌派生密钥，建议用环境变量传入")
    serve.add_argument("--admin-password", default=os.environ.get("PROBE_ADMIN_PASSWORD", ""), help="首次启动时创建初始管理员 admin 的密码（之后在设置页管理用户；已有用户时忽略）")
    serve.add_argument("--allow-anonymous", action="store_true", help="显式允许无令牌上报（仅限隔离测试环境）")
    serve.add_argument("--fleet", default=os.environ.get("PROBE_FLEET") or None, help="节点清单 JSON（预登记清单节点，避免未上报节点不可见）")
    serve.add_argument("--ssh-config", default=os.environ.get("PROBE_SSH_CONFIG") or None, help="启用 SSH 拉取模式：使用该节点清单拨入各入口")
    serve.add_argument("--ssh-user", default=os.environ.get("PROBE_SSH_USER") or None, help="无逐节点 ssh_user 时的默认用户名（默认清单通常无需设置）")
    serve.add_argument("--ssh-key", default=os.environ.get("PROBE_SSH_KEY") or None, help="覆盖清单中的 SSH 私钥路径")
    serve.add_argument("--ssh-interval", type=int, default=_env_int_or_none("PROBE_SSH_INTERVAL"), help="覆盖 SSH 轮询间隔（秒，默认 60，最小 5）")
    serve.add_argument("--ssh-timeout", type=int, default=_env_int_or_none("PROBE_SSH_TIMEOUT"), help="覆盖 SSH 连接超时（秒）")
    serve.add_argument("--ssh-strict-host-key", choices=("yes", "accept-new"),
                        default=os.environ.get("PROBE_SSH_STRICT_HOST_KEY") or None,
                        help="SSH 主机密钥校验：accept-new（默认，首次自动信任）或 yes（要求已有 known_hosts）")
    serve.add_argument("--ssh-known-hosts", default=os.environ.get("PROBE_SSH_KNOWN_HOSTS") or None,
                        help="SSH known_hosts 文件路径（默认使用当前用户 ~/.ssh/known_hosts）")
    serve.add_argument("--feishu-webhook", default=os.environ.get("PROBE_FEISHU_WEBHOOK", ""), help="飞书自定义机器人 Webhook URL；也可用环境变量 PROBE_FEISHU_WEBHOOK")
    serve.add_argument("--feishu-secret", default=os.environ.get("PROBE_FEISHU_SECRET", ""), help="飞书机器人签名校验密钥（可选）")
    serve.add_argument("--feishu-keyword", default=os.environ.get("PROBE_FEISHU_KEYWORD", ""), help="可选：加在通知标题前，配合飞书自定义关键词校验")
    serve.add_argument("--feishu-provider", choices=("webhook", "app"), default=os.environ.get("PROBE_FEISHU_PROVIDER", "webhook"), help="飞书通道：webhook=群自定义机器人；app=企业自建应用机器人（可单聊）")
    serve.add_argument("--feishu-app-id", default=os.environ.get("PROBE_FEISHU_APP_ID", ""), help="自建应用 App ID（provider=app 时使用）")
    serve.add_argument("--feishu-app-secret", default=os.environ.get("PROBE_FEISHU_APP_SECRET", ""), help="自建应用 App Secret（provider=app 时使用）")
    serve.add_argument("--feishu-open-ids", default=os.environ.get("PROBE_FEISHU_OPEN_IDS", ""), help="接收单聊消息的用户 open_id，多个用逗号分隔（provider=app 时使用）")
    serve.add_argument("--feishu-min-severity", choices=("warning", "critical"), default=os.environ.get("PROBE_FEISHU_MIN_SEVERITY", "warning"), help="飞书通知最低级别，默认 warning（警告和严重都发）")
    serve.add_argument("--no-feishu-resolved", action="store_true", help="不推送恢复通知")
    serve.add_argument("--retention-days", type=int, default=7, help="采样保留天数，默认 7")
    serve.add_argument("--alert-retention-days", type=int, default=30, help="已恢复告警保留天数，默认 30")
    serve.add_argument("--verbose", action="store_true", help="输出 HTTP 访问日志")
    _add_threshold_args(serve)
    serve.set_defaults(func=run_serve)

    demo = sub.add_parser("demo", help="启动内置 11 台模拟节点的演示环境")
    demo.add_argument("--host", default="127.0.0.1")
    demo.add_argument("--port", type=int, default=8787)
    demo.add_argument("--db", default=os.path.join(".data", "demo.db"))
    demo.add_argument("--verbose", action="store_true")
    demo.set_defaults(func=run_demo)

    agent = sub.add_parser("agent", help="在被监控服务器上运行主动上报探针")
    agent.add_argument("--hub", default=os.environ.get("PROBE_HUB", "http://127.0.0.1:8787"), help="中心端地址，如 http://198.51.100.11:8787")
    agent.add_argument("--id", default=os.environ.get("PROBE_NODE_ID", _default_node_id()), help="稳定且唯一的节点 ID")
    agent.add_argument("--name", default=os.environ.get("PROBE_NODE_NAME", ""), help="面板显示名")
    agent.add_argument("--group", default=os.environ.get("PROBE_GROUP", "未分组"), help="分组名")
    agent.add_argument("--campus-host", default=os.environ.get("PROBE_CAMPUS_HOST", ""), help="校园网入口 IP（仅作资产标注）")
    agent.add_argument("--campus-port", type=int, default=int(os.environ.get("PROBE_CAMPUS_PORT", "22")), help="校园网入口端口")
    agent.add_argument("--intranet", default=os.environ.get("PROBE_INTRANET_IP", ""), help="机房内网 IP/CIDR；省略则自动探测本机出口地址")
    agent.add_argument("--token", default=os.environ.get("PROBE_NODE_TOKEN", os.environ.get("PROBE_TOKEN", "")), help="本节点独立令牌（生产推荐）")
    agent.add_argument("--secret", default=os.environ.get("PROBE_HUB_SECRET", os.environ.get("PROBE_SECRET", "")), help="中心端共享密钥（仅用于快速测试，可由它派生节点令牌）")
    agent.add_argument("--interval", type=int, default=int(os.environ.get("PROBE_INTERVAL", "60")), help="上报间隔（秒，默认 60，最小 5）")
    agent.add_argument("--once", action="store_true", help="只采集并上报一次，便于排障")
    agent.add_argument("--allow-anonymous", action="store_true", help="允许不携带令牌（中心端也需显式允许）")
    agent.set_defaults(func=run_agent)

    token = sub.add_parser("token", help="为某个节点派生探针令牌")
    token.add_argument("--id", required=True, help="节点 ID")
    token.add_argument("--secret", default=os.environ.get("PROBE_HUB_SECRET", ""), help="中心端共享密钥")
    token.set_defaults(func=run_token)

    snapshot = sub.add_parser("snapshot", help="在本机采集一次并输出 JSON（调试用）")
    snapshot.add_argument("--wait", type=float, default=0.6, help="两次 /proc 采样间隔秒数")
    snapshot.set_defaults(func=run_snapshot)

    check = sub.add_parser("check-fleet", help="校验节点清单并打印映射")
    check.add_argument("--config", required=True, help="fleet JSON 路径")
    check.set_defaults(func=run_check_fleet)

    notify = sub.add_parser("notify-test", help="向飞书自定义机器人发送一条测试消息")
    notify.add_argument("--webhook", default=os.environ.get("PROBE_FEISHU_WEBHOOK", ""), help="飞书 Webhook URL；默认读取 PROBE_FEISHU_WEBHOOK")
    notify.add_argument("--secret", default=os.environ.get("PROBE_FEISHU_SECRET", ""), help="签名校验密钥（可选）")
    notify.add_argument("--keyword", default=os.environ.get("PROBE_FEISHU_KEYWORD", ""), help="自定义关键词（可选）")
    notify.add_argument("--provider", choices=("webhook", "app"), default=os.environ.get("PROBE_FEISHU_PROVIDER", "webhook"), help="webhook=自定义机器人；app=自建应用机器人（单聊）")
    notify.add_argument("--app-id", default=os.environ.get("PROBE_FEISHU_APP_ID", ""), help="自建应用 App ID")
    notify.add_argument("--app-secret", default=os.environ.get("PROBE_FEISHU_APP_SECRET", ""), help="自建应用 App Secret")
    notify.add_argument("--open-ids", default=os.environ.get("PROBE_FEISHU_OPEN_IDS", ""), help="接收用户 open_id，多个用逗号分隔")
    notify.set_defaults(func=run_notify_test)
    return parser


def run_token(args):
    secret = (args.secret or "").strip()
    if not secret:
        print("错误：请通过 --secret 或 PROBE_HUB_SECRET 提供密钥", file=sys.stderr)
        return 2
    if not valid_node_id(args.id):
        print("错误：节点 ID 不合法", file=sys.stderr)
        return 2
    print(derive_agent_token(secret, args.id))
    return 0


def run_snapshot(args):
    print(json.dumps(collect_once(wait=args.wait), ensure_ascii=False, indent=2))
    return 0


def run_notify_test(args):
    provider = getattr(args, "provider", "webhook") or "webhook"
    try:
        if provider == "app":
            notifier = FeishuNotifier(
                "", secret="", keyword=args.keyword or "", retries=1, retry_delay=0.5,
                app_id=getattr(args, "app_id", "") or "", app_secret=getattr(args, "app_secret", "") or "",
                open_ids=getattr(args, "open_ids", "") or "")
            target = "用户单聊"
        else:
            webhook = (args.webhook or "").strip()
            if not webhook:
                print("错误：请通过 --webhook 或 PROBE_FEISHU_WEBHOOK 提供飞书机器人 Webhook", file=sys.stderr)
                return 2
            notifier = FeishuNotifier(webhook, secret=args.secret or "", keyword=args.keyword or "", retries=1, retry_delay=0.5)
            target = "飞书群"
    except ValueError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 2
    now = now_ts()
    event = {"node_id": "dcn12", "node_name": "dcn12", "rule": "cpu", "rule_label": "CPU",
             "severity": "warning", "message": "飞书通知测试", "value": 86.0, "threshold": 85.0,
             "unit": "%", "started_at": now, "test": True}
    ok, message = notifier.send_now(event, node_name="dcn12")
    if ok:
        print("测试消息已发送到%s，请检查飞书消息（%s）" % (target, message))
        return 0
    print("发送失败：%s" % message, file=sys.stderr)
    return 1


def run_check_fleet(args):
    try:
        fleet = load_fleet(args.config)
    except (OSError, ValueError) as exc:
        print("节点清单无效：%s" % exc, file=sys.stderr)
        return 2
    print("共 %d 台节点：" % len(fleet["nodes"]))
    for node in fleet["nodes"]:
        entry = node["campus_host"] + ("" if node["campus_port"] == 22 else ":" + str(node["campus_port"]))
        print("  %-10s  %-22s -> %-18s  %s" % (node["id"], entry, node["intranet_ip"], node["name"]))
    return 0


def _apply_ssh_overrides(fleet, args):
    defaults = fleet.setdefault("defaults", {})
    if getattr(args, "ssh_user", None):
        defaults["ssh_user"] = args.ssh_user
    if getattr(args, "ssh_key", None):
        defaults["ssh_key"] = args.ssh_key
    if getattr(args, "ssh_interval", None):
        defaults["interval"] = max(5, int(args.ssh_interval))
    if getattr(args, "ssh_timeout", None):
        defaults["connect_timeout"] = max(2, int(args.ssh_timeout))
    if getattr(args, "ssh_strict_host_key", None):
        defaults["strict_host_key"] = args.ssh_strict_host_key
    if getattr(args, "ssh_known_hosts", None):
        defaults["known_hosts"] = args.ssh_known_hosts
    return fleet


def run_serve(args):
    secret = (args.secret or "").strip()
    if not secret and not args.allow_anonymous and not args.ssh_config:
        print("错误：中心端缺少 PROBE_HUB_SECRET / --secret。", file=sys.stderr)
        print("可先执行：export PROBE_HUB_SECRET=$(openssl rand -hex 32)", file=sys.stderr)
        print("仅隔离测试时可显式加 --allow-anonymous。", file=sys.stderr)
        return 2
    try:
        if args.ssh_config:
            fleet = _apply_ssh_overrides(load_fleet(args.ssh_config), args)
            source = "ssh"
            mode = "ssh"
        elif args.fleet:
            fleet = load_fleet(args.fleet)
            source = "push"
            mode = "push"
        else:
            fleet = {"nodes": [], "defaults": {}}
            source = "push"
            mode = "push"
    except (OSError, ValueError) as exc:
        print("节点清单无效：%s" % exc, file=sys.stderr)
        return 2
    thresholds = merge_thresholds(_threshold_overrides(args))
    now = now_ts()
    store = Store(args.db)
    # Node changes made in the UI are persisted in SQLite and override the startup file.
    saved_nodes = store.get_setting("fleet_nodes")
    if isinstance(saved_nodes, list):
        try:
            fleet["nodes"] = normalize_fleet_nodes(saved_nodes)
        except ValueError as exc:
            print("已保存的节点清单无效，继续使用配置文件：%s" % exc, file=sys.stderr)
    for node in fleet.get("nodes", []):
        store.register_node(node, source=source, now=now, first_seen=now, last_seen=None)
    feishu_webhook = (getattr(args, "feishu_webhook", "") or "").strip()
    feishu_provider = getattr(args, "feishu_provider", "webhook") or "webhook"
    feishu_app_id = getattr(args, "feishu_app_id", "") or ""
    feishu_app_secret = getattr(args, "feishu_app_secret", "") or ""
    feishu_open_ids = getattr(args, "feishu_open_ids", "") or ""
    feishu_ready = bool(feishu_app_id and feishu_app_secret and feishu_open_ids) if feishu_provider == "app" else bool(feishu_webhook)
    settings_defaults = {
        "ssh_interval": fleet.get("defaults", {}).get("interval", 60),
        "feishu": {
            "enabled": feishu_ready,
            "provider": feishu_provider,
            "webhook": feishu_webhook,
            "secret": getattr(args, "feishu_secret", "") or "",
            "keyword": getattr(args, "feishu_keyword", "") or "",
            "min_severity": getattr(args, "feishu_min_severity", "warning") or "warning",
            "notify_resolved": not bool(getattr(args, "no_feishu_resolved", False)),
            "app_id": feishu_app_id,
            "app_secret": feishu_app_secret,
            "open_ids": feishu_open_ids,
        },
    }
    app = HubApp(store, secret=secret, thresholds=thresholds, admin_password=args.admin_password,
                 fleet=fleet, mode=mode, verbose=args.verbose, allow_anonymous=args.allow_anonymous,
                 settings_defaults=settings_defaults)
    try:
        server = create_server(app, args.host, args.port)
    except OSError as exc:
        print("无法监听 %s:%s：%s" % (args.host, args.port, exc), file=sys.stderr)
        app.shutdown()
        store.close()
        return 2
    maintenance = MaintenanceThread(app, interval=2.0, sample_days=max(1, args.retention_days),
                                   alert_days=max(1, args.alert_retention_days))
    maintenance.start()
    poller = None
    if mode == "ssh":
        # Always start the poller in SSH mode so nodes added later from the settings page are picked up.
        poller = SshPoller(store, fleet, app.thresholds, remote_source=build_remote_source(), log=app.log)
        app.poller = poller
        poller.start()
    actual_port = server.server_address[1]
    print("轻巡 · Intranet Probe v%s" % __version__, flush=True)
    print("模式: %s" % ("SSH 拉取（无 agent）" if mode == "ssh" else "主动上报（push agent）"), flush=True)
    print("面板: http://%s:%d" % (args.host, actual_port), flush=True)
    print("数据库: %s" % os.path.abspath(args.db), flush=True)
    if secret:
        probe_auth = "已开启"
    elif args.ssh_config:
        probe_auth = "仅 SSH 模式（未启用 push 写入）"
    else:
        probe_auth = "匿名（仅测试）"
    print("节点清单: %d 台预登记，探针认证: %s" % (len(fleet.get("nodes", [])), probe_auth), flush=True)
    print("面板认证: %s" % ("已启用多用户 Basic Auth（admin / viewer）" if app.auth_required else "开放模式（无用户；仅建议本机使用）"), flush=True)
    if app.notifier is not None:
        feishu_now = app.settings.get("feishu") or {}
        print("飞书通知: 已启用（最低级别 %s%s）" % (
            "警告" if feishu_now.get("min_severity", "warning") == "warning" else "严重",
            "，含恢复通知" if feishu_now.get("notify_resolved", True) else "，仅告警"), flush=True)
    if mode == "ssh":
        ssh_users = []
        for node in fleet.get("nodes", []):
            user = node.get("ssh_user") or fleet["defaults"].get("ssh_user") or "root"
            if user not in ssh_users:
                ssh_users.append(user)
        print("SSH 采集: 每 %s 秒；SSH 用户: %s" % (fleet["defaults"].get("interval"), " / ".join(ssh_users) or "root"), flush=True)
    elif not fleet.get("nodes"):
        print("提示: 可加 --fleet config/fleet.example.json 预登记清单节点。", flush=True)
    if args.host not in ("127.0.0.1", "localhost", "::1") and not app.auth_required:
        print("提示: 面板未启用用户认证，请仅监听可信内网，或设置 PROBE_ADMIN_PASSWORD 初始化管理员。", flush=True)
    interrupt = {"raised": False}
    def on_signal(signum, frame):
        interrupt["raised"] = True
        raise KeyboardInterrupt()
    if threading.current_thread() is threading.main_thread():
        try:
            signal.signal(signal.SIGTERM, on_signal)
            signal.signal(signal.SIGINT, on_signal)
        except (ValueError, OSError):
            pass
    exit_code = 0
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print("中心端异常退出：%s" % exc, file=sys.stderr)
        exit_code = 1
    finally:
        if poller is not None:
            poller.stop()
        maintenance.stop()
        app.shutdown()
        server.server_close()
        store.close()
    return exit_code


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    except Exception as exc:
        print("错误：%s" % exc, file=sys.stderr)
        if os.environ.get("PROBE_DEBUG"):
            traceback.print_exc()
        return 2
