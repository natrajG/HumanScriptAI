"""Private S3-compatible object storage. Buckets are never public; downloads go through the API."""

from __future__ import annotations

import asyncio
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings


@lru_cache
def _client():
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
    )


def ensure_bucket() -> None:
    c = _client()
    try:
        c.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        c.create_bucket(Bucket=settings.s3_bucket)


def put_bytes_sync(key: str, data: bytes, content_type: str) -> None:
    _client().put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type)


def get_bytes_sync(key: str) -> bytes:
    return _client().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()


def delete_sync(key: str) -> None:
    _client().delete_object(Bucket=settings.s3_bucket, Key=key)


async def put_bytes(key: str, data: bytes, content_type: str) -> None:
    await asyncio.to_thread(put_bytes_sync, key, data, content_type)


async def get_bytes(key: str) -> bytes:
    return await asyncio.to_thread(get_bytes_sync, key)


async def delete(key: str) -> None:
    await asyncio.to_thread(delete_sync, key)
