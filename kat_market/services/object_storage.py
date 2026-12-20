
import asyncio
import logging
import os
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env.neon", override=False)

BUCKET_NAME = "kat-market-media"


def get_bucket_name() -> str:
    return BUCKET_NAME

_s3_client = None


def get_s3_client():
    """Create and reuse the Neon S3 client."""

    global _s3_client

    if _s3_client is not None:
        return _s3_client

    required = [
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_ENDPOINT_URL_S3",
        "AWS_REGION",
    ]

    missing = [
        name for name in required
        if not os.getenv(name)
    ]

    if missing:
        raise RuntimeError(
            "Missing Neon storage configuration: "
            + ", ".join(missing)
        )

    _s3_client = boto3.client(
        "s3",
        region_name=os.environ["AWS_REGION"],
        endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"}
        )
    )

    return _s3_client


async def upload_object(
    object_key: str,
    data: bytes,
    content_type: str
):
    """Upload bytes to the private Neon bucket."""

    if not object_key or object_key.startswith("/"):
        raise ValueError("Invalid object key.")

    if not isinstance(data, bytes) or not data:
        raise ValueError("Object data must be non-empty bytes.")

    client = get_s3_client()

    await asyncio.to_thread(
        client.put_object,
        Bucket=BUCKET_NAME,
        Key=object_key,
        Body=data,
        ContentType=content_type
    )

    logger.info(
        "[KAT] Storage upload successful: %s",
        object_key
    )


async def download_object(object_key: str) -> bytes:
    """Download an object from the private Neon bucket.

    Staff evidence is retrieved this way and sent ephemerally in
    Discord. No public or presigned licence URL is created.
    """

    if not object_key or object_key.startswith("/"):
        raise ValueError("Invalid object key.")

    client = get_s3_client()

    response = await asyncio.to_thread(
        client.get_object,
        Bucket=BUCKET_NAME,
        Key=object_key
    )

    body = response["Body"]

    try:
        return await asyncio.to_thread(body.read)
    finally:
        await asyncio.to_thread(body.close)


async def delete_object(object_key: str):
    """Delete an object from the private Neon bucket."""

    if not object_key or object_key.startswith("/"):
        raise ValueError("Invalid object key.")

    client = get_s3_client()

    await asyncio.to_thread(
        client.delete_object,
        Bucket=BUCKET_NAME,
        Key=object_key
    )

    logger.info(
        "[KAT] Storage object deleted: %s",
        object_key
    )


async def test_storage_connection():
    """Upload, read and delete a temporary test object."""

    key = f"_healthchecks/{uuid4().hex}.txt"
    payload = b"KAT Market Neon storage connection test"

    uploaded = False

    try:
        await upload_object(
            key,
            payload,
            "text/plain"
        )

        uploaded = True

        downloaded = await download_object(key)

        if downloaded != payload:
            raise RuntimeError(
                "Storage verification returned different data."
            )

        print("[TEST] Neon Object Storage connection successful.")
        print("[TEST] Upload verified.")
        print("[TEST] Download verified.")

    finally:
        if uploaded:
            await delete_object(key)

    print("[TEST] Temporary test object cleaned up.")


if __name__ == "__main__":
    asyncio.run(test_storage_connection())
