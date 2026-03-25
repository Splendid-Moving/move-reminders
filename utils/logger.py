"""
Shared logger — writes to console and to automation.log
"""

import logging
import os

LOG_FILE = os.path.join(os.path.dirname(__file__), "..", "automation.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.normpath(LOG_FILE)),
    ],
)

logger = logging.getLogger("move_reminders")


def log_info(msg: str):
    logger.info(msg)


def log_error(msg: str):
    logger.error(msg)
