# Endstone Bot

Minecraft 基岩版服务端（BDS）的纯协议假人插件，基于 [Endstone](https://github.com/EndstoneMC/endstone)。

假人不是 NPC，也不是 `SimulatedPlayer`，而是一个直接实现 Bedrock 协议的独立客户端。服务器会把它当成普通客户端：正常登录、出生、加载区块，出现在玩家列表、聊天和服务器统计里。

BDS 1.26.60 起移除了 RakNet，只剩 NetherNet（WebRTC）。插件会按服务器实际情况自动选择 RakNet 或 NetherNet 传输，不需要手动切换。

## 开源说明

本仓库开源的是**插件层**：命令、GUI、配置、假人管理、持久化与自动重连。许可证为 [MIT](LICENSE)。

真正负责“假人进服”的协议核心 `endstone_bot.protocol`（RakNet、NetherNet 桥接、登录与加密会话）**不开源**，以 PyArmor 加密后随 Release 中的 wheel 一起分发，源码仓库中不包含该目录。因此：

- 想直接使用：从 [Releases](https://github.com/BCZZB/endstone-bot/releases) 下载对应 Python 版本的 wheel。
- 想参与插件层开发：可以直接阅读、修改本仓库代码；运行/测试前需要先取得加密核心并注入（见[从源码构建](#从源码构建)）。

## 环境要求

| 依赖 | 版本 |
|------|------|
| Bedrock Dedicated Server | 1.26.10 – 1.26.63 |
| Endstone | 0.11+ |
| Python | 3.10+ |
| cryptography | ≥ 41 |
| Node.js（仅 NetherNet） | 18+，推荐 24 |

NetherNet 首次使用会在 `plugins/endstone_bot/nethernet/` 下执行 `npm install nethernet`，也可以提前手动装好。

传输探测的方式是：先发 RakNet PING；没有响应时再请求 NetherNet 的 `GET /v1/join` 状态接口。两者都不通才会报错。

## 兼容性实测

| BDS 版本 | 协议号 | 登录 | 出生 | 聊天 | 传送 | 20 秒保活 |
|----------|--------|------|------|------|------|-----------|
| 1.26.63.1 | 2225 | 通过 | 通过 | 通过 | 通过 | 通过（NetherNet） |
| 1.26.51.1 | 2193 | 通过 | 通过 | 通过 | 通过 | 通过 |
| 1.26.44.3 | 2168 | 通过 | 通过 | 通过 | 通过 | 通过 |
| 1.26.32.2 | 1001 | 通过 | 通过 | 通过 | 通过 | 通过 |
| 1.21.101.1 | 827 | 失败：RakNet 握手超时 | | | | |
| 1.21.94.1 / 1.21.90.3 / 1.21.80.3 | 819 / 818 / 800 | 失败：旧版登录链格式 | | | | |

1.21.x 和 1.26.0 使用旧版登录链，本客户端只实现了 1.26.10+ 的 OIDC 离线登录。Endstone 0.11 本身也只支持 1.26.x，所以没有再做向下适配。

## 正版验证

协议假人使用自签名离线身份。BDS 在 `online-mode=true` 时会校验 Mojang 签名的证书链，自签名身份一定被拒绝，断开原因是 46 / 92 / 106 这一类 `not_authenticated`。这一点客户端绕不过去。

在 `server.properties` 中关闭：

```properties
online-mode=false
allow-list=false
```

这两个值必须同时为 false，否则 BDS 不会启动。关闭之后任何人都能用任意名称进服，建议只在自己的服务器上使用。

插件启动时会用自签名身份试登录一次，只走到加密握手，不会真正出生，对服务器没有影响。结果会写在日志里：

- 通过：`已关闭正版验证，协议假人可正常登录`
- 检测到 `online-mode=true`：明确报错，并拒绝召唤假人
- `/bot check` 可以随时重新检测，GUI 主菜单也会显示当前状态

NetherNet 传输下没法用 RakNet 试登录探测，状态会显示为“未知”，需要自己确认 `online-mode=false`。

## 安装

从 [Releases](https://github.com/BCZZB/endstone-bot/releases) 下载与服务器 Python 版本匹配的 wheel，放进 BDS 的 `plugins/` 目录，或：

```bash
pip install endstone_bot-4.3.0-cp311-cp311-*.whl
```

Release 中的 wheel 已经包含加密后的协议核心，开箱即用。

### 从源码构建

本仓库不含协议核心。完整构建需要先取得与你 Python 版本对应的加密核心构建产物，再注入源码树：

```bash
# core-wheel/ 里放 endstone-bot-core 对应 Python 版本的 wheel
python tools/inject_core.py core-wheel
python -m build
python -m unittest discover -s tests
```

`tools/inject_core.py` 会从核心 wheel 中提取 `endstone_bot/protocol` 与 PyArmor 运行时目录，复制到源码树中。没有核心时仍能构建出 wheel，但插件启用时会提示缺少协议核心。

维护者发布时，Release 工作流通过 `CORE_REPO_TOKEN` secret 从闭源核心仓库下载对应 Python 版本的加密产物，再注入并构建，因此本仓库的 Release 附件是包含加密核心的完整 wheel。

## 配置

首次启动后生成 `plugins/endstone_bot/config.json`。文件损坏时会备份为 `config.json.broken` 并恢复默认值。

```json
{
  "host": "127.0.0.1",
  "port": 0,
  "protocol": 0,
  "version": "",
  "auto_detect": true,
  "transport": "auto",
  "detected_transport": "",
  "nethernet_signaling": "auto",
  "nethernet_bridge": "",
  "reconnect_delay": 3.0,
  "max_reconnect_delay": 30.0,
  "keep_radius": 8,
  "max_bots": 20
}
```

| 字段 | 默认 | 说明 |
|------|------|------|
| `host` | `127.0.0.1` | 目标服务器地址。填 `0.0.0.0` / `::` 这类监听地址会自动改成 `127.0.0.1` |
| `port` | `0` | `0` 表示从 `server.properties` 的 `server-port` 读取，读不到用 `19132` |
| `protocol` | `0` | `0` 表示自动探测，一般不用改 |
| `version` | `""` | 空表示自动探测；手填可以是 `1.26.63` 或 `1.26.63.1`（3-4 段） |
| `auto_detect` | `true` | 关闭后必须同时填好 `protocol` 和 `version` |
| `transport` | `auto` | `auto` / `raknet` / `nethernet`。auto 先试 RakNet PING，再试 NetherNet 的 `GET /v1/join` |
| `detected_transport` | `""` | 由插件写入，记录上次探测到的实际传输方式，重启后直接复用；一般不用手改 |
| `nethernet_signaling` | `auto` | `auto` / `lan` / `http`。远程服务器 UDP 7551 不通时可以固定为 `http` |
| `nethernet_bridge` | `""` | 自定义桥接命令，留空使用内置桥接；占位符 `{script}` `{host}` `{port}` `{runtime}` `{signaling}` |
| `reconnect_delay` | `3.0` | 断线后首次重连等待秒数，范围 1-600 |
| `max_reconnect_delay` | `30.0` | 指数退避上限，范围 1-3600，且不小于 `reconnect_delay` |
| `keep_radius` | `8` | 预留字段，范围 2-32 |
| `max_bots` | `20` | 假人数量上限，范围 1-100 |

修改后执行 `/bot reload`，假人会在下次重连时使用新配置。

### server.properties

插件启动时会读取同目录的 `server.properties`，用来自动补全端口并提前发现配置问题。

```properties
online-mode=false
allow-list=false
server-port=19132
# BDS 1.26.60+ 为 nethernet，旧版本为 raknet
transport=nethernet
# 关闭后 NetherNet 只能走 HTTP 信令，需要 TCP 游戏端口可达
enable-lan-visibility=true
```

## 命令

| 命令 | 说明 |
|------|------|
| `/bot` | 打开 GUI 主菜单（玩家） |
| `/bot spawn <名称>` | 在脚下召唤假人 |
| `/bot remove <名称\|all>` | 删除假人 |
| `/bot list` | 列出假人和在线状态、坐标 |
| `/bot tp <名称> <玩家>` | 把假人传送到指定玩家 |
| `/bot tp <名称> <x> <y> <z>` | 把假人传送到坐标 |
| `/bot here <名称>` | 把假人传送到你身边 |
| `/bot say <名称> <消息>` | 让假人发言，最多 256 字符 |
| `/bot status` | 查看配置路径、传输方式、版本、Node.js、依赖状态和当前问题 |
| `/bot check` | 检测服务器是否关闭正版验证 |
| `/bot reload` | 重载配置（管理员） |

权限节点 `endstone_bot.command`，默认所有人可用。删除全部和重载需要 OP。假人主人可以管理自己的假人，OP 和控制台可以管理全部。

## 配置检查与容错

启动、创建假人和 `/bot reload` 时都会做一轮检查，尽量把问题提前说清楚：

- 配置越界会限制到合法范围，类型不对回退默认值，未知字段保留并写日志；`config.json` 损坏会备份后重建
- `host` 填成监听地址时改回 `127.0.0.1`，`port` 非法或为 0 时读取 `server.properties`
- 本地服务器开着正版验证、缺少 Node.js、达到 `max_bots` 上限时，直接给出处理建议
- 创建时检查名称格式、重名、与在线玩家重名；坐标出现 `NaN` / `Infinity` 会归零
- 空消息或超过 256 字符的聊天会被拒绝
- `bots.json` 里的坏记录会跳过，不会覆盖原文件
- `npm install` 失败后缓存错误，不会每次重连都重新安装

## 常见问题

| 现象 | 原因 | 处理 |
|------|------|------|
| 日志提示无法连接 / 无法探测目标服务器 | 服务器没启动、端口不对、`host` 填错 | 用 `/bot status` 核对；`host` 填实际 IP，端口与 `server-port` 一致 |
| 日志提示 `online-mode=true`，或断开原因 46/92/106 | 服务器开了正版验证 | `online-mode=false`、`allow-list=false` 后重启服务器 |
| NetherNet 下连上后马上断开 | 一般还是正版验证，或身份不一致 | 确认 `online-mode=false`；不要替换桥接里的身份 |
| 提示 Node.js 未安装或版本过低 | NetherNet 需要 Node.js 18+ | 安装 Node.js 后执行 `/bot reload` |
| `npm install nethernet` 失败 | 网络受限或镜像不可用 | `npm config set registry https://registry.npmmirror.com`，删掉 `plugins/endstone_bot/nethernet/` 后 `/bot reload` |
| 远程服务器 NetherNet 连不上 | UDP 7551 被防火墙拦了 | 放行 TCP 游戏端口，或设置 `nethernet_signaling: "http"` |
| 提示假人数量已达上限 | 超过 `max_bots` | 调大 `max_bots`（最大 100）或删掉一些假人 |
| 提示该名称的玩家在线 / 同名假人已存在 | 名称重复 | 换一个名称 |
| 创建后一直不在线 | 服务器版本不支持，或登录被拒 | 查看日志里的断开原因，对照[兼容性实测](#兼容性实测) |
| 启用时提示缺少协议核心 | 用的是源码自行构建的 wheel | 从 Releases 下载完整 wheel，或按[从源码构建](#从源码构建)注入核心 |

## GUI

`/bot` 打开表单：

- 创建假人：输入名称，在当前位置召唤
- 假人列表 → 管理：传送到我身边 / 传送到坐标 / 发言 / 删除
- 删除全部（管理员）

主菜单会显示假人数量、上限、正版验证状态和传输方式。检测到正版验证或缺少 Node.js 时，创建入口会被拦住并提示原因。

## 目录结构

```text
endstone_bot/
├── __init__.py            # 入口（延迟导入 BotPlugin）
├── plugin.py              # 生命周期、命令、调度
├── manager.py             # 假人 CRUD、持久化、自愈
├── bot.py                 # BotInstance：线程、重连、动作队列
├── models.py              # FakePlayer 数据模型与名称校验
├── config.py              # 配置、server.properties 检查、协议探测
├── gui.py                 # ActionForm / ModalForm 表单
└── protocol/              # 闭源协议核心（不在本仓库，构建时注入）
```

几个实现要点：

- 每个假人一个后台线程，断线后按指数退避自动重连，服务器重启后会自己回来
- 每 50ms 发送一次保活包，30 秒没有收包就重连
- NetherNet 使用 Node 侧车桥接 WebRTC，Python 侧只处理本地 TCP 帧流
- 协议核心以 PyArmor 加密分发，源码仓库不包含该目录

## 数据与持久化

- 假人记录：`plugins/endstone_bot/bots.json`
- 插件配置：`plugins/endstone_bot/config.json`
- 位置每 30 秒同步一次，重启后按最后的坐标恢复

## 更新日志

见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

插件层代码以 [MIT License](LICENSE) 发布。闭源的 `endstone_bot.protocol` 不在本许可证范围内。
