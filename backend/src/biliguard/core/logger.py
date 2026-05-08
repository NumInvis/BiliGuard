"""
日志配置
"""
import logging
import sys
from pathlib import Path

# 创建日志目录
log_dir = Path(__file__).parent.parent.parent.parent / "logs"
log_dir.mkdir(exist_ok=True)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_dir / "biliguard.log", encoding="utf-8"),
    ],
)

# 获取logger
logger = logging.getLogger("biliguard")
