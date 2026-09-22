# QA Core 后端代码区

## 模块说明

本目录包含所有运行时后端代码及其配套测试、迁移、脚本、公开夹具、基准和
Pi 本地运行时。启动 FastAPI 前先进入本目录，使 `app` 成为明确的 Python
导入根；Python 虚拟环境、根配置和文档仍放在仓库根目录。

## 核心流程

1. `app/` 提供 FastAPI、RAG、导入、权限、智能体和可观测性能力。
2. `data/` 提供仅用于公开演示与固定回归的夹具。
3. `migrations/` 由仓库根目录的 `alembic.ini` 调度数据库结构演进。
4. `scripts/`、`benchmarks/` 与 `tests/` 分别承担受控运维、性能回归和功能验证。
5. `pi/` 和 `pi-runtime/` 仅承载本地 Pi 白名单工具扩展与 RPC 桥接。

## 常用命令

```bash
# 从仓库根目录启动公开合成演示
zsh backend/scripts/start_local_demo.sh

# 从仓库根目录运行完整公开合成回归
zsh backend/scripts/run_stability_release_checks.sh

# 仅运行后端单元测试
cd backend && ../.venv/bin/python -m unittest discover -s tests -q
```

边界：本目录不存放真实业务数据、密钥或部署私有运行数据；这些内容只能位于
仓库外的受控私有区。
