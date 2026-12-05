# 更新日志

本项目的所有显著变更都会记录在此文件中。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [4.3.2] - 2026-12-05

### 修复

- 修复"出生死锁"：部分服务端（Endstone 0.11.11 / BDS 1.26.51）只发 `PLAY_STATUS status=0`、
  从不发 `status=3`，导致假人永久停在"未出生"、移动/传送全部无效。现在 `StartGame` 解析坐标后
  主动发送 `SetLocalPlayerAsInitialized` 完成出生握手（幂等，与 status=3 分支不冲突），
  出生成功率由约 2/3 提升到 5/5
- 新增诊断日志：出生握手、`play_status` 收到的 status 值、传送目标坐标，便于排查
- 未出生且动作暂缓时每 5 秒提示一次（避免刷屏）
- GUI 表单按钮文字由亮色改为黑色系（`§0`/`§8`），浅灰按钮底上对比度更高、更清晰

## [4.3.1] - 2026-12-05

### 修复

- 修复 BDS 1.26.51（协议 2193）登录失败：短 Pong 兜底默认协议由过时的
  `1001 / 1.26.32.2` 更新为 `2193 / 1.26.51`，与当前主流服务端一致；
  此前用错误协议登录会被服务端以 reason=70 拒绝
- `/bot status` 自检的协议映射表补充 `2193 → 1.26.51`，不再显示为未知版本
- 断开提示不再武断归因于"正版验证未通过"，改为同时提示协议不匹配的可能

## [4.3.0] - 2026-11-14

### 变更

- 移除云控：不再进行云端授权校验、机器码采集、云端公告、错误日志上传和隐私协议门禁；
  删除 `cloud.py`、`/bot privacy|notice|report` 命令、GUI 隐私表单和 `cloud.json`
- 项目拆分为开源插件层与闭源协议核心：插件层以 MIT 协议发布，
  `endstone_bot.protocol`（假人进服核心）继续以 PyArmor 加密发行

### 修复

- `bots.json` 中 `name` 为 `null` 的记录不再被恢复成名为 `None` 的假人
- NetherNet 侧车退出时显式关闭 stdin/stdout/stderr，长期重连不再泄漏文件描述符
- `wheel` 标签按实际打包的 PyArmor 平台生成 `cpXY-cpXY-<platform>`，不再把原生扩展标成 `any`
- RakNet Pong 兜底探测复用同一 socket，并校验回显时间戳，避免误判其他 UDP 响应
- `/bot status` 与文档一致，所有有 `endstone_bot.command` 权限的玩家均可查看

## [4.2.0] - 2026-11-13

### 新增

- 云授权、云端公告与错误日志上报（4.3.0 已移除）
- PyArmor 加密发行构建 `build_encrypted.py`，按 Python 3.11–3.15 矩阵构建

### 修复

- BDS 1.26.x 的 RakNet Pong 不携带 MOTD 时，探测不再误报"服务器不可达"，
  而是按在线处理并使用兼容的默认协议号
- wheel 标签改为随解释器版本生成，装到错误的 Python 版本时 pip 会直接拒绝

## [4.1.4] - 2026-11-13

修复 4.1.3 复查发现的问题。

### 修复

- `reconnect_delay` / `max_reconnect_delay` 为 `NaN` 或 `Infinity` 时未被清洗：
  NaN 会让 `Event.wait()` 立即返回，重连变成零间隔死循环；Infinity 会抛 `OverflowError`
  并让假人线程反复崩溃重启
- `/bot reload` 后不再丢失 `server.properties` 中的 `server-port`（此前会回退到 19132）
- 配置端口为 0 且找不到 `server.properties` 时，实际连接也使用 19132，而不是端口 0
- 假人在 `resolve()` 期间被删除时不再继续登录；`stop()` 的同步等待从 2 秒缩短到 0.2 秒，
  避免 `/bot remove all` 阻塞服务端主线程
- `preflight_error()` 使用 `node_ok()` 判断，Node.js 版本过低时不再误报"未发现配置问题"
- NetherNet 桥接启动改为按字节读取 stdout，自定义桥接输出不带换行的半行时不再永久卡死
- 命令冷却表超过 512 条时清理 10 分钟未使用的记录

