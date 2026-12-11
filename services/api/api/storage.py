"""S3-compatible object storage (SeaweedFS in dev; Supabase Storage, Backblaze B2 or any S3 API in production).

boto3 is synchronous; calls run in a thread so they never block the event loop. Signing URLs is local and instant.
"""

import asyncio
import os
import time
from functools import cached_property
from typing import Any


class Storage:
    def __init__(self) -> None:
        self.endpoint = os.environ.get("S3_ENDPOINT", "http://localhost:8333")
        self.bucket = os.environ.get("S3_BUCKET", "wayfare")
        self._signed: dict[str, tuple[float, str]] = {}  # key -> (expires at, url)

    @cached_property
    def client(self) -> Any:
        import boto3
        from botocore.config import Config

        return boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            region_name=os.environ.get("S3_REGION", "us-east-1"),
            aws_access_key_id=os.environ.get("S3_ACCESS_KEY", "wayfare"),
            aws_secret_access_key=os.environ.get("S3_SECRET_KEY", "wayfare"),
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    async def ensure_bucket(self) -> None:
        def run() -> None:
            try:
                self.client.head_bucket(Bucket=self.bucket)
            except Exception:
                self.client.create_bucket(Bucket=self.bucket)

        await asyncio.to_thread(run)

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl="private, max-age=604800, immutable",  # a key's bytes never change
        )

    async def get(self, key: str) -> bytes:
        res = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        return await asyncio.to_thread(res["Body"].read)

    async def exists(self, key: str) -> bool:
        try:
            await asyncio.to_thread(self.client.head_object, Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    async def list(self, prefix: str) -> list[str]:
        res = await asyncio.to_thread(self.client.list_objects_v2, Bucket=self.bucket, Prefix=prefix, MaxKeys=100)
        return [o["Key"] for o in res.get("Contents", [])]

    async def delete(self, *keys: str) -> None:
        for key in filter(None, keys):
            await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)
            self._signed.pop(key, None)

    SIGNED_FOR = 2 * 3600
    REUSE_WHILE = 3600  # clients re-fetch links every 50 min, so a reused link always has time left
    MAX_SIGNED = 5000

    def url(self, key: str) -> str:
        """A signed GET link: photos stay private to the trip, <img> tags need no CORS. The same link is handed out
        while it has an hour left, so browsers cache the image instead of re-downloading it on every refresh."""
        hit = self._signed.get(key)
        if hit and hit[0] - time.time() > self.REUSE_WHILE:
            return hit[1]
        if len(self._signed) >= self.MAX_SIGNED:  # bounded: drop the soonest-to-expire half
            for k, _ in sorted(self._signed.items(), key=lambda kv: kv[1][0])[: self.MAX_SIGNED // 2]:
                del self._signed[k]
        link = self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=self.SIGNED_FOR
        )
        self._signed[key] = (time.time() + self.SIGNED_FOR, link)
        return link


class MemoryStorage(Storage):
    """For tests."""

    def __init__(self) -> None:
        super().__init__()
        self.objects: dict[str, bytes] = {}

    async def ensure_bucket(self) -> None:
        return None

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    async def get(self, key: str) -> bytes:
        return self.objects[key]

    async def exists(self, key: str) -> bool:
        return key in self.objects

    async def list(self, prefix: str) -> list[str]:
        return [k for k in self.objects if k.startswith(prefix)]

    async def delete(self, *keys: str) -> None:
        for k in keys:
            self.objects.pop(k, None)

    def url(self, key: str) -> str:
        return f"https://storage.test/{key}"
