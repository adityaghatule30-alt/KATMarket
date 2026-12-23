"""V56 Backblaze B2 storage — mocked S3, no real credentials."""
import asyncio
import io
import os

import pytest
from botocore.exceptions import ClientError

os.environ.update({
    "B2_KEY_ID": "test-key-id",
    "B2_APPLICATION_KEY": "test-secret",
    "B2_BUCKET_NAME": "kat-market-files",
    "B2_ENDPOINT_URL":
        "https://s3.us-west-004.backblazeb2.com",
})

from kat_market.services import object_storage as st


class FakeS3:
    def __init__(self):
        self.objects = {}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError(
                {"Error": {"Code": "404"}}, "HeadObject")
        return {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body
        return {}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)
        return {}

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://signed.example/{Params['Key']}?e={ExpiresIn}"


@pytest.fixture()
def fake(monkeypatch):
    client = FakeS3()
    monkeypatch.setattr(st, "_s3_client", client)
    monkeypatch.setattr(st, "_client_provider",
                        "backblaze-b2")
    return client


def test_provider_and_status_no_secrets():
    status = st.storage_status()
    assert status["provider"] == "backblaze-b2"
    assert "test-secret" not in str(status)
    assert st.get_bucket_name() == "kat-market-files"
    assert st._b2_region(
        "https://s3.us-west-004.backblazeb2.com") == \
        "us-west-004"


def test_upload_download_exists_delete(fake):
    async def run():
        key = st.generate_object_key("cars", "photo.PNG")
        assert key.startswith("cars/") and key.endswith(".png")
        assert not await st.object_exists(key)
        await st.upload_object(key, b"img", "image/png")
        assert await st.object_exists(key)
        assert await st.download_object(key) == b"img"
        with pytest.raises(st.StorageError):
            await st.upload_object(key, b"x", "image/png")
        await st.delete_object(key)
        assert not await st.object_exists(key)
    asyncio.run(run())


def test_validation_and_signed_url_rules(fake):
    with pytest.raises(ValueError):
        st.validate_upload(b"", "image/png")
    with pytest.raises(ValueError):
        st.validate_upload(b"x", "application/x-msdownload")
    url = st.signed_download_url("cars/a.png", 99999)
    assert "e=3600" in url
    with pytest.raises(st.StorageError):
        st.signed_download_url("licence/a.png")
