# 轻巡 · Intranet Probe

面向**校园网端口映射 + 机房内网**场景的轻量服务器资源探针：Python 3.8+ 纯标准库实现，**无 pip 依赖、无前端构建、无外网 CDN**，支持多台 Linux 节点及外部节点，适合校园内网 / 端口映射场景。

## 它是什么

示例清单共 12 个节点（11 台 dcn 主机 + 1 台外部节点），全部使用 RFC 5737 文档地址与占位用户名：

- 校园网直连：`192.0.2.11 / .12 / .13` → 机房内网 `198.51.100.11–13/24`
- 校园网端口映射：`192.0.2.20:10105–10112` → 机房内网 `198.51.100.21–28/24`
- 外部节点：`serv00` → `node.example.com:22`，SSH 用户 `probe`

> 真实节点清单请复制 [config/fleet.example.json](config/fleet.example.json) 为 `config/fleet.dcn.json` 后填写；该文件已被 `.gitignore` 忽略，不会提交到 GitHub。`config/fleet.demo.json` 是 12 节点演示清单（仅含 RFC 5737 文档占位地址）。

“轻巡”把这些映射写成一份可版本化的节点清单，并提供一个**中心端 + 探针**的小型监控系统：

| 能力 | 实现 |
|---|---|
| 资源指标 | CPU 总利用率、逐核利用率、内存、Swap、文件系统容量、磁盘读/写吞吐、网络收/发吞吐、Load 1/5/15、运行时间、Top 进程 |
| 历史与趋势 | SQLite 存储，默认保留 7 天；面板支持 1 小时 / 6 小时 / 24 小时 / 7 天趋势，约 120 个降采样点 |
| 告警 | CPU / 内存 / 磁盘 / Load / 离线五类规则；阈值集中判定；同节点同规则去重；恢复自动归档 |
| 采集方式 | **推荐**：每节点运行 push agent，主动出站上报；**可选**：中心端用 SSH 拉取，无需在远端落盘安装；**演示**：内置 11 节点模拟器 |
| 面板 | 总览、节点卡片与筛选、节点详情、接入映射台账、告警中心；响应式，支持手机宽度 |
| 安全 | 每节点独立 HMAC 令牌（agent 不持有主密钥）、多用户面板登录（admin / viewer）、PBKDF2 密码哈希、CSP、静态路径穿越防护、请求体大小限制 |
| 运维 | systemd unit、环境变量示例、Nginx HTTPS 反向代理示例、按节点批量生成环境文件脚本 |

> 调研和参考来源见 [docs/research.md](docs/research.md)。本项目为独立实现，没有复制参考项目源码。

## 一分钟体验

只需要 Python 3.8+（无需安装任何包）：

```bash
python3 probe.py demo --port 8787
```

浏览器打开 <http://127.0.0.1:8787>。演示模式启动时重建 `.data/demo.db`，内置 11 台模拟的 dcn Linux 节点（不含 serv00）、7 天历史和实时漂移：

- 10 台在线、1 台离线（`dcn12`）
- CPU 严重告警（`dcn7`）、内存偏高（`dcn2`）、磁盘偏高（`dcn10`）、节点离线（`dcn12`）
- 另有 2 条已恢复的历史告警

演示只影响本地 `.data/demo.db`，不会连接或修改任何真实服务器。

## 架构

![轻巡架构图](docs/architecture.svg)

### 路径 A：push agent（推荐，默认）

```text
服务器上的 probe.py agent  ──出站 HTTP POST /api/ingest──▶  中心端 :8787  ──▶  SQLite + 中文面板
```

- 中心端不需要能够拨入服务器；跨 NAT 的端口映射只用于资产台账或 SSH 运维。
- agent 直接读取 `/proc`、`/sys`、`statvfs`，按间隔用 `urllib` POST 指标。
- 每个 agent 只拿到**自己节点**的令牌；主密钥只保存在中心端。
- 中心端内置 12 个节点清单的情况下，即使某台还没部署 agent 或采集未完成，也会先显示为“离线 / 等待首次上报”。

### 路径 B：SSH 拉取（免安装，可选）

```text
中心端  ──SSH（使用用户提供的入口 IP:端口）──▶  远端 python3 -  ◀── 同一份 collector 代码（经 stdin 管道）
```

中心端通过 `config/fleet.demo.json` 里的校园网入口和端口主动拨入，把 `collector.py` 源码直接交给远端 `python3 -` 执行，输出 JSON。远端不需要复制文件、不需要常驻 agent，也不要求中心端能接收上报；但要求中心端已配置免密 SSH 私钥、远端有 `python3`，并且接受第一次连接的主机密钥。

### 路径 C：demo（验收 / 展示）

不连接任何真实主机，使用 11 台模拟 Linux 节点驱动完整后端、告警、SQLite 与前端。适合先体验或改界面前预览。

## 接入清单

演示清单：[config/fleet.demo.json](config/fleet.demo.json)（12 个节点的占位示例）。空白单节点模板：[config/fleet.example.json](config/fleet.example.json)。真实节点清单放在本地 `config/fleet.dcn.json`（已被 `.gitignore` 忽略，不提交）。`campus_port` 按 SSH 入口理解（直连默认 22，端口映射为 10105–10112）。

| 节点 | 校园网入口 | 机房内网 | 分组 | SSH 用户 |
|---|---|---|---|---|
| `dcn1` | `192.0.2.11` | `198.51.100.11/24` | 校园直连 | probe |
| `dcn2` | `192.0.2.12` | `198.51.100.12/24` | 校园直连 | probe |
| `dcn3` | `192.0.2.13` | `198.51.100.13/24` | 校园直连 | probe |
| `dcn5` | `192.0.2.20:10105` | `198.51.100.21/24` | 端口映射 | probe |
| `dcn6` | `192.0.2.20:10106` | `198.51.100.22/24` | 端口映射 | probe |
| `dcn7` | `192.0.2.20:10107` | `198.51.100.23/24` | 端口映射 | probe |
| `dcn8` | `192.0.2.20:10108` | `198.51.100.24/24` | 端口映射 | probe |
| `dcn9` | `192.0.2.20:10109` | `198.51.100.25/24` | 端口映射 | probe |
| `dcn10` | `192.0.2.20:10110` | `198.51.100.26/24` | 端口映射 | probe |
| `dcn11` | `192.0.2.20:10111` | `198.51.100.27/24` | 端口映射 | probe |
| `dcn12` | `192.0.2.20:10112` | `198.51.100.28/24` | 端口映射 | probe |
| `serv00` | `node.example.com` | `node.example.com` | 外部服务器 | probe |

校验清单：

```bash
python3 probe.py check-fleet --config config/fleet.demo.json
```

> 说明：使用主动上报时，`campus_port` 仅是台账字段，不需要真的能连上；使用 SSH 拉取时才会实际拨入。

