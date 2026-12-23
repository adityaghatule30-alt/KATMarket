"""Private cloud file storage (V56: Backblaze B2 primary).

Same public API as before (upload_object / download_object /
delete_object / get_bucket_name) so existing cogs keep working.
Provider selection:
- Backblaze B2 when B2_KEY_ID, B2_APPLICATION_KEY,
  B2_BUCKET_NAME and B2_ENDPOINT_URL are set.
- Legacy Neon Object Storage (AWS_* env) as fallback so old
  objects stay reachable until migrated.
Bucket stays private; signed URLs are short-lived and must
never be created for licence/evidence screenshots.
Credentials come from env only and are never logged.
"""

import asyncio
import logging
import os
import re
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env.neon", override=False)

LEGACY_BUCKET = "kat-market-media"
BUCKET_NAME = LEGACY_BUCKET  # legacy import compat
ALLOWED_CONTENT_TYPES = {
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "application/pdf", "text/plain",
    "application/octet-stream",
}
B2_ENV = ("B2_KEY_ID", "B2_APPLICATION_KEY", "B2_BUCKET_NAME",
          "B2_ENDPOINT_URL")
LEGACY_ENV = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
              "AWS_ENDPOINT_URL_S3", "AWS_REGION")


class StorageError(RuntimeError):
    pass


def max_upload_bytes() -> int:
    try:
        mb = float(os.getenv("KAT_MAX_UPLOAD_MB", "25"))
    except ValueError:
        mb = 25
    return int(max(1, min(mb, 100)) * 1024 * 1024)


def storage_status() -> dict:
    """Env presence only — never values."""
    return {
        "b2_configured": all(os.getenv(k) for k in B2_ENV),
        "b2_missing": [k for k in B2_ENV if not os.getenv(k)],
        "legacy_configured": all(
            os.getenv(k) for k in LEGACY_ENV),
        "provider": provider_name(),
    }


def provider_name() -> str:
    if all(os.getenv(k) for k in B2_ENV):
        return "backblaze-b2"
    if all(os.getenv(k) for k in LEGACY_ENV):
        return "neon-legacy"
    return "unconfigured"


def get_bucket_name() -> str:
    if provider_name() == "backblaze-b2":
        return os.environ["B2_BUCKET_NAME"]
    return os.getenv("B2_BUCKET_NAME") or LEGACY_BUCKET


def _b2_region(endpoint: str) -> str:
    match = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com",
                      endpoint)
    if match:
        return match.group(1)
    return os.getenv("B2_REGION", "us-east-005")


_s3_client = None
_client_provider = None


