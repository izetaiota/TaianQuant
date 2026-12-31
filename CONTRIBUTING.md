# 参与贡献 TaianQuant

感谢对 **TaianQuant** 的关注与支持！

## 开发环境准备

1. 启动基础中间件：
   ```sh
   docker compose up -d
   cp .env.example .env
   ```
   在 `.env` 中填入有效的 `TUSHARE_TOKEN`。
2. 安装并运行后端：
   ```sh
   python -m venv venv
   ./venv/bin/python -m pip install -r requirements.txt
   ./venv/bin/python -m alembic upgrade head
   ./venv/bin/python -m uvicorn app.main:app --reload
   ```
3. 安装并运行前端：
   ```sh
   cd frontend
   pnpm install
   pnpm dev
   ```

## 提交前检查

提交 PR 前请确认以下检查全部通过（与 [CI](.github/workflows/ci.yml) 对齐）：

```sh
# 后端代码检查与单元测试
./venv/bin/python -m ruff check app/ tests/
./venv/bin/python -m unittest discover -s tests -t .

# 前端构建（同步生成 auto-import .d.ts）、类型检查、Lint 与测试
cd frontend
pnpm exec vite build
pnpm exec vue-tsc --noEmit
pnpm run lint:code
pnpm run test
```

## 编码与安全约定

- **严禁提交真实密钥**：不要在代码、测试或文档中写入真实的 API Key、Token、Cookie 或个人隐私路径。
- **边界校验**：涉及外部数据源、文件上传、SSRF/URL 代理、SQL 参数或权限控制的改动，必须补充对应单元测试。
- **纯 A 股优先**：核心市场口径（交易日历、涨跌停规则、T+1 结算、前复权）严格遵守沪深北 A 股规范，避免未来函数（需通过无前视截断测试）。
- **无破坏性依赖外部接口**：单元测试不应强依赖外网或生产数据库，需可离线独立运行。
