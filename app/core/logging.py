"""日志初始化：统一输出格式到标准输出。"""

import logging
import sys


def setup_logging() -> None:
    """配置根日志器；重复调用不会叠加 handler。"""
    root = logging.getLogger()
    if root.handlers:
        return
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
