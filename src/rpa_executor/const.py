"""全局常量：应用信息、状态枚举、默认设置。"""

APP_NAME = "RPA执行器"
APP_VERSION = "1.0.0"

# 执行状态
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_TIMEOUT = "timeout"
STATUS_CANCELLED = "cancelled"
STATUS_ERROR = "error"

RUN_STATUSES = [
    STATUS_QUEUED,
    STATUS_RUNNING,
    STATUS_SUCCESS,
    STATUS_FAILED,
    STATUS_TIMEOUT,
    STATUS_CANCELLED,
    STATUS_ERROR,
]

# 触发方式
TRIGGER_MANUAL = "manual"
TRIGGER_SCHEDULE = "schedule"
TRIGGER_RERUN = "rerun"
TRIGGER_TYPES = [TRIGGER_MANUAL, TRIGGER_SCHEDULE, TRIGGER_RERUN]

# 定时规则类型
RULE_DAILY = "daily"
RULE_WEEKLY = "weekly"
RULE_MONTHLY = "monthly"
RULE_INTERVAL = "interval"
RULE_CRON = "cron"
RULE_TYPES = [RULE_DAILY, RULE_WEEKLY, RULE_MONTHLY, RULE_INTERVAL, RULE_CRON]

# 默认设置（key -> 默认值）。值以 JSON 形式存于 settings 表。
DEFAULT_SETTINGS = {
    "concurrency": 1,            # 全局同时执行数
    "record_fps": 10,            # 录屏帧率
    "record_screen": "primary",  # 录制屏幕
    "log_retention_days": 30,    # run.log 保留天数
    "video_retention_days": 14,  # 录屏保留天数
    "close_to_tray": True,       # 关闭窗口最小化到托盘
    "auto_start": False,         # 开机自启（HKCU Run）
    # 飞书通知
    "feishu_enabled": False,
    "feishu_mode": "app",        # app=自建应用机器人 / webhook=群机器人
    "feishu_app_id": "",
    "feishu_app_secret": "",
    "feishu_chat_id": "",
    "feishu_chat_name": "",
    "feishu_webhook_url": "",
    "feishu_webhook_secret": "",
}

# 激活码前缀
LICENSE_PREFIX = "RPA2"
INSTALL_CODE_PREFIX = "RPA"