## [4.1.3] - 2026-11-13

修复 4.1.2 复查发现的问题。

### 修复

- `/bot tp` 与 `/bot say` 始终提示用法：`message` 是贪婪参数，会把剩余整行合并成一个字符串；
  命令用法改为 `[action] [name] [args: message]`，`/bot tp` 同时兼容 `x y z` 合并传入
- `bots.json` 中超过 `max_bots` 的记录不再被下一次保存静默删除，调大上限后重启即可恢复
- 使用自定义 `nethernet_bridge` 时不再强制安装 Node/npm，`/bot status` 也不再要求 Node
- `nethernet_available()` 与桥接的查找范围一致，只检查运行时目录及其直接上级
- 主动停止假人时不再打印虚假的"连接中断"警告
- `__version__` 与包版本同步

### 构建

- CI 先构建 wheel 再跑单元测试，`test_wheel` 不再让发版流水线必然失败

## [4.1.2] - 2026-11-13

针对 4.1.1 复查发现的剩余问题。

### 安全

- `read_varint` 限制最多 10 字节：全 `0xFF` 的解压数据不再产生平方级 CPU 占用
- ACK 按标准 RakNet 记录格式解析，待确认队列能正常清理
- 服务器探测只接受目标地址、回显时间戳且携带正确 MAGIC 的 Pong
- `/bot tp` 与 GUI 传送校验 `NaN` / `Infinity` 和 ±3000 万坐标边界
- GUI 主菜单与列表只显示当前玩家有权管理的假人
- NetherNet 只在运行时目录及其上一级查找 `node_modules`，桥接脚本复制到运行时目录后启动
- `bots.json` 恢复时按 `max_bots` 截断，手改文件不能绕过上限
- 桥接对 Python 端的写入增加 8 MiB 背压上限，处理不过来时主动断开

## [4.1.1] - 2026-11-13

安全与稳定性修复，对应代码审计报告。

### 安全

- GUI 的传送、发言、删除全部校验 `can_manage`，非主人不能操作他人假人
- `/bot list` 普通玩家只看到自己的假人；`/bot status` 仅管理员可用，不再泄露路径与连接信息
- RakNet 只接受目标服务器地址的 UDP 回包，本机其他端口伪造的断开包不再生效
- NACK 单区间与单包重传数量设上限，阻止 `0..0xFFFFFF` 这类放大攻击
- 分片重组、乱序帧、待确认数据报都加了容量上限，畸形包不再可能撑爆内存
- 解压输出限制为 8 MiB；握手 JWT 校验 `alg=ES384` 与 `exp`
- NetherNet 桥接增加一次性令牌认证，身份私钥改由 stdin 传入，不再出现在进程环境变量里
- `npm install` 增加 `--ignore-scripts`
- 假人创建、发言、验证检测增加按发送者的冷却时间

### 修复

- 表单回复不是 JSON 数组时（如 `{"a":1}`）不再抛未捕获异常
- `config.json` 并发保存改用唯一临时文件 + 原子替换，不再互相截断
- 探测到的传输方式写入 `detected_transport`，重启后不会退回 RakNet
- 版本号允许 4 段（如 `1.26.63.1`），不再被当成非法值清空
- NetherNet 未绑定传输时关闭会话不再触发 `AttributeError`
- 服务器探测返回 `players: "many"` 等非数字字段时不再导致启动失败
- 完整登录成功后重置重连退避，避免一次故障后长期保持 30 秒间隔

## [4.1.0] - 2026-11-08

### 新增

- 支持 BDS 1.26.60+ 的 NetherNet（WebRTC）传输，已在 1.26.63.1（协议 2225）上验证登录、出生、聊天、传送和保活
- 内置 Node 侧车 `nethernet_bridge.js`：优先局域网发现（UDP 7551），失败后回退 HTTP 信令（`POST /v1/join/{id}`）
- 自动探测传输方式：RakNet PING 失败后改用 `GET /v1/join`，结果写入配置
- 新增配置项 `transport`（auto / raknet / nethernet）、`nethernet_signaling`（auto / lan / http）、
  `nethernet_bridge`（自定义桥接命令）与 `max_bots`（假人上限）
