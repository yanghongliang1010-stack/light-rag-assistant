# 开发与维护

## 依赖与构建

```bash
.venv/bin/python -m pip install -r requirements.txt
cd frontend && npm ci && npm run build
```

Vite 产物固定写入 `backend/app/static/`。修改前端资源时，应同步检查入口资源版本和静态页面加载，避免浏览器继续使用缓存资源。

## 自动化检查

```bash
cd backend && ../.venv/bin/python -m unittest discover -s tests -q
zsh backend/scripts/run_stability_release_checks.sh
git diff --check
```

回归运行在 `QA_CORE_ENV=test`，应使用公开合成夹具并禁用外部模型。新增功能至少覆盖正常路径、失败路径和权限/数据边界；页面改动还需要浏览器验收。

## 数据库与目录约定

- 数据库结构通过根目录 `alembic.ini` 和 `backend/migrations/` 的线性迁移演进。
- 迁移先在合成测试库验证；真实 Pilot 迁移需要独立授权、迁移前备份和恢复核对。
- `frontend/` 和 `backend/` 是运行时代码根目录；`docs/` 只存当前维护说明。
- 不提交 `.env`、`runtime/`、上传文件、私有数据、`node_modules/`、备份或任何密钥。
