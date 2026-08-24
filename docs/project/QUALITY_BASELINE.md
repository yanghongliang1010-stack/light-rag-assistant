# QA Core 代码质量基线

> 状态：`0.1-verified`（隔离 Python 3.12.0 环境中的格式、静态检查、75 项合成单元测试和编译检查通过）
> 确认日期：2026-08-23
> 适用范围：公开演示代码与合成单元测试；不读取 DataCo 私有数据

## 1. 固定工具与职责

| 检查 | 命令 | 证明什么 | 不证明什么 |
| --- | --- | --- | --- |
| 格式 | `python -m ruff format --check .` | Python 源码符合统一格式 | 业务逻辑正确 |
| 静态检查 | `python -m ruff check .` | 基线语法/未使用导入/导入顺序检查通过 | 运行时依赖、数据库或网络行为正确 |
| 单元测试 | `python -m unittest discover -s tests -v` | 公开合成样例与 Mock 断言通过 | 真实数据、云端服务、浏览器或 Pilot 正确 |
| 字节码编译 | `python -m compileall -q app tests benchmarks` | 被检查源码可被当前解释器编译 | 导入依赖或业务流程可运行 |

Ruff 固定为`0.16.1`并写入`requirements.lock`。规则集刻意从`E4`、`E7`、`E9`、`F`与`I`开始，避免在没有业务需求的情况下引入大量风格性或重构性规则。三个命令行工具（两个 benchmark 和百炼连通性校验）豁免`E402`，因为它们需要先把仓库根目录加入`sys.path`；该豁免不适用于应用或测试代码。

## 2. 测试数据与网络边界

- 全部单元测试只使用仓库中的公开演示 JSON/TXT、测试文件内的内联合成样例或`tempfile`临时目录；不得读取`PrivateData/qa-core`。
- 涉及百炼或生成接口的测试通过`unittest.mock.patch`替代网络调用，并只使用`example.test`或测试值；CI 环境固定`RAG_PROVIDER=local`与`QA_CORE_EXTERNAL_AI_ENABLED=false`。
- CI 不启动 API、PostgreSQL、Redis、Celery 或浏览器；它只安装锁定依赖并运行格式、静态、测试与编译检查。

## 3. 本机和 CI 的使用方式

安装已单独获授权且完成后，在项目根目录执行：

```bash
python -m ruff format --check .
python -m ruff check .
python -m unittest discover -s tests -v
python -m compileall -q app tests benchmarks
```

提交前需要四项都通过。GitHub Actions 的[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)使用相同顺序和 Python 3.12.0；远端 CI 成功只证明受控代码检查，不替代本机 API、浏览器或真实数据试运行。

## 4. 当前验证边界

本次已在项目根目录的 Git 忽略`.venv`中验证：CPython 3.12.0、`pip check`无冲突、`python -m ruff check .`通过、`python -m ruff format --check .`通过、`python -m unittest discover -s tests -v`共 75 项通过、`python -m compileall -q app tests benchmarks scripts demo.py chat_demo.py ecommerce_demo.py`通过。测试进程使用`RAG_PROVIDER=local`、`QA_CORE_ENV=test`、`QA_CORE_EXTERNAL_AI_ENABLED=false`和`QA_CORE_TESTING=true`；没有启动服务或访问真实数据。远端 GitHub Actions 尚未在本次工作中触发或观察，不能写为远端 CI 已通过。
