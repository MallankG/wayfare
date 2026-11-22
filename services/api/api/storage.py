"""S3-compatible object storage (SeaweedFS in dev; Supabase Storage, Backblaze B2 or any S3 API in production).

boto3 is synchronous; calls run in a thread so they never block the event loop. Signing URLs is local and instant.
"""

import asyncio
import os
from functools import cached_property
from typing import Any


class Storage:
    def __init__(self) -> None:
        self.endpoint = os.environ.get("S3_ENDPOINT", "http://localhost:8333")
        self.bucket = os.environ.get("S3_BUCKET", "wayfare")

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
            self.client.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
        )

    async def get(self, key: str) -> bytes:
        res = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        return await asyncio.to_thread(res["Body"].read)

    async def delete(self, *keys: str) -> None:
        for key in filter(None, keys):
            await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    def url(self, key: str, seconds: int = 3600) -> str:
        """A short-lived signed GET link: photos stay private to the trip, <img> tags need no CORS."""
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=seconds
        )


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

    async def delete(self, *keys: str) -> None:
        for k in keys:
            self.objects.pop(k, None)

    def url(self, key: str, seconds: int = 3600) -> str:
        return f"https://storage.test/{key}"
