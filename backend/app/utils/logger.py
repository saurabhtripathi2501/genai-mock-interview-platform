import sys

try:
    from loguru import logger
    logger.remove()
    logger.add(sys.stderr, format="{time} {level} {message}", level="INFO")
    try:
        logger.add("logs/app.log", rotation="1 MB", retention="10 days", level="DEBUG")
    except Exception:
        pass
except ImportError:
    import logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)],
    )
    logger = logging.getLogger("app")