- 首次使用 NetherNet 时自动在插件数据目录执行 `npm install nethernet`

### 修复

- NetherNet 下的 Bedrock 帧格式：无 `0xFE` 批次头、不启用 AES，仅保留 1 字节压缩标记
- NetherNet 的 `ServerToClientHandshake` 只回 `ClientToServerHandshake`，不再错误启用 AES
- HTTP 信令的 offer 携带与登录一致的 `a=identity`，修复 37（IdentityNotAllowed）与 92 断开

### 容错与检查

- 配置值越界自动限制、类型错误回退默认值并逐条提示；`config.json` 损坏自动备份为 `.broken` 后重建
- `host` 误填 `0.0.0.0` / `::` 等监听地址时自动改为 `127.0.0.1`
- 新增 `/bot status`：查看配置路径、传输方式、版本、Node.js、依赖与当前问题
- 启动、创建、重载时检查 `online-mode`、Node.js 与 `max_bots` 上限，并给出处理建议
- 创建假人时校验名称格式、重名、与在线玩家重名、坐标 `NaN` / `Infinity`
- 空消息或超过 256 字符的聊天会被拒绝
- `bots.json` 损坏或记录非法时跳过坏记录且不覆盖原文件；异常坐标归零
- `npm install nethernet` 失败后缓存错误，避免每次重连重复安装

## [4.0.0] - 2026-11-08

### 重构

- 假人改为**纯 Python 协议客户端**：直接实现 RakNet + Bedrock 登录，RakNet 传输下不再依赖 NPC 实体、`SimulatedPlayer`、行为包或 Node 侧车
- 修复 OIDC 离线登录格式：证书链为空字符串、自签名令牌放入 `Token`，解决 `not_authenticated` 断开
- 修复 RakNet 可靠帧乱序导致的连续 GCM 校验和失败
- 修复 `Text` 与 `MovePlayer` 包格式，支持聊天与传送
- 适配 1.26.40+（协议 2168）的 `ResourcePackClientResponse` 与 `PlayerAuthInput` 新格式
- 修复 1.26.32 及更早版本 `PlayerAuthInput` 多写 4 字节导致的进服后掉线
- 修复 1.26.32 及更早版本传送包缺少 `TeleportData` 导致的掉线

### 删除

- 删除 AI 对话、行为包桥接、NBT / level.dat 编辑、SimulatedPlayer 相关代码
- 删除皮肤变体与行为系统

### 新增

- 启动时自动用自签名身份试登录，检测服务器是否关闭正版验证（`online-mode=false`）
- 新增 `/bot check` 手动重新检测，GUI 主菜单与日志同步显示验证状态
- 检测到 `online-mode=true` 时拒绝召唤假人，并给出明确提示
- 协议号 / 版本自动探测、配置自动读取 `server.properties`
- GUI：创建、列表、传送到玩家/坐标、发言、删除、全部删除
- 断线自动重连（指数退避）与位置持久化

## [3.2.3] - 2026-08-21

### 修复

- 移除 WebSocket/HTTP 实验性通信代码，恢复纯净的 scriptevent 双向通信
- 修复行为包脚本 `action` 变量未定义问题，导致 scriptevent 收到但不处理
- 修复 `GameTest.register` → `register`（BDS 1.26.40+ API）
- 实机验证 scriptevent 双向通信正常工作（bot:ping → bot:pong）

## [3.2.2] - 2026-08-21

### 修复

- 行为包脚本兼容 BDS 1.26.40+：`GameTest.register` → `register`（新版 `@minecraft/server-gametest` API）
- 行为包 manifest 新增 `capabilities: ["script_eval"]`，确保 scriptevent 通信正常
- `_find_world_dir()` 搜索路径增加 `bedrock_server/worlds/`，兼容 Endstone 0.11.x 目录结构

### 兼容性

- 测试通过 Endstone 0.11.9 / BDS 1.26.44.3
- 兼容 Endstone 0.11.3 / BDS 1.26.12

## [3.2.1] - 2026-08-21

### 新增