> 节点在所有列表和 API 中按自然数字顺序排列：`dcn1, dcn2, ..., dcn12, serv00`（不是字典序的 dcn1、dcn10、dcn11…）。
>
> 节点标识现在统一为 `dcnX`，节点 ID 与显示名一致。旧版数据库在首次启动时会自动迁移旧节点编号，历史样本与告警随节点保留；旧版 agent 必须用新节点 ID 重新生成环境文件和令牌。
>
> **说明**：`node.example.com`、`probe` 及所有 IP 都是占位值；`serv00` 仅作为外部节点的示例 ID，可按需替换或删除。当前采集器依赖 Linux 的 `/proc`、`/sys`，非 Linux 系统（如 FreeBSD）需要单独适配。

## 生产部署（Ubuntu 20.04 + systemd）

下面命令假定仓库在当前目录，**中心端与所有节点安装相同代码**（只读代码目录，无需虚拟环境）。请先选定一台始终在线、且所有服务器都能访问的校内主机作为中心端（可以是任一节点，也可以是管理机）。

### 0. 放置代码并生成主密钥

在中心端执行：

```bash
sudo install -d -m 755 /opt/qingxun-probe
sudo cp -r probe.py probe_app config scripts README.md /opt/qingxun-probe/
sudo install -d /etc/qingxun-probe
openssl rand -hex 32
```

最后一条命令的输出就是 `PROBE_HUB_SECRET`：只留在中心端，不发给 agent。后续的 `PROBE_ADMIN_PASSWORD` 换成自己的初始管理员密码（首次启动创建 `admin` 账号；之后可在面板「设置 → 用户与权限」里改密码和添加普通用户）。下发到各 agent 的 `PROBE_NODE_TOKEN` 由主密钥派生，**不会把主密钥发出去**。

### 1. 启动中心端

```bash
id -u qingxun >/dev/null 2>&1 || sudo useradd --system --home-dir /var/lib/qingxun-probe --shell /usr/sbin/nologin qingxun
sudo install -d -o qingxun -g qingxun -m 750 /var/lib/qingxun-probe
sudo install -d -m 755 /etc/qingxun-probe
sudo cp deploy/hub.env.example /etc/qingxun-probe/hub.env
sudo chmod 600 /etc/qingxun-probe/hub.env
sudo chown root:root /etc/qingxun-probe/hub.env
```

编辑 `/etc/qingxun-probe/hub.env`（`sudo nano` 或 `sudoedit`），至少替换 `PROBE_HUB_SECRET` 与 `PROBE_ADMIN_PASSWORD`，把 `PROBE_DB` 保持为 `/var/lib/qingxun-probe/probe.db`。把 `config/fleet.example.json` 复制为本地 `config/fleet.dcn.json` 并填入真实节点（该文件已被 `.gitignore` 忽略）；默认内容见 [deploy/hub.env.example](deploy/hub.env.example)：

```dotenv
PROBE_HOST=0.0.0.0
PROBE_PORT=8787
PROBE_DB=/var/lib/qingxun-probe/probe.db
PROBE_HUB_SECRET=替换为 openssl rand -hex 32 的结果
PROBE_ADMIN_PASSWORD=替换为强密码
PROBE_FLEET=/opt/qingxun-probe/config/fleet.dcn.json
```

安装并启动 systemd unit：

```bash
sudo cp deploy/qingxun-probe-hub.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now qingxun-probe-hub
sudo systemctl status qingxun-probe-hub --no-pager
curl -s http://127.0.0.1:8787/api/health
```

浏览器访问 `http://<中心端IP>:8787`，用户名 `admin`、密码为首次启动时设置的 `PROBE_ADMIN_PASSWORD`；之后的管理员/普通用户密码以数据库为准。

注意：

- 不用 systemd 时，可前台运行 `python3 probe.py serve --host 0.0.0.0 --fleet config/fleet.dcn.json`（密钥、密码与清单均可通过环境变量或参数提供）。
- `PROBE_HOST=0.0.0.0` 会监听所有网卡；请用防火墙只放行这些节点/管理网段到 `8787`，或用 Nginx HTTPS 反向代理并改回 `PROBE_HOST=127.0.0.1`（见 [deploy/nginx.conf.example](deploy/nginx.conf.example)）。
- HTTP Basic 本身不加密；跨越不可信网络时请使用 HTTPS 或校园 VPN。

### 2. 生成每节点独立环境文件并部署 agent

在中心端（或持有主密钥的管理机）上执行：

```bash
export PROBE_HUB_SECRET='替换成中心端的主密钥'
python3 scripts/render_agent_envs.py --hub http://198.51.100.21:8787 --outdir deploy/generated
ls -l deploy/generated
```

把 `--hub` 改成每台服务器都能访问的中心端地址。会得到 `dcn1.env`、`dcn5.env` … 共 12 份文件（含 `serv00.env`）；每个文件只有自己的 `PROBE_NODE_TOKEN`，**没有主密钥**。`deploy/generated/` 已写入 `.gitignore`。环境文件的关键字段：

```dotenv
PROBE_HUB=http://198.51.100.21:8787
PROBE_NODE_TOKEN=每个节点各自的令牌
PROBE_NODE_ID=dcn5
PROBE_NODE_NAME=dcn5
PROBE_GROUP=端口映射
PROBE_CAMPUS_HOST=192.0.2.20
PROBE_CAMPUS_PORT=10105
PROBE_INTRANET_IP=198.51.100.21/24
PROBE_INTERVAL=60
```

把代码、unit 和这个节点的环境文件分别送到对应服务器（以 `dcn5` 为例；没有批量 SSH 工具时可以逐台 scp，下面是在 `dcn5` 上执行）：

```bash
sudo install -d -m 755 /opt/qingxun-probe
sudo install -d -m 755 /etc/qingxun-probe
sudo cp -r /path/to/probe.py /path/to/probe_app /opt/qingxun-probe/
sudo cp /path/to/dcn5.env /etc/qingxun-probe/agent.env
sudo chmod 600 /etc/qingxun-probe/agent.env
sudo cp /path/to/deploy/qingxun-probe-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now qingxun-probe-agent
sudo systemctl status qingxun-probe-agent --no-pager
journalctl -u qingxun-probe-agent -f
```

每台服务器都要使用**对应节点**的环境文件（`PROBE_NODE_ID` 与清单一致）。agent 只读主机信息，不写磁盘；systemd unit 使用 `DynamicUser=yes`、`ProtectSystem=strict` 等收紧权限。若系统开启了 `hidepid`，非 root 可能看不到其他用户进程的 Top 明细（CPU/内存/磁盘等核心指标不受影响），可按需调整 `/proc` 挂载或 unit 用户。

单台排障可以直接读取环境文件后运行（避免在命令行输入密钥）：

```bash
sudo bash -c 'set -a; . /etc/qingxun-probe/agent.env; set +a; /usr/bin/python3 /opt/qingxun-probe/probe.py agent --once'
```

成功时日志应有 `首次上报成功（HTTP 202）`，面板的总览/节点页出现该节点。

### 3. 可选的 SSH 拉取模式（不部署 agent）

当已经能通过校园网入口和端口映射 SSH 到每台机器，且不想在节点上放 agent 时：

