# 开源服务器监控项目调研

> 调研日期：2026-12-22。以下事实来自项目官方仓库、README、官网文档及 PyPI 元数据；最后一节列出可核查链接。这里写的是调研结论与设计参考，本项目代码为独立实现，没有复制参考项目源码。

## 1. 结论摘要

- **最贴合“小探针”的是 Beszel 的 Hub + Agent 形态**：中心端负责面板、存储与告警，节点侧只负责采集和发送；两种传输方向（hub 发起 SSH、agent 发起 WebSocket）分别解决“中心端能到节点”和“节点只能出站”的网络环境。
- **指标口径最值得借鉴 node_exporter**：Linux 主机指标直接取自 `/proc`、`/sys` 与 `statvfs`；内存以 `MemAvailable` 为准；网络/磁盘吞吐由累计计数器差分得到。它本身只负责导出，不内置告警，通常与 Prometheus + Alertmanager 配套。
- **Glances 功能丰富但偏重**：终端/Web/客户端-服务器/REST/导出都支持，适合单机“看清全部”；但其当前主版本 v5.0.0 在 PyPI 上要求 Python ≥ 3.11，而 Ubuntu 20.04 默认是 Python 3.8，直接照搬会遇到运行门槛。
- **Netdata 全栈但体量大**：本地实时采集、存储、ML 健康告警、父子节点流式汇聚、多通道通知都很成熟，对 11 台服务器的问题来说引入成本偏高。
- **Uptime Kuma 是互补品，不是替代品**：它解决 HTTP/TCP/Ping 等可用性拨测和通知，不采 CPU、内存、磁盘等主机资源指标。
- 因此本项目选择：**Python 3.8+ 纯标准库**、`push agent + 中心端` 为主、可选 `SSH 拉取` 为零安装路径、中心端内置 SQLite 历史与阈值告警、中文静态 Web 面板、内置 11 节点演示模式。

## 2. 横向对比

