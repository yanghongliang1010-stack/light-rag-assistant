# 本机 Pilot Web 部署

本机 Pilot Web 固定地址为`http://127.0.0.1:8011/`。它与旧的公开演示`8010`端口隔离，不占用、不停止也不复用公开演示进程。

首次正式安装（在当前 macOS 用户登录会话中保持运行）：

```bash
zsh scripts/install_pilot_web_launch_agent.sh
```

临时前台/后台启动（关闭当前终端任务后不保证持续运行）：

```bash
zsh scripts/start_pilot_web.sh
```

停止：

```bash
zsh scripts/stop_pilot_web.sh
```

启动脚本和 LaunchAgent 只在本机`.env`明确为`QA_CORE_ENV=pilot`、外部 AI 明确关闭、私有根目录与`.env`权限受控时运行。它固定监听`127.0.0.1:8011`，不开放局域网或公网；不导入数据、不启动 Redis/Celery Worker、不调用外部模型。应用日志、PID 与 LaunchAgent 标准输出仅写入仓库外私有运行区；LaunchAgent 本身只保存在当前用户的`~/Library/LaunchAgents/`，不进入 Git。

首次启动后，负责人应在浏览器打开上述地址并使用既有管理员账号登录。未登录访问受保护接口必须返回`401`；成功登录后才可进行后续真实数据受控试运行。管理员密码不写入本文件、日志或命令。