1. 在中心端为 `qingxun` 用户生成密钥，并把公钥加入各节点 `ssh_user` 对应用户的 `~/.ssh/authorized_keys`。示例清单统一使用占位用户 `probe`，请按实际 SSH 用户名修改：

   ```bash
   sudo install -d -o qingxun -g qingxun -m 700 /var/lib/qingxun-probe/.ssh
   sudo -u qingxun ssh-keygen -t ed25519 -N "" -f /var/lib/qingxun-probe/.ssh/id_ed25519
   sudo cat /var/lib/qingxun-probe/.ssh/id_ed25519.pub
   ```

2. 手工验证某一台免密登录与远端 `python3` 可用（以 `192.0.2.20:10105` 为例，整条命令写在一行）：

   ```bash
   sudo -u qingxun ssh -p 10105 -i /var/lib/qingxun-probe/.ssh/id_ed25519 -o BatchMode=yes dcn5@192.0.2.20 'python3 --version'
   ```

   首次确认主机指纹后，`known_hosts` 会保存在 `qingxun` 用户的家目录（`/var/lib/qingxun-probe/.ssh/known_hosts`）。

3. 编辑 `/etc/qingxun-probe/hub.env`：注释 `PROBE_FLEET`，启用 SSH 配置，并重启 hub：

   ```dotenv
   # PROBE_FLEET=/opt/qingxun-probe/config/fleet.dcn.json
   PROBE_SSH_CONFIG=/opt/qingxun-probe/config/fleet.dcn.json
   # 请在本地节点清单中逐节点填写真实 ssh_user（示例统一为 probe）
   PROBE_SSH_KEY=/var/lib/qingxun-probe/.ssh/id_ed25519
   PROBE_SSH_INTERVAL=60
   PROBE_SSH_STRICT_HOST_KEY=yes
   # 可选：单独指定 known_hosts 文件
   # PROBE_SSH_KNOWN_HOSTS=/var/lib/qingxun-probe/.ssh/known_hosts
   ```

   ```bash
   sudo systemctl restart qingxun-probe-hub
   journalctl -u qingxun-probe-hub -f
   ```

4. 临时测试也可以不经过 systemd：

   ```bash
   python3 probe.py serve --host 127.0.0.1 --ssh-config config/fleet.dcn.json --ssh-key ~/.ssh/qingxun_probe_ed25519 --admin-password '替换为强密码' --ssh-strict-host-key yes
   ```

SSH 模式下中心端会并发拉取清单中的 12 个节点（最多 16 个并发），默认 60 秒一轮（分钟级）；单台失败只记录到该节点的 `last_error`，不会阻断其他节点。能连上 SSH 但采集失败的节点会在详情页显示错误原因，并在超过离线窗口后进入离线告警。

### 4. 用 Windows 电脑作为中心端（SSH 拉取）

可以。你的电脑只需要**主动出站** SSH 到清单中的现有入口，不必在服务器上安装 agent，也不必开放电脑的入站端口。项目中心端可在 Windows 上直接运行，前提是 Python 3.8+ 和 Windows 自带的 OpenSSH 客户端（`ssh.exe`）。本仓库不包含 Windows 服务安装脚本；先手动运行确认无误，再用“任务计划程序”设为登录后启动。

PowerShell 示例（先 `cd` 到解压后的项目目录）：

```powershell
# 1. 只用一把独立的监控密钥，不要复用个人登录密钥
ssh-keygen -t ed25519 -C "qingxun-probe" -f "$env:USERPROFILE\.ssh\qingxun_probe_ed25519"
# 把 .pub 公钥加入各服务器上对应 SSH 用户的 authorized_keys（示例为 probe）；见接入清单

# 2. 逐台手工验证；此时不要加 BatchMode，首次要核对并确认主机指纹
ssh -p 10105 -i "$env:USERPROFILE\.ssh\qingxun_probe_ed25519" dcn5@192.0.2.20 "python3 --version"
ssh -i "$env:USERPROFILE\.ssh\qingxun_probe_ed25519" dcn1@192.0.2.11 "python3 --version"
# ... 其余 9 个入口同理；确认后主机指纹会写入默认 ~/.ssh/known_hosts

# 3. 启动中心端：只监听本机 127.0.0.1；面板密码用环境变量传入
$env:PROBE_ADMIN_PASSWORD = "替换为强密码"
python probe.py serve `
  --host 127.0.0.1 --port 8787 `
  --ssh-config config/fleet.dcn.json `
  --ssh-key "$env:USERPROFILE\.ssh\qingxun_probe_ed25519" `
  --ssh-interval 60 --offline-after 180 `
  --ssh-strict-host-key yes
```

示例清单逐节点写入 `ssh_user`（示例统一为 `probe`，请改成实际监控账号），启动时**不需要也不应该再传 `--ssh-user probe`**；`--ssh-user` 只是没有逐节点用户时的兜底值。

然后浏览器打开本机 `http://127.0.0.1:8787`。如尚未完成第 2 步的指纹确认，先去掉 `--ssh-strict-host-key yes`，或先手工补全 `known_hosts`；否则所有节点都会因主机密钥未知而采集失败。若想使用单独的 known_hosts 文件，可额外加 `--ssh-known-hosts "$env:USERPROFILE\.ssh\qingxun_probe_known_hosts"`，并在第 2 步的手工连接中也加上同一选项。

**开销与可用性**：默认 60 秒 × 12 个节点 = 每分钟 12 次短 SSH 会话（约每小时 720 次）；每次会做密钥握手、启动一次远端 `python3` 并等待约 0.55 秒做两次 `/proc` 采样。这个量级对当前集群很轻，但比常驻 agent 多出 SSH 握手与服务器 `auth.log` 记录。页面的自动刷新也改成了每 60 秒一次。需要更高实时性时可显式设为 `--ssh-interval 30 --offline-after 90`，会话数会翻倍，不建议低于 30 秒；并让电脑接电时不进入睡眠——电脑休眠/断网期间不会采样，超过离线窗口会触发离线告警，历史曲线也会出现缺口。

**安全要点**：