- 行为包同时以散文件和 `.mcpack` 两种形式随 wheel 分发
- `_extract_behavior_pack()` 支持从 `.mcpack` 回退解压：
  - 内置散文件存在则直接复制（官方推荐目录形式）
  - 散文件缺失时自动从 `endstone_bot_bridge.mcpack` 解压到世界行为包目录
- 版本一致时跳过释放，避免覆盖玩家手动改动

### 兼容性

- 兼容 Endstone 0.11.x（0.11.3 及以上）与 BDS 1.26.x
- 行为包注册格式保持 `world_behavior_packs.json` 官方规范

## [3.2.0] - 2026-08-20

### 新增

- AI 结构化动作协议：模型返回 `reply/actions` JSON，可真正控制假人
- 动作白名单：`idle`、`station`、`follow`、`movehere`、`stop`、`say`
- entity 与 simulated 假人共用 AI 行为执行接口
- 每个“假人 + 玩家”保留最近 12 条短期对话记忆
- 固定 4 线程 AI 请求池、每玩家 4 秒冷却、每个假人单请求锁
- 游戏内 GUI 新增“AI 模型配置”和单假人“AI 设置”页面
- `/bot ai-config models` 获取模型列表，`clear` 清除配置
- 自动化测试：AI 响应过滤、HTTP 兼容、模型持久化、wheel 入口点

### 优化

- HTTP 在工作线程执行，消息发送与假人动作回到 Endstone 主线程
- API Key 配置文件权限自动设置为 `600`
- 未授权、限流、忙碌、未配置均提供明确玩家提示
- AI 错误不再作为普通公开聊天广播，只在控制台记录简化原因
- GitHub Actions 在构建前运行测试，并验证 `ai_client.py`、行为包和入口点

### 实机验证

- Endstone 0.11.9 / BDS 1.26.44.3 / Ubuntu Linux x86_64
- 本地 wheel `endstone_bot-3.2.0-py3-none-any.whl` 加载、启用、命令注册通过
- 控制台 `plugins` 返回 `Plugins (1): bot`
- `/bot ai-config get` 正常执行

## [3.1.2] - 2026-08-20

### 修复

- 修正 Endstone 插件入口点规范：入口组由 `endstone.plugin` 改为 `endstone`，入口名由 `endstone_bot` 改为 `bot`
- 修正命令注册语法：统一使用 `/bot [args: message]`，避免 `0-15`、`on|off` 等被 Endstone 命令解析器判定为语法错误
- 修正 `on_enable()` 初始化缩进，确保数据目录、持久化、自愈任务、行为包和 AI 客户端均正常初始化
- 修正聊天事件为 Endstone 原生 `PlayerChatEvent`
- AI 网络请求改为后台线程，避免阻塞服务器主线程
- AI 回复改用 `server.broadcast_message()` 广播

### 实机验证

- Endstone 0.11.9 / BDS 1.26.44.3 / Linux x86_64
- 控制台确认 `[Bot] Loading bot v3.1.2` 和 `[Bot] Enabling bot v3.1.2`
- `plugins` 命令返回 `Plugins (1): bot`

## [3.1.1] - 2026-08-19

### 新增

- **@ai AI 对话功能**：玩家在聊天框 `@假人名字` 即可唤醒 AI 与假人对话
  - 唤醒词：假人名字（叫什么就 @ 什么）
  - 权限控制：假人开启 AI + 玩家在白名单（或假人 owner / OP）
  - 新增 `ai_client.py`：OpenAI 兼容格式 AI 客户端（支持任意兼容 API）
  - 新增 `/bot ai <名字> on|off|add|remove|list`：AI 开关和成员管理
  - 新增 `/bot ai-config get|set|test`：全局 AI API 配置
  - AI 配置持久化到 `plugins/endstone_bot/ai_config.json`
  - `FakePlayer` 模型新增 `ai_enabled` / `ai_members` 字段
  - BeforeChatEvent 监听 `@假人名字` 唤醒词

## [3.1.0] - 2026-08-19

### 修复

