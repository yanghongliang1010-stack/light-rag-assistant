# 本机 Pilot Web 部署

本机 Pilot Web 固定地址为`http://127.0.0.1:8011/`。它与旧的公开演示`8010`端口隔离，不占用、不停止也不复用公开演示进程。

首次正式安装 Web（在当前 macOS 用户登录会话中保持运行）：

```bash
zsh scripts/install_pilot_web_launch_agent.sh
```

需要启用数据导入、任务状态和 Worker 就绪证明时，再安装本机导入运行时：

```bash
zsh scripts/install_pilot_import_runtime.sh
```

导入脚本只为 Worker 固定关闭外部 AI，并把 Redis 限制在`127.0.0.1:16379`；Web
仍可使用已经批准的 Pi/DeepSeek 配置。Worker 固定单并发，避免 Celery 在本机默认
派生多个子进程。两个安装脚本都可重复执行：重新安装 Web 不会再把已启用的
Redis/Worker 覆盖为关闭，重载前会等待旧 LaunchAgent 退出。

临时前台/后台启动（关闭当前终端任务后不保证持续运行）：

```bash
zsh scripts/start_pilot_web.sh
```

停止：

```bash
zsh scripts/stop_pilot_web.sh
```

启动脚本和 LaunchAgent 只在本机`.env`明确为`QA_CORE_ENV=pilot`、已批准的 DeepSeek Pi 配置可用、私有根目录与`.env`权限受控时运行。它固定监听`127.0.0.1:8011`，不开放局域网或公网。Web 启动本身不投递导入任务；是否连接已安装的 Redis/Celery Worker 由`.env`中的导入开关决定。聊天运行时为`pi`，但 ToolRegistry 只读取仓库内公开合成 Mock 数据；模型不接触 Pilot 导入批次、私有文件或写工具。应用日志、PID 与 LaunchAgent 标准输出仅写入仓库外私有运行区；LaunchAgent 本身只保存在当前用户的`~/Library/LaunchAgents/`，不进入 Git。

首次冷启动可能需要数十秒完成应用初始化。两个启动入口都会静默轮询回环存活检查，最长等待 45 秒；存活端点本身是异步、无数据库/Redis/模型依赖的处理器，不受同步业务请求线程池排队影响。在此期间不会把预期的“连接尚未建立”打印成错误。超过窗口才会明确报告启动失败，并指向私有运行日志。

首次启动后，负责人应在浏览器打开上述地址并使用既有管理员账号登录。未登录访问受保护接口必须返回`401`；成功登录后才可进行后续真实数据受控试运行。管理员密码不写入本文件、日志或命令。
