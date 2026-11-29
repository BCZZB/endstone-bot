# 贡献指南

感谢你愿意参与 Endstone Bot 插件层的开发。本仓库开源的是**插件层**（命令、GUI、配置、假人管理、持久化、自动重连，MIT 许可证）；负责假人进服的协议核心 `endstone_bot.protocol` 不开源，以 PyArmor 加密后随 Release 分发。

## 开发环境

```bash
git clone https://github.com/BCZZB/endstone-bot.git
cd endstone-bot

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install build cryptography
```

## 构建与测试

```bash
# 语法检查
python -m compileall -q endstone_bot

# 单元测试
python -m unittest discover -s tests -v

# 构建 whl
python -m build
```

只有插件层代码时也能构建出 wheel，但插件启用时会提示缺少协议核心。要在本地运行完整功能，需要先取得与你 Python 版本匹配的加密核心 wheel，再注入源码树：

```bash
# 把核心 wheel 放进 core-wheel/ 目录
python tools/inject_core.py core-wheel
```

`tools/inject_core.py` 会从核心 wheel 中提取 `endstone_bot/protocol` 与 PyArmor 运行时目录，复制到源码树。脚本会按当前解释器版本（`cpXY`）自动挑选匹配的 wheel。

> 维护者发布时，Release 工作流通过 `CORE_REPO_TOKEN` secret 从闭源核心仓库下载对应 Python 版本的加密产物，再注入并构建——因此 Release 附件是包含加密核心的完整 wheel。

## 协议层联调

需要一台 `online-mode=false` 的本地 BDS，以及已注入的协议核心：

```python
from endstone_bot.protocol import BedrockSession, detect_server

info = detect_server("127.0.0.1", 19132)
session = BedrockSession(
    "127.0.0.1", 19132, "ProbeBot",
    info["protocol"], info["version"],
)
session.connect()
while not session.spawned:
    session.pump(0.05)
    session.tick()
print("spawned at", session.x, session.y, session.z)
```

## 代码规范

- **类型注解**：Python 代码使用完整类型注解，沿用 `from __future__ import annotations` 风格
- **注释语言**：模块、类、方法带中文 docstring，私有方法用 `_` 前缀
- **包结构**：修改 `protocol/` 下的包格式时，必须对照目标 BDS 版本实际抓包验证，并在 CHANGELOG 中记录
- **兼容性**：`bots.json` / `config.json` 的读写要保持向后兼容；破坏性变更需在 CHANGELOG 明确标注
- **版本号**：插件版本与 `__init__.py` 中的 `__version__` 保持同步

## 提交规范

提交信息使用中文或英文，格式为 `<类型>: <简述>`：

| 类型 | 含义 |
|------|------|
| `feat` | 新功能 |
| `fix` | 修复 |
| `refactor` | 重构 |
| `docs` | 文档 |
| `chore` | 构建 / 工具 |

## 提交 Pull Request

1. Fork 仓库并创建特性分支：`git checkout -b feat/your-feature`
2. 提交改动并推送到你的分支
3. 创建 PR，描述改动内容与测试情况
4. 确保所有命令与 GUI 路径在真实 BDS 环境中测试通过

## 许可证

提交贡献即表示你同意将贡献以 [MIT License](LICENSE) 授权。协议核心不在本仓库贡献范围内。

## 行为准则

- 保持友善与专业
- 对事不对人
- 尊重不同水平的贡献者
