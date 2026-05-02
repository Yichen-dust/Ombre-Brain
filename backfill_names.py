#!/usr/bin/env python3
"""
One-time script: backfill names for buckets that have no meaningful name.
一次性脚本：给 name 等于 bucket_id 或 "未分类" 的老桶批量补名。
Uses dehydrator.analyze() to generate suggested_name from content.

Usage: python backfill_names.py
"""
import asyncio
import os
import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

from utils import load_config
config = load_config()

from dehydrator import Dehydrator
from bucket_manager import BucketManager


async def main():
    dehy = Dehydrator(config)
    bucket_mgr = BucketManager(config)

    all_buckets = await bucket_mgr.list_all(include_archive=False)
    logger.info(f"Total buckets: {len(all_buckets)}")

    # Find buckets with no meaningful name (name == id or name is empty)
    needs_name = []
    for b in all_buckets:
        meta = b["metadata"]
        name = meta.get("name", "")
        bucket_id = b["id"]
        # Name is just the ID, or empty, or "未分类"
        if not name or name == bucket_id or name == "未分类":
            needs_name.append(b)

    logger.info(f"Buckets needing names: {len(needs_name)}")

    if not needs_name:
        print("All buckets already have names. Nothing to do.")
        return

    updated = 0
    failed = 0

    for b in needs_name:
        bucket_id = b["id"]
        content = b.get("content", "")
        if not content or not content.strip():
            logger.warning(f"Skipping empty bucket: {bucket_id}")
            continue

        try:
            analysis = await dehy.analyze(content)
            suggested_name = analysis.get("suggested_name", "")
            if not suggested_name or not suggested_name.strip():
                # Fallback: first 10 chars
                suggested_name = content.strip()[:10].replace("\n", " ")

            success = await bucket_mgr.update(bucket_id, name=suggested_name)
            if success:
                logger.info(f"Named: {bucket_id} -> {suggested_name}")
                updated += 1
            else:
                logger.warning(f"Update failed: {bucket_id}")
                failed += 1
        except Exception as e:
            logger.error(f"Error processing {bucket_id}: {e}")
            failed += 1

        # Rate limit: avoid hammering the API
        await asyncio.sleep(0.5)

    print(f"\nDone. Updated: {updated}, Failed: {failed}, Total: {len(needs_name)}")


if __name__ == "__main__":
    asyncio.run(main())
