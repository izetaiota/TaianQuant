from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Project
    PROJECT_NAME: str = "TaianQuant"
    VERSION: str = "0.1.0"
    API_PREFIX: str = "/api/v1"

    # TimescaleDB (PostgreSQL)
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "taianquant"
    DB_PASSWORD: str = "taianquant123"
    DB_NAME: str = "taianquant"
    DB_SSL: bool = False
    AUTO_INIT_DB: bool = True  # 开发环境自动建表；生产环境建议设为 false 并由 alembic upgrade head 管控

    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    @property
    def DATABASE_URL_SYNC(self) -> str:
        return f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    @property
    def REDIS_URL(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # RabbitMQ
    RABBITMQ_HOST: str = "localhost"
    RABBITMQ_PORT: int = 5672
    RABBITMQ_USER: str = "taianquant"
    RABBITMQ_PASSWORD: str = "taianquant123"
    RABBITMQ_VHOST: str = "taianquant"

    @property
    def CELERY_BROKER_URL(self) -> str:
        return f"amqp://{self.RABBITMQ_USER}:{self.RABBITMQ_PASSWORD}@{self.RABBITMQ_HOST}:{self.RABBITMQ_PORT}/{self.RABBITMQ_VHOST}"

    @property
    def CELERY_RESULT_BACKEND(self) -> str:
        return self.REDIS_URL

    # Tushare (请通过 .env 配置，不要在源码中硬编码)
    TUSHARE_TOKEN: str = ""

    # 抖音采集
    DOUYIN_COOKIE: str = ""

    # 豆包大模型
    DOUBAO_API_KEY: str = ""
    DOUBAO_MODEL: str = "doubao-seed-2-1-pro-260915"
    DOUBAO_BASE_URL: str = "https://ark.cn-beijing.volces.com/api/v3"

    # AI 股票分析 — LLM 双档配置 (兼容 OpenAI SDK)
    # 快速档：用于各分析师节点，速度优先
    ANALYSIS_LLM_API_KEY: str = ""           # 留空则 fallback 到 DOUBAO_API_KEY
    ANALYSIS_LLM_BASE_URL: str = ""          # 留空则 fallback 到 DOUBAO_BASE_URL
    ANALYSIS_LLM_FAST_MODEL: str = "doubao-seed-2-1-lite-260915"
    # 深度档：用于研究总监节点，质量优先
    ANALYSIS_LLM_DEEP_MODEL: str = "doubao-seed-2-1-pro-260915"
    ANALYSIS_LLM_TEMPERATURE: float = 0.3
    ANALYSIS_LLM_MAX_TOKENS: int = 4096
    # Redis TTL (秒)
    ANALYSIS_PROGRESS_TTL: int = 7200

    # 新闻联播数据
    CCTV_NEWS_SOURCE_PRIORITY: str = "akshare,tushare"   # 取数源优先级，逗号分隔（当前 Tushare 无 cctv_news 权限，故 AkShare 优先）
    CCTV_NEWS_ENABLE_ANALYSIS: bool = True                # 是否对每条联播做AI分析

    # X（推特）数据源（twitterapi.io）
    TWITTERAPI_IO_KEY: str = ""                           # twitterapi.io API Key（Google 登录后获取）
    X_API_BASE_URL: str = "https://api.twitterapi.io"     # twitterapi.io 基础地址
    X_FETCH_COUNT: int = 20                               # 每个博主每次拉取的最新推文条数
    X_SCAN_INTERVAL_MIN: int = 30                         # 自动扫描间隔(分钟)，仅作说明，实际由 beat 调度
    X_ENABLE_ANALYSIS: bool = True                        # 是否对每条推文做AI分析

    # 驾驶舱外部数据代理（cockpit_feeds）
    IWENCAI_API_KEY: str = ""                              # 同花顺问财 API Key（https://www.iwencai.com/skillhub）
    IWENCAI_BASE_URL: str = "https://openapi.iwencai.com"  # 问财 OpenAPI 网关
    OPENROUTER_API_KEY: str = ""                           # OpenRouter 用量榜（/openrouter-usage）
    ARTIFICIAL_ANALYSIS_API_KEY: str = ""                  # Artificial Analysis 模型定价（/aa-models，无 key 走本地快照）

    # JWT & 安全
    JWT_SECRET_KEY: str = "taianquant-change-this-secret-key-in-production"
    JWT_ACCESS_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_EXPIRE_DAYS: int = 7
    FIELD_ENCRYPTION_KEY: str = ""  # 独立字段加密密钥；留空时兼容降级到 JWT_SECRET_KEY
    INIT_ADMIN_USERNAME: str = "admin"  # 首次初始化超级管理员用户名
    INIT_ADMIN_PASSWORD: str = ""   # 首次初始化管理员密码；留空时随机生成并打印日志
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3006,http://127.0.0.1:3006"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # Storage backend: local | aliyun_oss | qiniu
    STORAGE_BACKEND: str = "local"

    # 阿里云 OSS
    ALIYUN_OSS_ACCESS_KEY_ID: str = ""
    ALIYUN_OSS_ACCESS_KEY_SECRET: str = ""
    ALIYUN_OSS_BUCKET_NAME: str = ""
    ALIYUN_OSS_ENDPOINT: str = "oss-cn-hangzhou.aliyuncs.com"
    ALIYUN_OSS_CDN_URL: str = ""       # 可选绑定 CDN 域名
    ALIYUN_OSS_PREFIX: str = "uploads"  # 对象 key 前缀

    # 七牛云
    QINIU_ACCESS_KEY: str = ""
    QINIU_SECRET_KEY: str = ""
    QINIU_BUCKET_NAME: str = ""
    QINIU_DOMAIN: str = ""              # 绑定访问域名，含 scheme
    QINIU_PREFIX: str = "uploads"       # 对象 key 前缀


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
