# Windows 上必须在事件循环创建前设置 SelectorEventLoop，
# 否则 ProactorEventLoop 与 asyncpg 的 SSL 握手不兼容导致连接失败。
# 此文件必须是入口点，直接用 python run.py 启动。
import sys
if sys.platform == "win32":
    import asyncio
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import asyncio
print(f"[run.py] 事件循环策略: {type(asyncio.get_event_loop_policy()).__name__}")

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,    # Windows reload 模式用子进程，子进程会重置事件循环策略
    )
