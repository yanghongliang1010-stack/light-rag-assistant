# QA Core 本地公开演示启动与停止

> 状态：`0.1-verified`（全新依赖环境、公开演示启动、存活检查与正常停止均已验证）
> 确认日期：2026-08-23
> 范围：当前 Mac 的公开合成演示；不是正式 Pilot 部署

## 1. 启动前提

在项目根目录运行。需要 CPython 3.12.0 和已安装依赖的`.venv`；首次准备使用：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

不需要`.env`、数据库、Redis、Celery、真实业务数据或外部 AI Key。启动脚本会固定`RAG_PROVIDER=local`、`QA_CORE_ENV=dev`和`QA_CORE_EXTERNAL_AI_ENABLED=false`，并且仅绑定`127.0.0.1:8010`。

## 2. 一键启动

```bash
zsh scripts/start_local_demo.sh
```

脚本以`nohup`在 Git 忽略的`runtime/public-demo/`启动后台进程并写入 PID/受控日志；关闭启动终端不会使演示退出。只有在本机`/health/live`可访问时才报告启动成功。成功后访问`http://127.0.0.1:8010/docs`；也可用下列命令检查进程存活：

```bash
curl http://127.0.0.1:8010/api/v1/health/live
```

如果启动失败，先查看`runtime/public-demo/uvicorn.log`。常见原因是`.venv`未安装、8010 端口已被占用或当前受限环境禁止绑定本机端口。端口被占用时，脚本会拒绝接管或停止未知进程；先运行`lsof -nP -iTCP:8010 -sTCP:LISTEN`确认来源。端点返回不代表登录、真实数据导入、数据库、Redis、Worker 或 Pilot 就绪。

## 3. 一键停止

```bash
zsh scripts/stop_local_demo.sh
```

停止脚本只读取本项目运行目录中的 PID，并在发送`TERM`信号前核对该进程命令包含`uvicorn app.main:app`。PID 无效时只清理过期 PID 文件；等待 10 秒仍未退出时不会强制终止。

## 4. 运行边界

- 只能在本机通过`127.0.0.1`访问；不要改成`0.0.0.0`、局域网或公网地址。
- `data/`内容仅为公开演示数据；不要通过该脚本接入或复制真实业务数据。
- 该脚本不是`launchd`、容器、服务守护或生产部署方案；正式 Pilot 仍需完成登录、数据库、导入、队列、监控、备份和单独的发布门禁。
- 已验证：无`.env`和既有`.venv`的临时副本可按本文创建 Python 3.12.0 环境、安装锁定依赖并通过 85 项自动测试；当前 Mac 的公开演示已通过脚本启动、`/health/live`返回`ok`并由停止脚本正常退出。
- 未验证：浏览器实际打开 Swagger、登录、真实数据导入、数据库、Redis、Worker 和 Pilot；这些不能由本手册或健康端点推断为可用。
