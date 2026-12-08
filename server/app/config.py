"""集中读取环境变量，避免在业务代码里散落 os.environ。"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 允许从 server/ 目录直接启动时加载到 .env
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _req(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少必需环境变量 {name}，请参考 .env.example 配置")
    return value


def _opt(name: str, default: str) -> str:
    return os.environ.get(name, default).strip() or default


def _flag(name: str, default: str = "1") -> bool:
    return _opt(name, default).strip().lower() not in ("0", "false", "no", "off")


DB_HOST = _opt("DB_HOST", "127.0.0.1")
DB_PORT = int(_opt("DB_PORT", "3306"))
DB_USER = _opt("DB_USER", "root")
DB_PASSWORD = _opt("DB_PASSWORD", "")
DB_NAME = _opt("DB_NAME", "jinribao")

WX_APPID = _opt("WX_APPID", "")
WX_SECRET = _opt("WX_SECRET", "")
WX_HTTP_TIMEOUT = int(_opt("WX_HTTP_TIMEOUT", "5"))

JWT_SECRET = _opt("JWT_SECRET", "")
JWT_TTL_DAYS = int(_opt("JWT_TTL_DAYS", "30"))

# Web 管理后台：与 API 同域 + 独立有效期的 aud=web 令牌
WEB_ORIGIN = _opt("WEB_ORIGIN", "https://api.modouyu.top")
WEB_TOKEN_TTL_HOURS = int(_opt("WEB_TOKEN_TTL_HOURS", "12"))

# ---- 消息通知（P6）----
# 五类微信订阅消息模板 ID：留空时只写通知记录（status=skipped），不调用微信。
# 模板字段约定见 .env.example（thing1 / thing2 / date3 / number4）。
WX_TMPL_DAILY_REMIND = _opt("WX_TMPL_DAILY_REMIND", "")
WX_TMPL_DUE_REMIND = _opt("WX_TMPL_DUE_REMIND", "")
WX_TMPL_MISSING_REMIND = _opt("WX_TMPL_MISSING_REMIND", "")
WX_TMPL_ANOMALY_ALERT = _opt("WX_TMPL_ANOMALY_ALERT", "")
WX_TMPL_SUBSCRIPTION_EXPIRY = _opt("WX_TMPL_SUBSCRIPTION_EXPIRY", "")

# 应用内调度（APScheduler）：多 worker 同时运行时靠通知去重唯一键兜底。
SCHEDULER_ENABLED = _flag("SCHEDULER_ENABLED", "1")
SCHEDULER_TZ = _opt("SCHEDULER_TZ", "Asia/Shanghai")
DAILY_REMIND_TIME = _opt("DAILY_REMIND_TIME", "09:00")
MISSING_REMIND_TIME = _opt("MISSING_REMIND_TIME", "20:00")
SUBSCRIPTION_REMIND_TIME = _opt("SUBSCRIPTION_REMIND_TIME", "10:00")
REMIND_BEFORE_MINUTES = int(_opt("REMIND_BEFORE_MINUTES", "30"))

# ---- 平台管理员（P14）----
# 逗号分隔 openid；仅这些账号可管理全局套餐目录、查看跨空间订阅总览。
# 平台管理员同时需要是某个工作空间的管理者，才能通过 Web 扫码登录。
PLATFORM_ADMIN_UIDS = tuple(
    item.strip() for item in _opt("PLATFORM_ADMIN_UIDS", "").split(",") if item.strip()
)

# ---- 微信支付（P15）----
# 无商户号：展示个人微信收款码，用户转账后提交交易单号，平台管理员人工审核开通。
# 未配置二维码时前端仍可下单，但会提示联系管理员获取收款方式。
PAY_PERSONAL_QR_URL = _opt("PAY_PERSONAL_QR_URL", "")
PAY_PERSONAL_ACCOUNT_NAME = _opt("PAY_PERSONAL_ACCOUNT_NAME", "")
# 待支付订单超时分钟数，超时由调度自动关闭（默认 24 小时）。
PAY_ORDER_TTL_MINUTES = int(_opt("PAY_ORDER_TTL_MINUTES", "1440"))

# ---- 日志保留（归档 + 删除）----
# 超过保留天数的记录先迁入 *_archive，再从主表删除；0 表示关闭该表清理。
AUDIT_LOG_RETENTION_DAYS = int(_opt("AUDIT_LOG_RETENTION_DAYS", "180"))
NOTIFICATION_LOG_RETENTION_DAYS = int(_opt("NOTIFICATION_LOG_RETENTION_DAYS", "180"))
RETENTION_RUN_TIME = _opt("RETENTION_RUN_TIME", "03:30")
RETENTION_BATCH_SIZE = int(_opt("RETENTION_BATCH_SIZE", "1000"))


def require_runtime_secrets() -> None:
    """启动时校验关键密钥，避免带着空 AppSecret / 空签名密钥上线。"""
    _req("WX_APPID")
    _req("WX_SECRET")
    secret = _req("JWT_SECRET")
    if len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET 至少 32 个字符（HS256 建议 256 位随机值）；"
            "生成命令：python3 -c \"import secrets;print(secrets.token_urlsafe(48))\""
        )
