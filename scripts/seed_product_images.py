"""Verify, sync to storage, and optionally seed product images into PostgreSQL."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Optional

from app.core.config import get_settings
from app.database.session import close_db, get_db_context
from app.services.product_image_service import (
    DEFAULT_MANIFEST_PATH,
    DEFAULT_SEED_IMAGES_DIR,
    ProductImageService,
)


def verify_seed_assets(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    seed_images_dir: Path = DEFAULT_SEED_IMAGES_DIR,
) -> tuple[int, int]:
    """Verify every manifest product image exists and is a valid WebP file."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    products = manifest.get("products", [])
    verified_images = 0

    for entry in products:
        sku = entry["sku"]
        for img in entry["images"]:
            rel = img["storage_path"].removeprefix("products/")
            img_path = seed_images_dir / rel
            if not img_path.is_file():
                raise FileNotFoundError(f"Missing seed image for {sku}: {img_path}")
            data = img_path.read_bytes()
            if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
                raise ValueError(f"Invalid WebP header in {img_path}")
            verified_images += 1

    return len(products), verified_images


async def _seed_db(image_service: ProductImageService, replace_existing: bool) -> dict[str, int]:
    async with get_db_context() as session:
        return await image_service.seed_database(session, replace_existing=replace_existing)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify, sync, and seed MotoParts product images.")
    parser.add_argument("--backend", choices=["local", "s3"], default=None)
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing files in storage")
    parser.add_argument("--verify-only", action="store_true", help="Only verify seed_data assets")
    parser.add_argument("--db", action="store_true", help="Also insert rows into product_images table")
    parser.add_argument(
        "--replace-db",
        action="store_true",
        help="Replace existing product_images rows for matched SKUs",
    )
    args = parser.parse_args(argv)

    product_count, image_count = verify_seed_assets()
    print(f"Verified {image_count} WebP images across {product_count} SKUs.")
    if args.verify_only:
        return 0

    settings = get_settings()
    image_service = ProductImageService(
        backend=args.backend or settings.STORAGE_BACKEND,
        settings=settings,
    )
    sync_stats = image_service.sync_seed_product_images(
        DEFAULT_SEED_IMAGES_DIR,
        overwrite=args.overwrite,
    )
    print(f"Storage sync ({image_service.backend}): {sync_stats}")

    if args.db or args.replace_db:
        async def _run() -> dict[str, int]:
            try:
                return await _seed_db(image_service, replace_existing=args.replace_db)
            finally:
                await close_db()

        db_stats = asyncio.run(_run())
        print(f"Database seed: {db_stats}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