- `/bot radius <名字> 0` 与 GUI 行为不一致：命令版 0 半径会创建 1×1 区块常加载区域，现改为只移除不创建
- simulated 假人生成时序：`_spawn_simulated_player` 在 `_bots` 注册之前发送，导致 `bot:spawned` 确认丢失、自愈重复重发；注册已提前，生成失败自动回滚
- simulated 假人行为系统失效：行为包侧假人无 actor 引用，idle/station/follow 全部静默无效；新增基于行为包坐标上报 + `bot:teleport` 的行为执行（位置守护 / 站桩 / 跟随）
- 删除 simulated 假人时行为包可能残留"幽灵玩家"：行为包失联期间移除命令记入待补发名单，恢复连接后自动补发
- 行为包未响应日志声称"自动降级为 entity"与实际行为不符，修正文案；README 同步更正
- `_list_bot_tickingareas` 兼容带序号前缀的输出格式（`- 0: bot_x: ...`），避免残留常加载区域漏清理
- 跟随行为跨维度时提前返回，避免跨维度 teleport 失败
- 皮肤命令权限检查提前到类型检查之前，避免非 owner 探测假人类型
- `_extract_behavior_pack` 同版本行为包跳过释放，避免覆盖玩家手动改动
- 清空全部后重置脏标记，防止定时任务回写空库
- 服务器关闭时不再向行为包发送移除命令（行为包随服务停止，SimulatedPlayer 自然消失）
- NBT list 元素类型为 END 但长度非 0 时防御性报错，避免位置指针错乱

## [3.0.0] - 2026-08-18

### 重写

- 假人管理逻辑整体重写，严格参照 [mcbes-manage-script](https://github.com/YueHua46/mcbes-manage-script) 的 fake-player 实现
- **移除旧版自制模拟刷怪系统**：不再包含任何周期性 spawn 怪物代码，`entity` 型假人通过 `tickingarea` 保持区块 ticking，原版刷怪系统自然工作

### 新增

- **Server UI GUI**（`/bot gui`）：主菜单、创建表单（16 款皮肤）、假人列表、管理菜单、行为设置、半径调节滑块、删除/清空确认；右键假人直接打开管理菜单
- **行为包桥接**：内置 `@minecraft/server-gametest` 行为包，支持真正的 `SimulatedPlayer`（simulated 类型假人）
- **自动部署**：首次启动自动释放行为包、注册 `world_behavior_packs.json`、编辑 `level.dat` 开启 Beta APIs 实验功能（自动备份）
- **scriptevent 鉴权**：启动时生成随机令牌，Endstone 与行为包双向消息均需携带，防止玩家伪造
- **simulated 坐标持久化**：行为包每 100 tick 上报坐标，重启后在最后位置恢复
- **自愈闭环**：周期性 ping 行为包，pong 携带玩家列表对照，丢失玩家自动重新生成
- **UUID 所有权**：假人记录新增 `ownerUuid`，优先按 UUID 判定管理权，防止名称重用越权
- **NBT DoS 防护**：读取深度限制 512、列表长度限制 1,000,000
- **脏标记批量落盘**：坐标高频变化只置脏标记，每 600 tick 统一写盘
- **并发保护**：共享状态加 `RLock`，迭代使用快照，消除字典并发修改异常

### 修复

- 持久化加载缺失：`_load_db()` 此前从未被调用，重启后假人丢失
- 名称校验补全字符集白名单（`^[a-zA-Z0-9_-]+$`），防止命令参数注入与 tickingarea 命令破坏
- 名称大小写绕过：索引统一小写化，`Bot` 与 `bot` 视为重名
- `world_behavior_packs.json` 解析异常时不再清空其他行为包注册
- 控制台执行命令时不再回退到第一个在线玩家的位置（隐私问题），改用世界出生点
- `format_date_time_beijing` 改用固定 UTC+8 时区，不受服务器时区影响
- `generate_id` 改用完整 UUID4，消除截断碰撞
- 行为包同名 spawn 改为幂等返回 `existed: true`，消除每 40 tick 的错误日志噪音

## [2.0.0] - 2026-08-17

- 移除自制模拟刷怪系统
- 适配 Endstone Python API 的基础假人框架

## [0.2.5] - 更早

- 旧版：NPC 实体生成 + tickingarea 常加载区域管理 + 模拟刷怪（已废弃）
