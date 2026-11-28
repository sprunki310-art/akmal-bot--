"""Фоновые задачи бота."""
import asyncio
import time

from app.config import logger


def ton_background_loop():
    """Каждые 30 секунд обновляет курс TON и проверяет новые поступления на кошелёк."""
    from app.config import TON_DEPOSIT_ADDRESS
    if not TON_DEPOSIT_ADDRESS:
        logger.info("ℹ️ TON_DEPOSIT_ADDRESS не задан — мониторинг TON отключён.")
        return

    from app.integrations.ton import get_ton_rate_from_api, monitor_deposits

    while True:
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(get_ton_rate_from_api())
                loop.run_until_complete(monitor_deposits())
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Сбой в фоновом мониторинге TON: {e}")
        time.sleep(30)