- **最小权限**：示例清单使用占位账户 `probe`，请改成实际的最小权限监控账户并修改对应节点的 `ssh_user`。只把公钥放进该账户的 `authorized_keys`，不要使用 root。Ubuntu 20.04 的 `/proc` 默认允许非 root 读取；若启用了 `hidepid`，非 root 的 Top 进程可能不完整，但 CPU/内存/磁盘等核心指标不受影响。
- **限制这把钥匙**：在 `authorized_keys` 该行前加 `restrict`（等价于关闭 PTY、端口转发、agent/X11 转发）；如果电脑在校内网的源 IP 固定，可再加 `from="电脑的校内IP"`。不要把公钥加到 root 或带 sudo 的个人账户，除非你接受电脑失陷即等于全部节点失陷。
- **主机密钥**：SSH 实现会通过已核对过的 `known_hosts` 校验服务器；启用 `PROBE_SSH_STRICT_HOST_KEY=yes` 后，未知或变化的主机密钥会直接拒绝。首次手工连接时请通过可信渠道核对服务器指纹，不要盲目接受。
- **面板与密钥文件**：中心端只监听 `127.0.0.1`，不要改成 `0.0.0.0` 或把 8787 映射到公网。私钥只保存在你的 Windows 账户目录并限定 ACL；建议设置独立密钥口令或至少在电脑丢失时立即从全部服务器删除对应公钥。
- **被控端边界**：SSH 拉取的实现是通过 `ssh ... python3 -` 把采集代码从 stdin 交给远端执行；如果电脑或私钥被盗，攻击者可利用这把钥匙以该 SSH 用户执行任意 Python。这正是必须使用低权限专用账户和 `restrict` 的原因；如果威胁模型更严格，可在此基础上增加 forced-command 白名单，而不要直接用 root。
- **网络面**：SSH 模式不需要做任何入站端口映射，也不要将 22 或 8787 暴露到公网；使用校园 VPN/内网访问即可。

## 设置页（浏览器内管理）

登录面板后，左下角新增 **设置** 页，可以完成以下操作，全部保存后立即生效并写入 `.data/probe.db`（SQLite）的 `settings` 表，重启后继续生效：

- **节点管理**：查看所有节点并「移除」；展开「添加服务器」填写节点 ID、显示名、分组、入口主机/IP、SSH 端口、内网地址/标签、SSH 用户后添加。SSH 模式下新增节点下一轮轮询即加入，移除节点会停止轮询并删除它的历史样本和告警；面板保存的节点清单在下次启动时优先于 `config/fleet.*.json`。
- **飞书告警通知**：支持两种通道——群「自定义机器人（Webhook）」与企业「自建应用机器人（推荐，可单聊）」；可设置启用/停用、对应凭据、关键词、最低推送级别、是否推送恢复，并可「发送测试消息」或「清除飞书配置」。Webhook、签名密钥和 App Secret **不会在页面或 API 中回显明文**，只显示“已配置”；输入框留空表示保持原值。
- **采集与告警阈值**：SSH 轮询间隔、CPU/内存/磁盘/Load 的警告/严重阈值、离线判定秒数。保存后阈值立刻用于告警判定，轮询间隔在下一轮循环生效。
- **用户与权限**（仅管理员可见）：创建管理员/普通用户、修改角色与启用状态、重置密码、删除用户；普通用户登录后只读。

所有页面和读接口需要登录（admin 或 viewer 都可查看）；设置页的写操作（`PUT /api/settings`、`POST /api/nodes`、`DELETE /api/nodes/<id>`、`POST /api/settings/test`、`POST/PUT/DELETE /api/users*`）仅 **admin 管理员**可调用，并要求请求头 `X-Requested-With: qingxun-probe` 作为跨站请求防护。未创建任何用户且未提供初始管理员密码时为本机开放模式（向后兼容，仅建议在可信本机使用）。

## 用户与权限（管理员 / 普通用户）

中心端支持**多用户账号**，角色分两级：

| 角色 | 能做什么 |
|---|---|
| `admin` 管理员 | 查看全部监控；修改设置（节点、飞书通知、阈值、轮询间隔）；添加/删除节点；管理面板用户（创建用户、修改角色、启用/停用、重置密码、删除用户） |
| `viewer` 普通用户（只读） | 查看总览、节点、节点详情、接入映射、告警；读取设置状态。不能修改任何设置、增删节点或访问用户列表（API 返回 403，页面不显示设置入口） |

**首次启用**：在 `PROBE_ADMIN_PASSWORD` 环境变量或 `--admin-password` 参数中设置一个强密码。首次启动且数据库还没有用户时，会创建管理员账号 `admin`（用户名固定），密码经 PBKDF2-SHA256 加盐哈希后存入 `users` 表。**此后环境变量里的密码不再生效**，改密码、添加普通用户都在面板 **设置 → 用户与权限** 中完成。若未设置初始密码且数据库没有用户，则保持旧版开放模式（仅建议本机使用）。

**在页面管理用户**（管理员）：

- 「添加用户」填写用户名、初始密码（至少 8 位）、角色（普通用户 / 管理员）
- 点某行的「修改」可改角色、启用/停用、重置密码；「删除」立即删除账号
- 系统会阻止删除当前登录账号、禁用/降级当前登录账号、以及删除或停用最后一个启用的管理员，避免把自己锁在外面
- 用户列表不返回密码哈希；管理员重置密码后，对方旧密码立即失效

> 浏览器会对 HTTP Basic Auth 凭证做缓存：如需从管理员切换到普通用户（或反过来），请关闭所有该面板的窗口/标签后重新打开，或使用浏览器的无痕窗口。

用户管理 API（仅管理员，写操作需 `X-Requested-With: qingxun-probe`）：`GET /api/me`（当前账号与角色）、`GET /api/users`、`POST /api/users`、`PUT /api/users/<id>`、`DELETE /api/users/<id>`。

## 启动参数说明（serve）

| 参数 | 作用 | 说明与建议 |
|---|---|---|
| `--host 127.0.0.1` | 监听地址 | SSH 拉取只用本机浏览器看时保持 `127.0.0.1`，不暴露给局域网。改成 `0.0.0.0` 会开放面板和 API；仅 push 模式且可信网段内有必要时使用 |
| `--port 8787` | 监听端口 | 被占用时换一个端口，例如 `--port 8788`，浏览器地址同步修改 |
| `--ssh-config config/fleet.demo.json` | 启用 SSH 拉取模式并加载节点清单 | 按清单逐节点拨入，不启用 push 写入。演示清单为 `config/fleet.demo.json`，真实环境请使用本地 `config/fleet.dcn.json`（被 `.gitignore` 忽略） |
| `--ssh-user probe` | 未逐节点配置 `ssh_user` 时的默认用户名 | 推荐在节点清单中逐节点配置真实 `ssh_user`（示例为 `probe`），逐节点用户优先；`--ssh-user` 只是兜底值 |
| `--ssh-key "$env:USERPROFILE\\.ssh\\qingxun_probe_ed25519"` | 指定 SSH 私钥 | Windows PowerShell 中 `$env:USERPROFILE` 会展开为当前用户目录。专用密钥只授权给监控账户；Linux 中心端用对应路径覆盖即可 |
| `--ssh-interval 30` | 覆盖 SSH 轮询间隔（秒） | 旧命令是 30 秒；不写时由清单 `defaults.interval` 决定，当前默认 **60 秒**。要分钟级刷新就删除此项或写 `--ssh-interval 60` |
| `--offline-after 90` | 超过多少秒没有新采样就判定离线（秒） | 全局阈值，不写时默认 **180 秒**。必须明显大于轮询间隔，建议至少 3 倍：30 秒轮询配 90 秒，60 秒轮询配 180 秒 |
| `--ssh-strict-host-key yes` | 严格校验 SSH 主机密钥 | 建议保留。它要求所有入口都已写入 `known_hosts`；缺失时先手工 SSH 确认指纹（出现 `Host key verification failed` 就是缺少或变更主机密钥） |
| `--ssh-known-hosts <文件>` | 指定 known_hosts 文件（可选） | 只用于固定一个专用的 known_hosts，不与个人 SSH 配置混用。例如 `$env:USERPROFILE\\.ssh\\qingxun_probe_known_hosts` |
| `--db .data/probe.db` | SQLite 数据库路径（可选） | 默认 `.data/probe.db`；可用 `--db` 指定独立数据库进行测试，不影响正式数据 |
| `--admin-password`（或 `PROBE_ADMIN_PASSWORD`） | **首次启动**时创建初始管理员 `admin` 的密码；已有用户后忽略此项 | 推荐用环境变量传入，避免出现在命令行历史里；初始管理员创建后，在面板「用户与权限」中改密码、添加 viewer/admin |

