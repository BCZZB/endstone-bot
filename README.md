<div align="center">

# Endstone Bot

**不是 NPC，不是 SimulatedPlayer —— 是一个真正"连进服务器"的假人。**

用纯 Python 从零实现 Minecraft 基岩版客户端协议，让服务器把假人当成一名普通玩家：正常登录、加密握手、出生、加载区块，出现在玩家列表、聊天和服务器统计中。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![BDS](https://img.shields.io/badge/BDS-1.26.10--1.26.63-green.svg)](https://www.minecraft.net/)
[![Endstone](https://img.shields.io/badge/Endstone-0.11%2B-orange.svg)](https://github.com/EndstoneMC/endstone)
[![Protocol](https://img.shields.io/badge/protocol-RakNet%20%2B%20NetherNet-purple.svg)](#工作原理)

[快速开始](#快速开始) · [工作原理](#工作原理) · [命令](#命令) · [文档](#文档) · [许可证](#许可证)

</div>

---

## 为什么是它

大多数"假人"方案是在服务端塞一个实体或模拟玩家，能力受限于服务端 API，行为也一眼假。Endstone Bot 走了另一条路：**直接实现 Bedrock 客户端协议栈**。

| 对比 | NPC / 实体假人 | SimulatedPlayer（行为包） | **Endstone Bot** |
|------|---------------|---------------------------|------------------|
| 身份 | 服务端实体，非玩家 | 服务端模拟玩家 | **协议层真实客户端** |
| 出现在玩家列表 | ❌ | 部分 | ✅ |
| 登录 / 加密握手 | ❌ | ❌ | ✅ |
| 跨 BDS 传输升级 | 依赖 API | 依赖 API | **自动适配 RakNet / NetherNet** |
| 协议号兼容 | 不相关 | 不相关 | **自动探测** |

代价是必须把服务端设在离线模式（`online-mode=false`）——自签名身份过不了 Mojang 的正版校验。这是一条清晰的取舍，而不是缺陷：**只适合你自己的服务器**。

## 特性一览

- 🧩 **纯协议实现** — RakNet 可靠传输、OIDC 离线登录、AES-GCM 加密会话全部自研，不依赖行为包或侧车（NetherNet 除外）
- 🔀 **双传输自动探测** — BDS 1.26.60 移除 RakNet 后改用 NetherNet，插件自动识别该用哪条路，无需手动切换
- 🔁 **断线自愈** — 每个假人一个后台线程，服务器重启后按指数退避自动重连；位置持久化，重启后原地复活
- 🛡️ **安全加固** — 针对 DoS、越权、参数注入做过一轮系统审计（详见 [SECURITY.md](SECURITY.md)）
- 🎮 **开箱即用** — `/bot` 图形表单召唤、传送、发言、删除，命令与 GUI 双通道
- 🧪 **实机验证** — 覆盖 BDS 1.26.10 ~ 1.26.63，逐版本记录协议号与功能通过情况

## 工作原理

```text
┌─────────────────────────────────────────────────────────┐
│  Endstone Bot（跑在 BDS 进程内）                          │
│                                                          │
│  插件层   plugin / manager / bot / config / gui           │
│     │        命令·GUI·CRUD·持久化·线程·重连                │
│     ▼                                                     │
│  协议核心 protocol（闭源 · PyArmor 加密）                  │
│    session 登录加密 · raknet / nethernet 传输              │
└──────────────────┬──────────────────────────────────────┘
                   │  作为"一名玩家"连接
                   ▼
        ┌──────────────────────┐
        │  BDS 基岩版服务端      │
        └──────────────────────┘
```

两条传输路径由插件按服务器实际情况自动选择：

- **RakNet**（BDS ≤ 1.26.59）：纯 Python 实现离线握手、ACK/NACK、分片重组。因 Bedrock 加密是连续 GCM 流，可靠帧必须严格按 order 重排。
- **NetherNet**（BDS ≥ 1.26.60，WebRTC）：Python 通过本地 TCP 帧流与 Node 侧车通信，由侧车完成 DTLS/SCTP。传输层已加密，故不启用 AES。

## 快速开始

### 前置条件

| 依赖 | 版本 | 备注 |
|------|------|------|
| Bedrock Dedicated Server | 1.26.10 – 1.26.63 | 需关闭正版验证 |
| Endstone | 0.11+ | 插件运行时 |
| Python | 3.10+ | 与 BDS 内 Python 一致 |
| cryptography | ≥ 41 | 加密握手依赖 |
| Node.js | 18+（推荐 24） | **仅 NetherNet 需要** |

### 第一步：关闭正版验证

在 `server.properties` 中设置（两项必须同时为 `false`，否则 BDS 不启动）：

```properties
online-mode=false
allow-list=false
```

> ⚠️ 关闭后任何人都能用任意名称进服。请只在自己的服务器/内网使用。

### 第二步：安装

从 [Releases](https://github.com/BCZZB/endstone-bot/releases) 下载与服务器 Python 版本匹配的 wheel，放进 BDS 的 `plugins/` 目录，或：

```bash
pip install endstone_bot-4.3.0-cp311-cp311-*.whl
```

Release 中的 wheel 已包含加密后的协议核心，开箱即用。

### 第三步：召唤第一个假人

进服后输入 `/bot` 打开表单，或直接用命令：

```text
/bot spawn TestBot      # 在脚下召唤
/bot list               # 查看在线状态与坐标
/bot here TestBot       # 传送到身边
/bot say TestBot 你好    # 让假人发言
/bot remove TestBot     # 删除
```

假人会在玩家列表里真实出现。服务器重启后无需重新召唤——它会自动重连并回到最后的位置。

## 兼容性实测

| BDS 版本 | 协议号 | 登录 | 出生 | 聊天 | 传送 | 20 秒保活 |
|----------|--------|------|------|------|------|-----------|
| 1.26.63.1 | 2225 | ✅ | ✅ | ✅ | ✅ | ✅（NetherNet） |
| 1.26.51.1 | 2193 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 1.26.44.3 | 2168 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 1.26.32.2 | 1001 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 1.21.x | 819 ~ 827 | ❌ 旧版登录链 | — | — | — | — |

仅支持 1.26.10+ 的 OIDC 离线登录；Endstone 0.11 本身也只支持 1.26.x，故不做向下适配。

## 命令

| 命令 | 说明 |
|------|------|
| `/bot` | 打开 GUI 主菜单 |
| `/bot spawn <名称>` | 在脚下召唤假人 |
| `/bot remove <名称\|all>` | 删除假人（`all` 需 OP） |
| `/bot list` | 列出假人、在线状态与坐标 |
| `/bot tp <名称> <玩家>` / `<x> <y> <z>` | 传送到玩家或坐标 |
| `/bot here <名称>` | 传送到你身边 |
| `/bot say <名称> <消息>` | 让假人发言（≤256 字符） |
| `/bot status` | 查看配置、传输、版本、Node.js 与依赖状态 |
| `/bot check` | 重新检测是否关闭正版验证 |
| `/bot reload` | 重载配置（管理员） |

权限节点 `endstone_bot.command` 默认所有人可用。假人主人管理自己的假人，OP 与控制台可管理全部。

## 配置

首次启动生成 `plugins/endstone_bot/config.json`，损坏时自动备份并恢复默认。

```json
{
  "host": "127.0.0.1",
  "port": 0,
  "transport": "auto",
  "nethernet_signaling": "auto",
  "reconnect_delay": 3.0,
  "max_reconnect_delay": 30.0,
  "max_bots": 20
}
```

| 字段 | 默认 | 说明 |
|------|------|------|
| `host` / `port` | `127.0.0.1` / `0` | 目标地址；`port=0` 表示从 `server.properties` 读取 |
| `transport` | `auto` | `auto` / `raknet` / `nethernet`；`auto` 先试 RakNet PING，再试 NetherNet |
| `nethernet_signaling` | `auto` | UDP 7551 不通时可固定为 `http` |
| `reconnect_delay` / `max_reconnect_delay` | `3.0` / `30.0` | 重连退避的初值与上限（秒） |
| `max_bots` | `20` | 假人数量上限（1–100） |

完整字段与容错行为见 [使用指南](docs/guide/endstone-bot-guide.html)。

## 常见问题

<details>
<summary>日志提示 online-mode=true，或断开原因 46 / 92 / 106</summary>

服务端开了正版验证。自签名身份无法绕过 Mojang 证书校验，需设置 `online-mode=false` 与 `allow-list=false` 后重启。
</details>

<details>
<summary>提示 Node.js 未安装 / npm install 失败</summary>

NetherNet 需要 Node.js 18+。网络受限时设置镜像：`npm config set registry https://registry.npmmirror.com`，删除 `plugins/endstone_bot/nethernet/` 后执行 `/bot reload`。
</details>

<details>
<summary>远程服务器 NetherNet 连不上</summary>

UDP 7551 可能被防火墙拦截。放行 TCP 游戏端口，或设置 `nethernet_signaling: "http"`。
</details>

<details>
<summary>假人重启后消失 / 一直不在线</summary>

假人会自动重连并按最后坐标恢复。若始终不在线，查看日志断开原因并对照上方[兼容性实测](#兼容性实测)。
</details>

## 文档

- 📖 [完整使用指南](docs/guide/endstone-bot-guide.html) — 安装、命令、权限、持久化、FAQ
- 🔒 [安全策略](SECURITY.md) — 漏洞报告渠道与安全设计
- 🤝 [贡献指南](CONTRIBUTING.md) — 开发环境、构建与测试
- 📋 [更新日志](CHANGELOG.md) — 版本演进与修复记录

## 开源边界

本仓库开源的是**插件层**（命令、GUI、配置、假人管理、持久化、自动重连），许可证为 MIT。

负责"假人进服"的协议核心 `endstone_bot.protocol`（RakNet、NetherNet 桥接、登录与加密会话）**不开源**，以 PyArmor 加密后随 Release 分发：

- **只想使用**：从 [Releases](https://github.com/BCZZB/endstone-bot/releases) 下载对应 Python 版本的 wheel 即可。
- **想改插件层**：可直接阅读、修改本仓库代码；运行前需取得加密核心并注入（见[贡献指南](CONTRIBUTING.md)）。

## 许可证

插件层代码以 [MIT License](LICENSE) 发布。闭源的 `endstone_bot.protocol` 不在该许可证范围内；发行包的使用另见其附带的许可条款。

---

<div align="center">

Made with ⚒️ for the Minecraft Bedrock community.

</div>
