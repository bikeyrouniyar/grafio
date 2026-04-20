import logging
import sys
from typing import Optional


_loggers: dict[str, logging.Logger] = {}


def get_logger(name: str, level: Optional[int] = None) -> logging.Logger:
    if name in _loggers:
        return _loggers[name]

    logger = logging.getLogger(f"app.{name}")
    logger.setLevel(level or logging.INFO)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            "%(asctime)s [%(name)s] %(levelname)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    _loggers[name] = logger
    return logger


def log_operation(logger: logging.Logger, operation: str, entity_id: Optional[int] = None) -> None:
    detail = f" (id={entity_id})" if entity_id is not None else ""
    logger.info("Operation: %s%s", operation, detail)
