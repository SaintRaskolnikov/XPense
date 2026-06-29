import mimetypes
import os

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateVercelBlobStorage(Storage):
    """Django storage backend for private Vercel Blob files.

    When no Blob token is configured, it falls back to the local filesystem so
    development and tests keep working without external services.
    """

    def __init__(self, prefix="company_documents"):
        self.prefix = prefix.strip("/")
        self._fallback_storage = None

    @property
    def token(self):
        return (
            os.environ.get("BLOB_READ_WRITE_TOKEN")
            or os.environ.get("VERCEL_BLOB_READ_WRITE_TOKEN")
            or getattr(settings, "BLOB_READ_WRITE_TOKEN", "")
            or getattr(settings, "VERCEL_BLOB_READ_WRITE_TOKEN", "")
        )

    @property
    def uses_blob(self):
        return bool(self.token)

    @property
    def fallback_storage(self):
        if self._fallback_storage is None:
            self._fallback_storage = FileSystemStorage(
                location=settings.MEDIA_ROOT,
                base_url=settings.MEDIA_URL,
            )
        return self._fallback_storage

    def _normalize_name(self, name):
        normalized = str(name).replace("\\", "/").lstrip("/")
        if self.prefix and not normalized.startswith(f"{self.prefix}/"):
            normalized = f"{self.prefix}/{normalized}"
        return normalized

    def _content_bytes(self, content):
        if hasattr(content, "seek"):
            content.seek(0)
        if hasattr(content, "chunks"):
            data = b"".join(content.chunks())
        else:
            data = content.read()
        if isinstance(data, str):
            data = data.encode()
        return data

    def _save(self, name, content):
        if not self.uses_blob:
            return self.fallback_storage.save(name, content)

        from vercel.blob import put

        blob_name = self._normalize_name(name)
        content_type = (
            getattr(content, "content_type", None)
            or mimetypes.guess_type(blob_name)[0]
            or "application/octet-stream"
        )
        result = put(
            blob_name,
            self._content_bytes(content),
            access="private",
            content_type=content_type,
            add_random_suffix=False,
            overwrite=False,
            token=self.token,
        )
        return result.pathname

    def _open(self, name, mode="rb"):
        if not self.uses_blob:
            return self.fallback_storage.open(name, mode)
        if any(flag in mode for flag in ("w", "a", "+")):
            raise ValueError("Private Vercel Blob storage only supports read mode.")

        from vercel.blob import get

        result = get(
            self._normalize_name(name),
            access="private",
            token=self.token,
            use_cache=False,
        )
        return ContentFile(result.content, name=name)

    def delete(self, name):
        if not self.uses_blob:
            return self.fallback_storage.delete(name)

        from vercel.blob import delete
        from vercel.blob.errors import BlobNotFoundError

        try:
            delete(self._normalize_name(name), token=self.token)
        except BlobNotFoundError:
            pass

    def exists(self, name):
        if not self.uses_blob:
            return self.fallback_storage.exists(name)

        from vercel.blob import head
        from vercel.blob.errors import BlobNotFoundError

        try:
            head(self._normalize_name(name), token=self.token)
            return True
        except BlobNotFoundError:
            return False

    def size(self, name):
        if not self.uses_blob:
            return self.fallback_storage.size(name)
        return self._head(name).size

    def url(self, name):
        if not self.uses_blob:
            return self.fallback_storage.url(name)
        return self._head(name).download_url

    def path(self, name):
        if not self.uses_blob:
            return self.fallback_storage.path(name)
        return super().path(name)

    def get_created_time(self, name):
        if not self.uses_blob:
            return self.fallback_storage.get_created_time(name)
        return self._head(name).uploaded_at

    def get_modified_time(self, name):
        if not self.uses_blob:
            return self.fallback_storage.get_modified_time(name)
        return self._head(name).uploaded_at

    def get_accessed_time(self, name):
        if not self.uses_blob:
            return self.fallback_storage.get_accessed_time(name)
        return self._head(name).uploaded_at

    def get_content_type(self, name):
        if not self.uses_blob:
            return mimetypes.guess_type(name)[0] or "application/octet-stream"
        return self._head(name).content_type or "application/octet-stream"

    def _head(self, name):
        from vercel.blob import head

        return head(self._normalize_name(name), token=self.token)