旧命令中的 `--ssh-user probe` 和 `--ssh-interval 30 --offline-after 90` 来自早期版本；当前推荐的全量启动方式是：

```powershell
$env:PROBE_ADMIN_PASSWORD = "替换为强密码"
python probe.py serve `
  --host 127.0.0.1 --port 8787 `
  --ssh-config config/fleet.dcn.json `
  --ssh-key "$env:USERPROFILE\.ssh\qingxun_probe_ed25519" `
  --ssh-interval 60 --offline-after 180 `
  --ssh-strict-host-key yes
```

## 界面与性能优化

**布局**：总览压缩了页头、KPI 条和卡片留白，资源趋势与告警卡片更紧凑，节点矩阵在首屏就可见；节点详情改为「指标条 + 左侧主内容（趋势、文件系统、进程）+ 右侧档案（系统信息、核心负载）」，返回与时间范围放在同一行，宽屏下核心指标、趋势和系统信息可同时看到。窄屏下自动折叠为单列，并隐藏次要列以保持表格可读。可运行 `python3 probe.py demo` 在本地查看完整界面。

**性能**（本地 11 节点、7 天、60 秒采样，共 110,881 条样本；Windows + Python 3.12；命令 `python3 scripts/bench.py --days 7 --repeats 5`，中位数）：

| 读取场景 | 优化前 | 优化后 | 提升 |
|---|---:|---:|---:|
| 总览 1 小时 | 20.27 ms | 1.27 ms | 约 16× |
| 总览 6 小时 | 23.78 ms | 2.70 ms | 约 9× |
| 总览 24 小时 | 34.72 ms | 3.32 ms | 约 10× |
| 总览 7 天 | 151.00 ms | 15.72 ms | 约 10× |
| 节点详情 1 小时 | 10.17 ms | 0.80 ms | 约 13× |
| 节点详情 7 天 | 19.34 ms | 3.24 ms | 约 6× |
| 全部告警 | 0.38 ms | 0.19 ms | 约 2× |

主要手段：

- SQLite 增加 `(node_id, id)` 最新样本索引与覆盖序列聚合索引，24 小时/7 天趋势改走 5 分钟 `sample_rollup` 预聚合；开启 `temp_store=MEMORY`、64 MB 缓存与 256 MB mmap；
- 去掉 `nav_counts` 中重复的离线扫描；SSH 轮询并发从 8 提到 16，12 个节点可同轮完成；
- HTTP 改为 HTTP/1.1 keep-alive，对 JSON/JS/CSS 启用 gzip（总览 JSON 16.4 KB → 3.5 KB，`app.js` 78.6 KB → 20.8 KB）；静态文件在内存缓存并支持 `ETag`/`304` 条件请求（命中返回 0 字节正文）。


## 飞书告警通知

中心端支持把**告警触发**和**告警恢复**通过飞书群「自定义机器人」推送到群里；使用后台队列异步发送，不阻塞采集和 HTTP 请求。支持**群自定义机器人（Webhook）**和**企业自建应用机器人（推荐，可单聊，不用拉群）**两种通道。**推荐直接在面板左下「设置」页选择通道、填写凭据并测试**，保存后立即生效并写入 SQLite，无需改环境变量或重启；下面的环境变量/CLI 方式仅作为首次启动时的初始默认值（在设置页保存过后，数据库里的设置优先于环境变量和配置文件）。

### 方式一：群自定义机器人（Webhook）

1. 在飞书客户端打开目标群 → 右上角更多 / 设置 → **群机器人** → 添加机器人 → **自定义机器人**，复制 Webhook 地址（形如 `https://open.feishu.cn/open-apis/bot/v2/hook/...`）。
2. 在机器人的「安全设置」里建议启用**签名校验**（把密钥填到 `PROBE_FEISHU_SECRET`），或使用**自定义关键词**（例如关键词设为 `轻巡`，同时把 `PROBE_FEISHU_KEYWORD` 设为 `轻巡`，通知标题会以它开头）。不要把无保护措施的 Webhook 暴露在公开仓库或聊天记录中。
3. 先在 PowerShell 里设置环境变量并发一条测试消息：

   ```powershell
   $env:PROBE_FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/替换为你的地址"
   # 如果机器人启用了签名校验，再设置；未启用的不要设
   $env:PROBE_FEISHU_SECRET = "替换为签名密钥"
   python probe.py notify-test
   ```

   群里出现一张「飞书通知测试」卡片即配置成功。也可以直接用 `--webhook` / `--secret` / `--keyword` 参数运行 `notify-test`。

4. 用同样的环境变量启动中心端即可（systemd 部署则写进 `/etc/qingxun-probe/hub.env`，见上方环境变量示例）：

   ```powershell
   python probe.py serve --ssh-config config/fleet.dcn.json --ssh-key "$env:USERPROFILE\\.ssh\\qingxun_probe_ed25519" --ssh-interval 60 --offline-after 180 --ssh-strict-host-key yes
   ```

   日志出现 `飞书通知: 已启用` 即生效；不设置 `PROBE_FEISHU_WEBHOOK` 就不启用，不影响其他功能。

### 方式二：企业自建应用机器人（推荐，可单聊，不需要拉群）

适合想把告警直接发给个人、不建群的情况。实现使用飞书开放平台「发送消息」接口（`POST /open-apis/im/v1/messages?receive_id_type=open_id`，`msg_type=interactive`），用自建应用的 `tenant_access_token` 发消息。

