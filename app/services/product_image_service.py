"""Catalog product image manifest lookup, storage sync, and database seeding service."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import boto3  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError, ServiceUnavailableError, ValidationError

DEFAULT_SEED_DIR = Path(__file__).resolve().parents[2] / "seed_data"
DEFAULT_MANIFEST_PATH = DEFAULT_SEED_DIR / "product_images.json"
DEFAULT_SEED_IMAGES_DIR = DEFAULT_SEED_DIR / "images" / "products"

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class ProductImageService:
    """Manage MotoParts catalog product images, storage sync, URLs, and DB seeding."""

    def __init__(
        self,
        *,
        manifest_path: Optional[Path] = None,
        backend: Optional[str] = None,
        local_root: Optional[Path] = None,
        local_url_prefix: Optional[str] = None,
        s3_bucket_name: Optional[str] = None,
        s3_region: Optional[str] = None,
        s3_access_key: Optional[str] = None,
        s3_secret_key: Optional[str] = None,
        s3_endpoint_url: Optional[str] = None,
        s3_public_url: Optional[str] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        cfg = settings or get_settings()
        self.manifest_path = Path(manifest_path or DEFAULT_MANIFEST_PATH)
        self.backend = (backend or cfg.STORAGE_BACKEND).lower()
        self.local_root = Path(local_root or cfg.LOCAL_STORAGE_PATH)
        self.local_url_prefix = "/" + (local_url_prefix or cfg.LOCAL_STORAGE_URL).strip("/")
        self.s3_bucket_name = s3_bucket_name or cfg.S3_BUCKET_NAME
        self.s3_region = s3_region or cfg.S3_REGION
        self.s3_access_key = s3_access_key if s3_access_key is not None else cfg.S3_ACCESS_KEY
        self.s3_secret_key = s3_secret_key if s3_secret_key is not None else cfg.S3_SECRET_KEY
        self.s3_endpoint_url = (
            s3_endpoint_url if s3_endpoint_url is not None else cfg.S3_ENDPOINT_URL
        )
        self.s3_public_url = s3_public_url if s3_public_url is not None else cfg.S3_PUBLIC_URL
        self._s3_client: Any = None
        self._products: list[dict[str, Any]] = []
        self._by_sku: dict[str, dict[str, Any]] = {}
        self._by_frontend_id: dict[str, dict[str, Any]] = {}
        self._load_manifest()

    @staticmethod
    def _normalize_relative_path(relative_path: str) -> str:
        """Normalize and validate a relative storage key without traversal segments."""
        if not relative_path or "\x00" in relative_path:
            raise ValidationError("Invalid storage path")

        cleaned = relative_path.replace("\\", "/").lstrip("/")
        parts = [part for part in cleaned.split("/") if part]
        if not parts:
            raise ValidationError("Storage path cannot be empty")

        for part in parts:
            if part in {".", ".."} or not _SAFE_SEGMENT_RE.match(part):
                raise ValidationError(f"Unsafe path segment: {part}")

        return "/".join(parts)

    def _resolve_local_path(self, normalized_path: str) -> Path:
        root = self.local_root.resolve()
        target = (root / normalized_path).resolve()
        if not target.is_relative_to(root):
            raise ValidationError("Resolved path escapes storage directory")
        return target

    def _get_s3_client(self) -> Any:
        if self._s3_client is None:
            kwargs: dict[str, Any] = {"region_name": self.s3_region}
            if self.s3_access_key and self.s3_secret_key:
                kwargs["aws_access_key_id"] = self.s3_access_key
                kwargs["aws_secret_access_key"] = self.s3_secret_key
            if self.s3_endpoint_url:
                kwargs["endpoint_url"] = self.s3_endpoint_url
            self._s3_client = boto3.client("s3", **kwargs)
        return self._s3_client

    def get_url(self, relative_path: str) -> str:
        """Return serveable URL for a stored relative path."""
        normalized = self._normalize_relative_path(relative_path)
        if self.backend == "s3":
            if self.s3_public_url:
                return f"{self.s3_public_url.rstrip('/')}/{normalized}"
            if self.s3_endpoint_url:
                return f"{self.s3_endpoint_url.rstrip('/')}/{self.s3_bucket_name}/{normalized}"
            return f"https://{self.s3_bucket_name}.s3.{self.s3_region}.amazonaws.com/{normalized}"
        return f"{self.local_url_prefix}/{normalized}"

    def exists(self, relative_path: str) -> bool:
        """Check whether a product image exists in configured storage."""
        normalized = self._normalize_relative_path(relative_path)
        if self.backend == "s3":
            try:
                self._get_s3_client().head_object(Bucket=self.s3_bucket_name, Key=normalized)
                return True
            except ClientError:
                return False
        return self._resolve_local_path(normalized).is_file()

    def sync_seed_product_images(
        self,
        seed_images_dir: Path = DEFAULT_SEED_IMAGES_DIR,
        *,
        overwrite: bool = False,
    ) -> dict[str, int]:
        """Copy/upload canonical catalog product images from seed_data into active storage."""
        if not seed_images_dir.is_dir():
            raise ValidationError(f"Seed product images directory not found: {seed_images_dir}")

        synced = 0
        skipped = 0
        total = 0

        for file_path in sorted(seed_images_dir.rglob("*.webp")):
            if not file_path.is_file():
                continue
            total += 1
            rel_under_products = file_path.relative_to(seed_images_dir).as_posix()
            storage_key = self._normalize_relative_path(f"products/{rel_under_products}")
            data = file_path.read_bytes()

            if self.backend == "s3":
                if not overwrite and self.exists(storage_key):
                    skipped += 1
                    continue
                try:
                    self._get_s3_client().put_object(
                        Bucket=self.s3_bucket_name,
                        Key=storage_key,
                        Body=data,
                        ContentType="image/webp",
                    )
                except (BotoCoreError, ClientError) as exc:
                    raise ServiceUnavailableError(f"S3 sync failed: {exc}") from exc
                synced += 1
                continue

            target = self._resolve_local_path(storage_key)
            if not overwrite and target.is_file() and target.stat().st_size == len(data):
                skipped += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            synced += 1

        return {"total": total, "synced": synced, "skipped": skipped}

    def _load_manifest(self) -> None:
        """Load and index the canonical product image manifest."""
        if not self.manifest_path.is_file():
            raise ValidationError(f"Product image manifest not found: {self.manifest_path}")

        payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        raw_products = payload.get("products", [])
        self._products = []
        self._by_sku = {}
        self._by_frontend_id = {}

        for item in raw_products:
            sku = str(item["sku"]).strip()
            frontend_id = str(item["frontend_id"]).strip()
            self._products.append(item)
            self._by_sku[sku.upper()] = item
            self._by_frontend_id[frontend_id.lower()] = item

    def _resolve_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Return a copy of a manifest entry with active storage URLs resolved."""
        resolved_images = []
        for img in entry["images"]:
            url = self.get_url(img["storage_path"])
            resolved_images.append({**img, "url": url})

        primary_url = resolved_images[0]["url"] if resolved_images else ""
        return {
            "frontend_id": entry["frontend_id"],
            "sku": entry["sku"],
            "name": entry["name"],
            "primary_image": primary_url,
            "image_count": len(resolved_images),
            "images": resolved_images,
        }

    def list_products(
        self,
        *,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[dict[str, Any]], int, int]:
        """List catalog product image sets with optional search and pagination."""
        items = self._products
        if search:
            needle = search.strip().lower()
            items = [
                entry
                for entry in items
                if needle in entry["sku"].lower()
                or needle in entry["frontend_id"].lower()
                or needle in entry["name"].lower()
            ]

        total = len(items)
        total_pages = math.ceil(total / limit) if total > 0 else 0
        start = (page - 1) * limit
        sliced = [self._resolve_entry(entry) for entry in items[start : start + limit]]
        return sliced, total, total_pages

    def get_product(self, identifier: str) -> dict[str, Any]:
        """Look up product image set by SKU (e.g. MP-BRM-001) or frontend ID (e.g. prod-01)."""
        key = identifier.strip()
        entry = self._by_sku.get(key.upper()) or self._by_frontend_id.get(key.lower())
        if entry is None:
            raise NotFoundError(
                message=f"Product images not found for '{identifier}'",
                resource_type="product_images",
                resource_id=identifier,
            )
        return self._resolve_entry(entry)

    def get_image_urls(self, identifier: str) -> list[str]:
        """Return ordered image URLs for a SKU or frontend product ID."""
        return [img["url"] for img in self.get_product(identifier)["images"]]

    def build_db_rows(self, sku_to_product_id: dict[str, UUID | str]) -> list[dict[str, Any]]:
        """Build `product_images` database records for matched SKU -> product UUID mappings."""
        rows: list[dict[str, Any]] = []
        for sku, product_id in sku_to_product_id.items():
            entry = self._by_sku.get(sku.strip().upper())
            if entry is None:
                continue
            resolved = self._resolve_entry(entry)
            for img in resolved["images"]:
                rows.append(
                    {
                        "product_id": product_id,
                        "url": img["url"],
                        "alt_text": img["alt_text"],
                        "display_order": img["display_order"],
                        "is_primary": img["is_primary"],
                    }
                )
        return rows

    async def seed_database(
        self,
        session: AsyncSession,
        *,
        replace_existing: bool = False,
    ) -> dict[str, int]:
        """Insert catalog images into `product_images` for products matching by SKU."""
        product_rows = (
            await session.execute(
                text("SELECT id, sku FROM products WHERE deleted_at IS NULL")
            )
        ).fetchall()

        matched_skus = {
            row.sku.strip().upper(): row.id
            for row in product_rows
            if row.sku and row.sku.strip().upper() in self._by_sku
        }
        if not matched_skus:
            return {"matched_products": 0, "inserted_images": 0, "skipped_images": 0}

        if replace_existing:
            for product_id in matched_skus.values():
                await session.execute(
                    text("DELETE FROM product_images WHERE product_id = :product_id"),
                    {"product_id": product_id},
                )

        existing_rows = (
            await session.execute(
                text("SELECT product_id, url, is_primary FROM product_images")
            )
        ).fetchall()
        existing_urls_by_product: dict[Any, set[str]] = {}
        products_with_primary: set[Any] = set()
        for row in existing_rows:
            existing_urls_by_product.setdefault(row.product_id, set()).add(row.url)
            if row.is_primary:
                products_with_primary.add(row.product_id)

        inserted = 0
        skipped = 0
        insert_stmt = text(
            """
            INSERT INTO product_images (product_id, url, alt_text, display_order, is_primary)
            VALUES (:product_id, :url, :alt_text, :display_order, :is_primary)
            """
        )

        for row_payload in self.build_db_rows(matched_skus):
            pid = row_payload["product_id"]
            if row_payload["url"] in existing_urls_by_product.get(pid, set()):
                skipped += 1
                continue

            # Respect uq_product_images_primary partial unique index when appending.
            if row_payload["is_primary"] and pid in products_with_primary:
                row_payload = {**row_payload, "is_primary": False}
            elif row_payload["is_primary"]:
                products_with_primary.add(pid)

            await session.execute(insert_stmt, row_payload)
            inserted += 1

        return {
            "matched_products": len(matched_skus),
            "inserted_images": inserted,
            "skipped_images": skipped,
        }