def get_s3_client():
    global _s3_client, _client_provider
    provider = provider_name()
    if _s3_client is not None and _client_provider == provider:
        return _s3_client
    if provider == "backblaze-b2":
        endpoint = os.environ["B2_ENDPOINT_URL"].strip()
        if not endpoint.startswith("https://") or \
                "<" in endpoint:
            raise StorageError(
                "B2_ENDPOINT_URL must be the real https "
                "endpoint from the Backblaze Buckets page.")
        _s3_client = boto3.client(
            "s3",
            region_name=_b2_region(endpoint),
            endpoint_url=endpoint,
            aws_access_key_id=os.environ["B2_KEY_ID"],
            aws_secret_access_key=os.environ[
                "B2_APPLICATION_KEY"],
            config=Config(signature_version="s3v4"))
    elif provider == "neon-legacy":
        _s3_client = boto3.client(
            "s3",
            region_name=os.environ["AWS_REGION"],
            endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
            aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ[
                "AWS_SECRET_ACCESS_KEY"],
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"}))
    else:
        missing = [k for k in B2_ENV if not os.getenv(k)]
        raise StorageError(
            "Storage not configured. Missing: "
            + ", ".join(missing))
    _client_provider = provider
    return _s3_client


def reset_client_for_tests():
    global _s3_client, _client_provider
    _s3_client = None
    _client_provider = None


def validate_upload(data: bytes, content_type: str) -> None:
    if not isinstance(data, bytes) or not data:
        raise ValueError("Object data must be non-empty bytes.")
    if len(data) > max_upload_bytes():
        raise ValueError(
            f"File too large (max "
            f"{max_upload_bytes() // (1024 * 1024)} MB).")
    if (content_type or "").lower() not in \
            ALLOWED_CONTENT_TYPES:
        raise ValueError(
            f"Unsupported file type: {content_type}")


def generate_object_key(prefix: str, filename: str = "") -> str:
    ext = ""
    if "." in (filename or ""):
        ext = "." + re.sub(
            r"[^a-z0-9]", "",
            filename.rsplit(".", 1)[-1].lower())[:8]
    clean_prefix = re.sub(
        r"[^a-zA-Z0-9/_-]", "", prefix or "files").strip("/")
    return f"{clean_prefix}/{uuid4().hex}{ext}"


def _check_key(object_key: str) -> None:
    if not object_key or object_key.startswith("/") or \
            ".." in object_key:
        raise ValueError("Invalid object key.")


async def object_exists(object_key: str) -> bool:
    _check_key(object_key)
    client = get_s3_client()
    try:
        await asyncio.to_thread(
            client.head_object, Bucket=get_bucket_name(),
            Key=object_key)
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code"))
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise StorageError(
            f"Storage check failed ({code}).") from None
    except BotoCoreError:
        raise StorageError(
            "Storage network/auth error.") from None


async def upload_object(object_key: str, data: bytes,
                        content_type: str,
                        overwrite: bool = False):
    _check_key(object_key)
    validate_upload(data, content_type)
    if not overwrite and await object_exists(object_key):
        raise StorageError(
            "Object already exists; refusing to overwrite.")
    client = get_s3_client()
    try:
        await asyncio.to_thread(
            client.put_object, Bucket=get_bucket_name(),
            Key=object_key, Body=data,
            ContentType=content_type)
    except (ClientError, BotoCoreError) as exc:
        code = getattr(exc, "response", {}).get(
            "Error", {}).get("Code", type(exc).__name__)
        raise StorageError(
            f"Storage upload failed ({code}).") from None
    logger.info("[KAT] Storage upload successful: %s",
                object_key)


async def download_object(object_key: str) -> bytes:
    """Private download. No public/presigned licence URL."""
    _check_key(object_key)
    client = get_s3_client()
    try:
        response = await asyncio.to_thread(
            client.get_object, Bucket=get_bucket_name(),
            Key=object_key)
    except (ClientError, BotoCoreError) as exc:
        code = getattr(exc, "response", {}).get(
            "Error", {}).get("Code", type(exc).__name__)
        raise StorageError(
            f"Storage download failed ({code}).") from None
    body = response["Body"]
    try:
        return await asyncio.to_thread(body.read)
    finally:
        await asyncio.to_thread(body.close)


async def delete_object(object_key: str):
    _check_key(object_key)
    client = get_s3_client()
    try:
        await asyncio.to_thread(
            client.delete_object, Bucket=get_bucket_name(),
            Key=object_key)
    except (ClientError, BotoCoreError) as exc:
        code = getattr(exc, "response", {}).get(
            "Error", {}).get("Code", type(exc).__name__)
        raise StorageError(
            f"Storage delete failed ({code}).") from None
    logger.info("[KAT] Storage object deleted: %s", object_key)


def signed_download_url(object_key: str,
                        expires_seconds: int = 900) -> str:
    """Short-lived private URL. NEVER for licence/evidence."""
    _check_key(object_key)
    if "licence" in object_key.lower() or \
            "license" in object_key.lower() or \
            "evidence" in object_key.lower():
        raise StorageError(
            "Signed URLs are not allowed for evidence files.")
    expires = max(60, min(int(expires_seconds), 3600))
    client = get_s3_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": get_bucket_name(),
                "Key": object_key},
        ExpiresIn=expires)


async def record_file_metadata(pool, *, object_key,
                               original_filename, mime_type,
                               file_size, uploader_discord_id,
                               related_record_id=None,
                               provider=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO stored_files (object_key, "
            "original_filename, mime_type, file_size, "
            "uploader_discord_id, related_record_id, "
            "provider, bucket_name) VALUES "
            "($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *",
            object_key, original_filename, mime_type,
            int(file_size),
            str(uploader_discord_id)
            if uploader_discord_id is not None else None,
            str(related_record_id)
            if related_record_id is not None else None,
            provider or provider_name(), get_bucket_name())
    return dict(row)


async def upload_file(pool, *, data, content_type, filename,
                      uploader_discord_id, prefix="files",
                      related_record_id=None):
    """Upload + Neon metadata; rolls back object on DB error."""
    validate_upload(data, content_type)
    key = generate_object_key(prefix, filename)
    await upload_object(key, data, content_type)
    try:
        meta = await record_file_metadata(
            pool, object_key=key, original_filename=filename,
            mime_type=content_type, file_size=len(data),
            uploader_discord_id=uploader_discord_id,
            related_record_id=related_record_id)
    except Exception:
        await delete_object(key)
        raise
    return key, meta


async def test_storage_connection():
    key = generate_object_key("_healthchecks", "test.txt")
    payload = b"KAT Market storage connection test"
    uploaded = False
    try:
        await upload_object(key, payload, "text/plain")
        uploaded = True
        if not await object_exists(key):
            raise StorageError("Exists check failed.")
        if await download_object(key) != payload:
            raise StorageError("Download mismatch.")
        print(f"[TEST] {provider_name()} connection OK.")
        print("[TEST] Upload/download/exists verified.")
    finally:
        if uploaded:
            await delete_object(key)
    print("[TEST] Temporary test object deleted.")


if __name__ == "__main__":
    asyncio.run(test_storage_connection())