1. 登录 [飞书开放平台](https://open.feishu.cn/app)，创建**企业自建应用**。
2. 在「添加应用能力」中开启 **机器人**。
3. 在「权限管理」申请应用身份权限，开启以下**任意一个**即可：`im:message:send_as_bot`（以应用身份发消息，推荐）或 `im:message`（获取与发送单聊、群组消息）。
4. 在「版本管理与发布」创建版本并发布，确保目标用户处于应用的**可用范围**内；发布后用户可在飞书搜索该应用并发起单聊，或由本项目用 `open_id` 直接发送。
5. 在「凭证与基础信息」复制 **App ID**、**App Secret**。
6. 获取自己的 **open_id**（格式 `ou_...`，同一用户在不同应用下 open_id 不同；需要用本应用的凭证查）：
   - 最简单：用 API Explorer / curl 调通讯录接口（需要相应通讯录权限），例如先换取 `tenant_access_token`，再按邮箱/手机号/`user_id` 查询用户；
   - 或先给机器人发一条消息并配置事件订阅，从事件里拿到发送者的 `open_id`；
   - 也可以在飞书开放平台「API Explorer」中调用「获取用户信息」相关接口获取。
7. 打开本项目面板的 **设置 → 飞书告警通知**：通知通道选择「自建应用机器人（推荐 · 可单聊）」，填写 App ID、App Secret、接收人 open_id（多人用英文逗号分隔），勾选「启用飞书通知」并保存；点击「发送测试消息」验证。

对应的环境变量（仅首次启动默认值；在设置页保存后以数据库为准）：

| 变量 | 说明 |
|---|---|
| `PROBE_FEISHU_PROVIDER` | `webhook`（群自定义机器人，默认）或 `app`（自建应用机器人） |
| `PROBE_FEISHU_APP_ID` / `PROBE_FEISHU_APP_SECRET` | 自建应用凭证（App Secret 等价于敏感密钥） |
| `PROBE_FEISHU_OPEN_IDS` | 接收单聊的用户 open_id，多个用逗号分隔 |
| `PROBE_FEISHU_CA_BUNDLE` / `PROBE_CA_BUNDLE` | 可选：自定义 HTTPS 根证书 PEM 路径（用于企业代理或 Python 缺少 CA 包的环境） |
| `PROBE_FEISHU_PROXY` | 可选：显式指定飞书请求的 HTTP(S) 代理；不设置时直连（忽略系统代理） |

命令行等价参数：`--feishu-provider app --feishu-app-id cli_xxx --feishu-app-secret xxx --feishu-open-ids ou_xxx,ou_yyy`；`notify-test` 同样支持这些参数。发送到多个 open_id 时会逐个尝试，任一失败会在日志中报告对应 open_id 与飞书错误码；`tenant_access_token` 会在进程内缓存（提前 5 分钟刷新），token 失效时自动刷新重试。

常见问题：
- 报 `230027 Lack of necessary permissions`：应用未申请 `im:message:send_as_bot` / `im:message` 权限，或应用版本尚未发布生效；
- 报权限或用户不可达：确认目标用户在应用的可用范围内，open_id 是**同一个应用**下的用户 open_id；
- 报 `open_id` 格式错误：只支持 `ou_` 开头的用户 open_id，本机设置页会直接校验。

### HTTPS 根证书与代理（Windows / 内网代理）

飞书接口使用 HTTPS 并强制校验证书，不会跳过 TLS 校验。部分 Windows Python（例如本机通过 MSYS2 UCRT64 安装的 Python）自带的 `etc/ssl/certs` 目录为空，会报 `CERTIFICATE_VERIFY_FAILED ... self-signed certificate in certificate chain`。程序会自动在 `SSL_CERT_FILE`、`REQUESTS_CA_BUNDLE`、`CURL_CA_BUNDLE`、Python 安装同级的 MSYS2 `usr/ssl/certs/ca-bundle.crt` 以及常见 Linux CA 路径中寻找可用的根证书包。

如果电脑通过会做 HTTPS 解密的公司/校园代理访问外网，请把代理的根证书（PEM 格式）保存到本地文件，并设置 `PROBE_FEISHU_CA_BUNDLE=D:\path\to\corp-root-ca.pem`（或 `PROBE_CA_BUNDLE`）后重启中心端；不要关闭证书校验。

飞书请求默认**直连**（不走 Windows 系统代理/注册表代理，因为本机 Clash 等系统代理可能让 urllib 卡住）。如果你确实需要通过 HTTP 代理访问外网，请设置 `PROBE_FEISHU_PROXY=http://127.0.0.1:7897`（按实际代理地址填写）后再重启。

### 行为与可选参数

- 默认**警告和严重**告警都发送，恢复也发送；离线告警属于严重级别；同一条告警触发/恢复只推送一次（队列按节点、规则和时间去重）。
- `--feishu-min-severity critical`（或 `PROBE_FEISHU_MIN_SEVERITY=critical`）只推严重告警；`--no-feishu-resolved` 关闭恢复通知；`--feishu-keyword` 设置标题关键词前缀。
- 发送失败会重试 2 次并写日志（不打印 Webhook 地址）；队列上限 200 条，网络或飞书异常不会阻塞监控。
- **demo 模式不会发送飞书通知**，避免模拟告警打扰群；`notify-test` 是手动验证命令。
- Webhook 地址和签名密钥都属于敏感信息：不要提交到 Git；`.env`、`hub.env` 已被忽略。签名算法和消息格式依据飞书官方文档 [自定义机器人使用指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot) 实现（`HMAC-SHA256(timestamp+"\n"+secret, 空消息)`，Base64）。


## 配置参考

### 阈值与告警规则

默认值集中在 [probe_app/alerts.py](probe_app/alerts.py)，可在 `serve` 命令行用对应参数覆盖（如 `--cpu-warn 80 --cpu-crit 92 --offline-after 240`；完整参数见 `python3 probe.py serve --help`）：

| 规则 | 字段 | 警告 | 严重 |
|---|---|---|---|
| CPU 总利用率 | `cpu_warn / cpu_crit` | 85% | 95% |
| 内存利用率（按 `MemAvailable`） | `mem_warn / mem_crit` | 85% | 95% |
| 文件系统最高水位 | `disk_warn / disk_crit` | 85% | 95% |
| Load（1 分钟 ÷ 逻辑核数） | `load_warn / load_crit` | 1.5 x/核 | 3.0 x/核 |
| 离线 | `offline_after` | — | 超过 180 秒（3 分钟）无上报 |

告警中心端状态机：同一节点 + 同一规则只保留一条活跃告警；指标回落到阈值下自动标记恢复（保留历史），再次越线会生成新的活跃告警。已恢复告警默认保留 30 天，采样默认保留 7 天，由后台维护线程每小时清理。**首版暂未接入邮件/飞书/钉钉等通知渠道**，告警可在面板、`/api/alerts` 与 hub 日志中看到。

### 环境变量速查

中心端（systemd unit 直接读取）：

| 变量 | 说明 |
|---|---|
| `PROBE_HOST` / `PROBE_PORT` | 监听地址与端口，默认 `127.0.0.1:8787`；跨机上报时设 `PROBE_HOST=0.0.0.0` |
| `PROBE_DB` | SQLite 路径，默认 `.data/probe.db` |
| `PROBE_HUB_SECRET` | 主密钥，用于派生/校验每节点令牌；仅在中心端保存 |
| `PROBE_ADMIN_PASSWORD` | 首次启动创建初始管理员 `admin` 的密码；数据库已有用户时忽略。未设置且无用户时为开放模式，请仅在可信本机使用 |
| `PROBE_FLEET` | push 模式预登记节点清单；建议设为 `/opt/qingxun-probe/config/fleet.dcn.json`（本地真实清单，不提交） |
| `PROBE_SSH_CONFIG` | 启用 SSH 拉取模式时使用的节点清单（设置后以 SSH 模式运行，不再预登记 push 清单） |
| `PROBE_SSH_USER` / `PROBE_SSH_KEY` | 覆盖清单里的 SSH 用户/私钥路径；清单中的逐节点 `ssh_user` 优先（示例为 `probe`，请按实际修改） |
| `PROBE_SSH_INTERVAL` / `PROBE_SSH_TIMEOUT` | SSH 轮询间隔（秒，默认 60，最小 5）/ 连接超时（秒，默认 5，最小 2） |
| `PROBE_SSH_STRICT_HOST_KEY` | SSH 主机密钥校验：默认 `accept-new`；完成 known_hosts 预置后建议设为 `yes` |
| `PROBE_SSH_KNOWN_HOSTS` | 可选，SSH known_hosts 文件路径；不设置则使用当前用户的 `~/.ssh/known_hosts` |
| `PROBE_FEISHU_WEBHOOK` | 飞书自定义机器人 Webhook URL；设置后启用告警/恢复通知，留空则关闭 |
| `PROBE_FEISHU_SECRET` | 飞书机器人签名校验密钥（可选；机器人启用签名校验时填写） |
| `PROBE_FEISHU_KEYWORD` | 可选：飞书自定义关键词；会加到通知标题前缀 |
| `PROBE_FEISHU_MIN_SEVERITY` | 推送最低级别：`warning`（默认，警告和严重都发）或 `critical` |
| `PROBE_FEISHU_PROVIDER` | `webhook`（默认，群自定义机器人）或 `app`（企业自建应用机器人，可单聊） |
| `PROBE_FEISHU_APP_ID` / `PROBE_FEISHU_APP_SECRET` | 自建应用 App ID / App Secret（`provider=app` 时使用） |
| `PROBE_FEISHU_OPEN_IDS` | 接收单聊的用户 open_id，多个用逗号分隔 |

push agent：

| 变量 | 说明 |
|---|---|
| `PROBE_HUB` | 中心端可达地址，例如 `http://198.51.100.11:8787` |
| `PROBE_NODE_TOKEN` | 该节点独立令牌（推荐；由 `probe.py token --id <id>` 或生成脚本得到） |
| `PROBE_NODE_ID` | 稳定、唯一的节点 ID（须匹配清单） |
| `PROBE_NODE_NAME` / `PROBE_GROUP` | 显示名/分组（已预登记节点时以清单为准） |
| `PROBE_CAMPUS_HOST` / `PROBE_CAMPUS_PORT` | 校园网入口与端口（资产标注；已预登记节点时以清单为准） |
| `PROBE_INTRANET_IP` | 机房内网 IP/CIDR；不设置则自动探测本机到中心端的出口地址 |
| `PROBE_INTERVAL` | 上报间隔秒数，默认 60（最小 5） |

兼容方式：agent 也可以只给 `PROBE_HUB_SECRET`（或 `--secret`）由自己派生令牌，仅建议临时测试；生产请做到一节点一令牌，不要把主密钥放进 agent 的环境文件。已预登记节点的显示名、分组、入口和内外网映射以 `config/fleet.dcn.json` 为准，agent 上报的同名字段不会覆盖清单。

## REST API 摘要

| 方法与路径 | 认证 | 说明 |
|---|---|---|
| `GET /api/health` | 公开 | 健康检查、版本、节点/采样数和当前模式 |
| `POST /api/ingest` | `X-Probe-Token` | 接收 `{node, sample}`；每节点令牌按 HMAC-SHA256 派生；返回 202、本次速率与告警变化 |
| `GET /api/overview?range=...` | 面板认证（若设置） | range 取 `1h`、`6h`、`24h` 或 `7d`；返回汇总、节点摘要、集群趋势、活跃告警、阈值 |
| `GET /api/nodes/<id>?range=...` | 面板认证（若设置） | 单节点完整最新采样（逐核 CPU、文件系统、Top 进程、网卡）、趋势、告警 |
| `GET /api/alerts?status=...` | 面板认证（若设置） | status 取 `active`、`resolved` 或 `all`；返回告警列表与计数 |
| `GET /api/settings` | 面板认证（若设置） | 返回节点清单、飞书配置状态（密钥打码）、阈值、轮询间隔和导航计数 |
| `PUT /api/settings` | 面板认证 + `X-Requested-With: qingxun-probe` | 修改阈值/轮询间隔/飞书配置；Webhook 和密钥留空表示保留；`feishu.clear=true` 清除 |
| `POST /api/settings/test` | 同上 | 向当前飞书 Webhook 发送测试卡片 |
| `POST /api/nodes` | 同上 | 新增节点并持久化到 SQLite |
| `DELETE /api/nodes/<id>` | 同上 | 移除节点，同时删除其历史样本和告警 |
| `GET /api/me` | 面板认证（若设置） | 当前登录用户名、角色、是否需要认证 |
| `GET /api/users` | 管理员 | 用户列表（不含密码哈希） |
| `POST /api/users` | 管理员 + `X-Requested-With` | 创建用户：username / password / role（admin 或 viewer） |
| `PUT /api/users/<id>` | 管理员 + `X-Requested-With` | 修改角色/启用状态/重置密码；保留最后一名启用的管理员 |
| `DELETE /api/users/<id>` | 管理员 + `X-Requested-With` | 删除用户（不能删除自己或最后一名启用的管理员） |

除 `/api/health` 外，读 API 和静态面板都需要 HTTP Basic 登录（管理员或普通用户均可）；写接口与用户管理仅管理员可用，普通用户调用会得到 403。用户密码以 PBKDF2-SHA256 加盐哈希存储在 SQLite 的 `users` 表。上报接口只校验 `X-Probe-Token`，不会拿面板密码做认证。响应带 CSP、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff` 等安全头；请求体上限 256 KiB。

## 项目结构

```text
probe.py                     单入口 CLI：demo / serve / agent / token / snapshot / check-fleet
probe_app/
  collector.py               纯标准库 Linux /proc + statvfs 采集器（也可被远端 python3 - 直接执行）
  agent.py                   push agent：令牌解析、HTTP 上报、SIGTERM 退出
  ssh_pull.py                可选 SSH 拉取：命令构建、stdout 解析、并发轮询
  storage.py                 SQLite schema、差分速率、告警状态机、降采样、读模型
  alerts.py                  阈值合并与规则判定
  auth.py                    PBKDF2-SHA256 密码哈希与校验
  hub.py                     ThreadingHTTPServer、鉴权、路由、安全头、维护线程
  notify.py                  飞书告警通知：签名、卡片、异步队列、重试与去重
  demo.py                    11 节点模拟器、7 天历史、实时漂移
  fleet.py                   内置地址映射与清单加载/校验
  cli.py                     argparse 入口与运行编排
  web/                       纯静态中文面板（index.html / styles.css / app.js / favicon.svg）
config/fleet.example.json     空白单节点清单模板（复制为本地 config/fleet.dcn.json 后填写真实节点）
config/fleet.demo.json        12 个节点的演示清单（仅 RFC 5737 文档占位地址）
scripts/render_agent_envs.py  为每台节点生成独立 token 的环境文件
scripts/bench.py              读接口基准测试（7 天规模、可复现）
deploy/                       systemd、hub/agent 环境变量示例、Nginx HTTPS 示例
docs/                         调研与架构图
tests/                        49 个 unittest 测试（fixture、存储、API、SSH、飞书通知、CLI、脚本）
```

## 本地私有文件与 GitHub 上传

仓库只包含代码、文档与占位示例。以下内容已被 `.gitignore` 忽略，**不要提交也不要强制 add**：

- `config/fleet.dcn.json` 及其他 `config/fleet.*.json`：真实节点地址、端口、SSH 用户等本地资产清单（`fleet.example.json` 空白模板与 `fleet.demo.json` 占位演示除外）
- `.data/`：SQLite 运行库（含面板用户密码哈希、飞书配置、历史样本等）
- `.env`、`*.env`、`*.pem`、`*.key`、`id_rsa`、`id_ed25519`、`known_hosts`：真实密钥与凭据
- `deploy/generated/`：按节点生成的令牌环境文件
- `logs/`、`*.log`、`dist/`、`.build/`、`.test-tmp/`、`__pycache__/`：日志、构建与测试产物
- `start.vbs`、`*.local.*`：本机启动脚本或本地覆盖文件

**发布前自检**：`git status --short` 应看不到 `.data`、真实 fleet 清单或日志；`git grep -n -I -E '172\.28\.|10\.10\.|panel4\.serv00|open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9-]{8,}'` 应无结果；本仓库的 Git 历史已重建为仅包含脱敏后的提交，真实历史只保留在本地 `private-history` 分支（不要推送该分支）。

## 测试与验收

```bash
python3 -m unittest discover -s tests -t . -v    # 49 个测试
python3 probe.py check-fleet --config config/fleet.demo.json
node --check probe_app/web/app.js                 # 可选：只检查 JS 语法
```

当前测试覆盖：

- `collector.py`：用临时目录里的 `/proc`、`/sys/block`、`/proc/meminfo` 等 fixture 验证 CPU 差分、逐核、MemAvailable、文件系统、网络/磁盘计数器、进程 Top 与一次性采集；
- `storage.py`：采样入库、速率差分、阈值告警的触发/升级/恢复、离线/重新上线、历史回放、保留清理、SQLite 重开持久化、旧节点编号自动迁移、旧编号写入拒绝、5 分钟预聚合；
- `hub.py` / `agent.py`：真实 ThreadingHTTPServer 的鉴权、错误码、请求体上限、安全头、静态资源、Basic Auth、fleet 元数据优先级、令牌派生与上报客户端、gzip 与 ETag/304；
- `ssh_pull.py`：非交互 `BatchMode=yes` 命令、stdout 解析、假 runner 的成功/失败/恢复与 `last_error`；
- `demo.py` / `fleet.py`：示例清单 12 个节点与默认清单逐项核对、演示 profile 的告警状态、计数器单调性；
- `render_agent_envs.py`：生成 12 份环境文件、每节点令牌不同、输出不含主密钥；
- `notify.py`：飞书签名算法、告警卡片、异步队列去重、真实本地 HTTP webhook 投递；
- `hub.py`：告警状态变化会传给通知器（含离线与恢复）。

本次已在本地实际启动 `demo`，用 Edge 浏览器逐页检查总览、节点、接入映射、告警、节点详情五个页面，并确认窄屏下单列折叠与表格列隐藏正常（界面截图含演示地址，未随公开仓库提交）；读接口性能用 [scripts/bench.py](scripts/bench.py) 在 11 节点 / 7 天 / 110,881 样本规模上实测（数据见上节）。SSH 拉取的命令构建、超时、失败恢复与并发调度由单元测试覆盖；实际主机连通性取决于你的网络、公钥与 known_hosts 配置，公开仓库不包含任何真实主机。Python 3.8 兼容性通过 `ast.parse(feature_version=(3,8))` 和避免新 API 的编码约束保证，本地测试执行环境为 Python 3.12 / Windows。

## 设计与实现上的取舍

- **为什么不用 Go 单二进制？** Beszel / node_exporter 的 Go 二进制很优秀，也很轻；但当前环境没有 Go，且目标 Ubuntu 20.04 自带 Python 3.8，直接用标准库可以把“安装”变成“复制文件 + 启动 systemd”，更适合当前小型集群的快速落地。代价是每节点常驻 Python 进程（通常十几 MB 内存、采集耗时几十毫秒）。
- **为什么不直接上 Prometheus + Grafana？** 如果已有这套平台，node_exporter + Prometheus + Alertmanager 更成熟。本项目的目标是**自带面板、历史、告警的小而完整系统**，且能同时处理用户这种“出口 IP 与内网地址分离”的资产台账。
- **数据精度**：CPU 使用率按 `/proc/stat` 两次采样的非空闲增量计算；逐核同法。内存使用率 = 1 − `MemAvailable` / `MemTotal`（未把可回收缓存当已用）。磁盘水位取真实文件系统中已用 ÷ (已用 + 可用)。网络汇聚默认排除 loopback 与常见虚拟网卡；磁盘 IO 按 `/sys/block` 的整盘集合统计，LVM/RAID 等多层块设备可能出现叠加计数。仅支持 Linux（主要目标 Ubuntu 20.04）。
- **首版不含**：Docker 容器指标、GPU/温度/SMART/SNMP、告警推送通知、多用户/RBAC/OAuth、Prometheus 文本导出。这些可沿用现有数据模型扩展，或直接采用 Beszel / Netdata / node_exporter 生态。
- **Ubuntu 20.04 生命周期**：20.04 LTS 已过标准支持期，继续使用建议启用 Ubuntu Pro/ESM 或规划迁移；本项目只依赖基础 `/proc` 接口与 Python 3.8 标准库，便于平滑迁移到 22.04/24.04。

## 参考项目与出处

调研详情、每个项目的功能/许可/架构对比和可核查链接见 [docs/research.md](docs/research.md)。主要参考：

- **Beszel**（MIT）— hub + agent 架构、历史与告警的产品形态；<https://github.com/henrygd/beszel>、<https://beszel.dev/guide/security>
- **Prometheus node_exporter**（Apache-2.0）— `/proc` / `statvfs` 主机指标与计数器差分语义；<https://github.com/prometheus/node_exporter>
- **Glances**（LGPL-3.0）— 单机指标与进程/文件系统的展示层次；<https://github.com/nicolargo/glances>
- **Netdata**（GPL-3.0）— 自动健康告警与全栈可观测性方向；<https://github.com/netdata/netdata>
- **Uptime Kuma**（MIT）— 可用性/心跳视角的对比；<https://github.com/louislam/uptime-kuma>

## 许可

本项目以 [MIT License](LICENSE) 发布。参考项目名称与链接仅用于说明设计来源，各自版权与许可归其作者所有。
