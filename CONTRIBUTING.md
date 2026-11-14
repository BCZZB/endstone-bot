# 贡献指南

## 开发环境

```bash
git clone https://github.com/BCZZB/endstone-bot.git
cd endstone-bot

python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

pip install build
```

## 构建与测试

```bash
# 构建 whl
python -m build

# 语法检查
python -m compileall -q endstone_bot

# 单元测试
python -m unittest discover -s tests -v

# 安装到 BDS 测试
pip install dist/*.whl
```

协议层联调需要一台 `online-mode=false` 的本地 BDS，可用下面的脚本验证登录与出生：

```python
from endstone_bot.protocol import BedrockSession, detect_server

info = detect_server("127.0.0.1", 19132)
session = BedrockSession("127.0.0.1", 19132, "ProbeBot", info["protocol"], info["version"])
session.connect()
while not session.spawned:
    session.pump(0.05)
    session.tick()
print("spawned at", session.x, session.y, session.z)
```

## 代码规范

- Python：类型注解齐全（`from __future__ import annotations` 风格），模块、类、方法带中文 docstring，私有方法用 `_` 前缀
- 协议包格式：修改 `protocol/` 下的包结构时，要对照目标 BDS 版本实际抓包验证，并在 CHANGELOG 里记录
- 兼容性：`bots.json` 的读写要保持向后兼容，破坏性变更需要在 CHANGELOG 标注

## 提交规范

提交信息使用中文或英文，格式：

```text
<类型>: <简述>

类型：
  feat     新功能
  fix      修复
  refactor 重构
  docs     文档
  chore    构建/工具
```

## 提交 Pull Request

1. Fork 仓库并创建特性分支：`git checkout -b feat/your-feature`
2. 提交改动并推送
3. 创建 PR 并描述改动内容与测试情况
4. 确保所有命令与 GUI 路径在真实 BDS 环境中测试通过

## 许可证

提交贡献即表示你同意将贡献以 [MIT License](LICENSE) 授权。

## 行为准则

- 保持友善与专业
- 对事不对人
- 尊重不同水平的贡献者