| 项目 | 许可证 | 主要栈 | 采集形态 | 指标与告警 | 部署门槛 / 特点 | 对本项目的借鉴 |
|---|---|---|---|---|---|---|
| [Prometheus node_exporter](https://github.com/prometheus/node_exporter) | Apache-2.0 | Go 单二进制 | **拉取**：默认 HTTP `:9100/metrics` | 读 `/proc`、`/sys`：CPU、内存、磁盘、文件系统、网卡、负载等；**不内置告警**，靠 Prometheus 规则 + Alertmanager | 静态二进制、极轻；但完整使用通常还要 Prometheus + Alertmanager + Grafana | `/proc` 指标模型、`MemAvailable`、失败不静默填 0、可插拔 collector 的边界感 |
| [Beszel](https://github.com/henrygd/beszel) | MIT | Go；Hub 基于 PocketBase/SQLite，Agent 使用 gopsutil | **Hub + Agent**：hub→agent 的 SSH（默认端口 45876），或 agent→hub 的 WebSocket（默认端口 8090） | CPU、内存、磁盘/IO、网络、负载、温度、Docker、S.M.A.R.T. 等；内置阈值告警与多通道通知、历史数据 | 小体积、部署简单；有历史、告警、多用户/OAuth、备份 | Hub/Agent 分层、网页信息架构、告警阈值与恢复思路、把传输方向做成可选项 |
| [Glances](https://github.com/nicolargo/glances) | LGPL-3.0-only | Python | 本地、客户端/服务器、Web UI、REST API；可导出 Prometheus/InfluxDB 等 | CPU、内存、负载、磁盘、文件系统、网络、传感器、GPU、进程、容器；阈值事件可触发命令 | 功能非常全面；[v5.0.0 要求 Python ≥ 3.11](https://pypi.org/project/Glances/5.0.0/)，20.04 自带 3.8 需要额外处理环境 | 节点详情页的进程、文件系统、逐核 CPU 等信息编排 |
| [Netdata](https://github.com/netdata/netdata) | GPL-3.0 | C 核心 + Go + 插件 | Agent 本地采集；Child→Parent 流式汇聚 | 秒级采集、长期存储、ML、健康告警、多通道通知、日志/链路/Topology 等全栈能力 | 完整但组件多、资源占用与运维成本高于本项目需要 | 状态判定与通知产品化思路；避免在首版堆叠过多 collector |
| [Uptime Kuma](https://github.com/louislam/uptime-kuma) | MIT | Node.js + Vue | 中心端主动拨测与 Push 心跳 | 关注服务可用性（HTTP/TCP/Ping/DNS 等）和通知；不采主机资源指标 | 自托管友好；需要 Node.js 或 Docker | 把“离线/心跳”作为独立告警规则；但它与资源探针互补 |
| [gopsutil](https://github.com/shirou/gopsutil) / [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | Go / Python 库 | 无网络上报与存储，仅是采集库 | 跨平台主机/进程指标 | 适合嵌入自研 Agent；不能单独成为监控系统 | 本项目不引入三方库以保持 Ubuntu 20.04 零安装；若扩展到多平台可考虑 psutil |

## 3. 逐项观察

### 3.1 Prometheus node_exporter

- 官方定位：Prometheus exporter for hardware and OS metrics exposed by *NIX kernels；Go 编写，带可插拔 collectors，监听 HTTP `:9100`。
- 采集端是“导出当前状态或累计计数器”，长期存储、查询、告警由 Prometheus/Alertmanager 负责；这套拆分让 collector 很稳定，但只部署 node_exporter 不会得到告警面板。
- 可借鉴：`/proc/stat` 的首行和 `cpuN` 行、`/proc/meminfo` 的 `MemAvailable`、`/proc/diskstats`、`/proc/net/dev`、`/proc/mounts` + `statvfs`、`/proc/loadavg`、`/proc/uptime`。本项目另用 `/proc/<pid>/stat` 生成 Top 进程，并在中心端对网络/磁盘累计值做差分。

### 3.2 Beszel

- README 明确由 **Hub**（PocketBase Web 应用，SQLite 数据）与 **Agent**（每台机器上运行、上报指标）构成；官方特性包括轻量、简单、历史数据、告警、Docker 统计、网络监测、SMART、多用户、OAuth、备份。
- [官方 Security 文档](https://beszel.dev/guide/security)写明两种通信模式：
  - SSH：**由 hub 发起**，连到 agent 的 SSH server（默认 45876）；适合 hub 能访问 agent、agent 不能访问 hub 的网络。
  - WebSocket：**由 agent 发起**，连到 hub URL（默认 8090）；适合服务器只能出站的场景。握手包含 token 校验、hub 用私钥对 token 签名、agent 返回机器指纹。
- 对本项目的影响最直接：我们采用 hub + agent 的角色划分和“告警成为中心端一等公民”的做法；因为不能假设中心端可拨入每台服务器，默认选**节点主动出站上报**。Beszel 的认证握手更复杂，本项目在“小”的约束下采用每节点独立 HMAC 令牌 + 可选 Basic Auth，并明确哪些边界尚未达到 Beszel 的安全强度（见 README 限制）。

### 3.3 Glances

- 官方 README 描述其为跨平台系统监控工具，覆盖 CPU、内存、负载、磁盘、文件系统、网络、传感器（温度/电压/风扇/电池）、GPU/NPU、进程，并支持容器、VM；有终端、Web、客户端/服务器、REST API，也可导出到文件或时序数据库。
- 当前最新 v5.0.0 的 PyPI 元数据 `requires_python` 为 `>=3.11`。Ubuntu 20.04 的 `python3` 是 3.8，若部署 Glances 5 需额外安装新 Python 或使用旧版并承担兼容性；这坚定了本项目“零第三方依赖、兼容 Python 3.8”的取向。
- 借鉴其节点详情的信息层次：概览数字之后，用逐核 CPU、文件系统、Top 进程解释“为什么高”。

### 3.4 Netdata

- 官方 README 已将自身定位扩展到全栈 observability（Metrics、Logs、Traces、Flows、Topology、APM、NPM、DBM、Synthetic 等）；其优势是开箱即用的高分辨率监控、内置健康告警与多通道通知、Parent/Child 流式汇聚。
- 对 11 台服务器的目标，这些能力大部分用不上，且 GPL-3.0 与更重的部署会抬高维护成本。因此只借鉴其“告警自动触发/恢复、仪表盘可读性”的产品方向，不引入其运行时。

### 3.5 Uptime Kuma 与采集库

- Uptime Kuma 的官方简介是 *A fancy self-hosted monitoring tool*；它擅长的是服务可用性拨测与通知。对资源探针而言，它提醒我们把**失联/心跳**作为单独的规则；本项目将其实现为 `offline` 告警和 180 秒容忍窗口（可按采集周期调整）。
- gopsutil / psutil 能省去跨平台解析的代码，但会引入依赖或单二进制构建链；本项目当前只面向 Linux（Ubuntu 20.04），直接用标准库解析 `/proc`，部署最省事。

## 4. 具体落地到轻巡（Intranet Probe）

| 决策 | 参考来源 | 实现位置 |
|---|---|---|
| Hub 与 Agent 解耦 | Beszel 架构 | `probe_app/hub.py`、`probe_app/agent.py` |
| 节点主动 POST 到中心端（出站） | Beszel WebSocket 模式解决的方向性问题 | `agent.py:post_sample()`；`POST /api/ingest` |
| 可选中心端 SSH 拨入 | Beszel SSH 模式、用户给出的端口映射 | `probe_app/ssh_pull.py`；不落盘，`python3 -` 管道执行 collector |
| `/proc` + `statvfs` 指标模型 | node_exporter | `probe_app/collector.py` |
| 内存取 `MemAvailable`、速率由累计计数器差分 | node_exporter 指标语义 | `collector.parse_meminfo()`；`storage.ingest()` 差分 |
| 节点 ID 稳定，不用出口 IP 推断身份 | Beszel 的 system 概念、端口映射现实 | `config/fleet.example.json`，`id` 形如 `dcn5` |
| 每节点独立凭据 | Beszel token/指纹思路的简化 | 中心端持有 `PROBE_HUB_SECRET`，`HMAC-SHA256(secret, node_id)` 派生 `PROBE_NODE_TOKEN`；agent 只拿自己的 token |
| Hub 侧阈值判断与自动恢复 | Beszel / Netdata 的健康告警 | `probe_app/alerts.py` + `storage._apply_alerts_locked()`；同节点同规则唯一活跃行 |
| 7 天历史与降采样趋势 | Beszel 的历史数据；Grafana 类面板心智 | SQLite `samples` 表；范围 `1h/6h/24h/7d`，每图最多约 120 个桶 |
| Web 信息架构：总览 / 节点 / 映射 / 告警 | Beszel / Glances 常见布局 | `probe_app/web/`：纯静态、无构建、无外部 CDN |
| 演示模式 | 为了不接触用户真实服务器也能验收全链路 | `probe_app/demo.py`：11 台模拟节点、7 天历史、实时漂移、4 条活跃告警 + 2 条历史 |

## 5. 有意没有做的部分（首版边界）

- 不引入 Prometheus 生态（客户端库、Exposition 文本格式、PromQL 兼容），也不实现分布式高可用；SQLite 单文件足够 11 台、7 天、60 秒级的量级。
- 不做 Docker 容器指标、GPU、SMART、温度/风扇、SNMP、NVIDIA、ZFS 池级状态；这些是 Beszel/Netdata/Glances 的强项，但超出“小探针”的首版。
- 通知渠道（邮件/飞书/钉钉/Webhook）暂未接入；当前告警在面板、API 与 hub 日志中可见，后续可在 alert 状态变化处接入通知适配器。
- 不做多租户、OAuth、RBAC；面板认证是可选的 HTTP Basic，适合校园内网或经 HTTPS 反向代理/VPN 使用。
- SSH 拉取依赖中心端已配置好免密密钥、远端有 `python3`，并信任第一次连接的主机密钥（`StrictHostKeyChecking=accept-new`）；如果中间人威胁超出内网假设，需要预置 `known_hosts` 或走 VPN/HTTPS 推送。

## 6. 来源（均于 2026-12-22 访问）

- Prometheus node_exporter：<https://github.com/prometheus/node_exporter>（README、collector 列表；许可证 Apache-2.0）
- Prometheus Alerting 概览：<https://prometheus.io/docs/alerting/latest/overview/>
- Beszel 仓库与 README：<https://github.com/henrygd/beszel>
- Beszel Security 文档：<https://beszel.dev/guide/security>（SSH/WebSocket 方向与握手、端口默认值）
- Beszel 官网：<https://beszel.dev/>
- Glances 仓库与 README：<https://github.com/nicolargo/glances>
- Glances 5.0.0 PyPI 元数据：<https://pypi.org/project/Glances/5.0.0/>（`requires_python >=3.11`）
- Netdata 仓库与 README：<https://github.com/netdata/netdata>（许可证 GPL-3.0）
- Uptime Kuma 仓库：<https://github.com/louislam/uptime-kuma>（许可证 MIT）
- gopsutil：<https://github.com/shirou/gopsutil>；psutil：<https://github.com/giampaolo/psutil>
