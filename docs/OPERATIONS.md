# 本机运行

## 前置条件

- Python 虚拟环境位于仓库根目录 `.venv/`。
- Python 依赖通过 `requirements.txt` 安装，直接版本锁定在 `requirements.lock`。
- 控制台构建需要 Node 与 `frontend/package-lock.json`；运行已构建的页面不需要 Node。

## 公开合成演示

```bash
zsh backend/scripts/start_local_demo.sh
curl http://127.0.0.1:8010/api/v1/health/live
zsh backend/scripts/stop_local_demo.sh
```

该脚本固定关闭外部模型、正式数据库、Worker 和真实连接器，只使用仓库内公开合成夹具。服务无法启动时检查 `runtime/public-demo/uvicorn.log`；脚本不会接管或停止已占用的端口。

## 受控 Pilot

Pilot 仅允许在 `127.0.0.1:8011` 上运行，且依赖仓库外的私有配置和已授权数据。执行迁移、恢复、真实导入、外部调用或备份覆盖前，必须先确认授权、可恢复备份和对应的发布边界。不要把公开演示的存活检查表述为 Pilot 或浏览器验收完成。

## 日常检查

```bash
curl http://127.0.0.1:8011/api/v1/health/live
curl http://127.0.0.1:8011/api/v1/health/ready
```

`live` 只说明进程可响应；`ready` 只说明当前配置的依赖状态。两者都不能替代登录页面、数据导入或真实业务结果的验收。
