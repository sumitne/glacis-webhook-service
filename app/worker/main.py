import asyncio
import logging

from app.config import settings
from app.normalization.client import NormalizationError, WebhookNormalizer, get_normalizer
from app.persistence.database import async_session_factory
from app.persistence.repository import WebhookRepository

logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger(__name__)


async def process_webhook(repo: WebhookRepository, normalizer: WebhookNormalizer, webhook) -> None:
    try:
        result = await normalizer.normalize(webhook.payload)
        is_dup, reason = await repo.apply_normalization(webhook, result)
        if is_dup:
            await repo.mark_webhook(webhook, "duplicate")
            logger.info("Webhook %s duplicate: %s", webhook.id, reason)
        else:
            await repo.mark_webhook(webhook, "processed")
            logger.info("Webhook %s processed: %s", webhook.id, reason)
    except NormalizationError as exc:
        await repo.mark_webhook(webhook, "failed", str(exc))
        logger.error("Webhook %s failed: %s", webhook.id, exc)
    except Exception as exc:
        if webhook.retry_count < settings.worker_max_retries:
            await repo.increment_retry(webhook)
            logger.warning("Webhook %s retry %s: %s", webhook.id, webhook.retry_count, exc)
        else:
            await repo.mark_webhook(webhook, "failed", str(exc))
            logger.error("Webhook %s exhausted retries: %s", webhook.id, exc)


async def run_cycle(normalizer: WebhookNormalizer) -> int:
    processed = 0
    async with async_session_factory() as session:
        repo = WebhookRepository(session)
        webhooks = await repo.claim_pending_webhooks(limit=1)
        if not webhooks:
            return 0
        webhook = webhooks[0]
        await process_webhook(repo, normalizer, webhook)
        await session.commit()
        processed = 1
    return processed


async def main() -> None:
    logger.info(
        "Worker starting (llm_provider=%s), poll interval %sms",
        settings.llm_provider,
        settings.worker_poll_interval_ms,
    )
    normalizer: WebhookNormalizer | None = None
    interval = settings.worker_poll_interval_ms / 1000.0

    while True:
        try:
            if normalizer is None:
                try:
                    normalizer = get_normalizer()
                except NormalizationError as exc:
                    logger.error("Worker not ready: %s", exc)
                    await asyncio.sleep(5)
                    continue
            processed = await run_cycle(normalizer)
            if processed == 0:
                await asyncio.sleep(interval)
        except Exception:
            logger.exception("Worker cycle error")
            await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
