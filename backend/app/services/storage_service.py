from __future__ import annotations

import logging
from urllib.parse import quote

import httpx
from fastapi import status

from app.config.settings import Settings
from app.core.exceptions import AppException

logger = logging.getLogger("casediary.storage")

CASE_DOCUMENTS_BUCKET = "case-documents"
GENERATED_REPORTS_BUCKET = "generated-reports"


class SupabaseStorageClient:
    """Minimal backend client for Supabase private Storage buckets.

    Uses the backend-only `sb_secret_` / service-role key via the `apikey` header
    (never exposed to Flutter) and issues short-lived signed URLs only after
    FastAPI authorizes access against PostgreSQL RLS.
    """

    def __init__(self, settings: Settings) -> None:
        self._base_url = (settings.supabase_url or "").rstrip("/")
        self._secret_key = (
            settings.supabase_service_role_key.get_secret_value()
            if settings.supabase_service_role_key is not None
            else None
        )

    def _ensure_configured(self) -> tuple[str, str]:
        if not self._base_url or not self._secret_key:
            raise AppException(
                "Supabase Storage is not configured on the backend.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="storage_not_configured",
            )
        return self._base_url, self._secret_key

    @staticmethod
    def _encode_path(path: str) -> str:
        return quote(path, safe="/")

    async def upload_bytes(
        self,
        *,
        bucket: str,
        path: str,
        content: bytes,
        content_type: str,
    ) -> None:
        base_url, secret_key = self._ensure_configured()
        url = f"{base_url}/storage/v1/object/{bucket}/{self._encode_path(path)}"
        headers = {
            "apikey": secret_key,
            "Content-Type": content_type,
            "x-upsert": "false",
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, headers=headers, content=content)
        except httpx.HTTPError as exc:
            logger.warning("storage_upload_failed", extra={"error_type": type(exc).__name__})
            raise AppException(
                "Failed to upload file to secure storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_upload_failed",
            ) from exc

        if resp.status_code not in (200, 201):
            logger.warning("storage_upload_rejected", extra={"status_code": resp.status_code})
            raise AppException(
                "Secure storage rejected the uploaded file.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_upload_failed",
            )

    async def create_signed_download_url(
        self,
        *,
        bucket: str,
        path: str,
        expires_in_seconds: int = 120,
        download_filename: str | None = None,
    ) -> str:
        base_url, secret_key = self._ensure_configured()
        url = f"{base_url}/storage/v1/object/sign/{bucket}/{self._encode_path(path)}"
        headers = {"apikey": secret_key, "Content-Type": "application/json"}
        body: dict[str, object] = {"expiresIn": expires_in_seconds}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            logger.warning("storage_sign_failed", extra={"error_type": type(exc).__name__})
            raise AppException(
                "Unable to generate a secure download link.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_sign_failed",
            ) from exc

        if resp.status_code != 200:
            raise AppException(
                "Unable to generate a secure download link.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_sign_failed",
            )

        signed_path = resp.json().get("signedURL")
        if not isinstance(signed_path, str) or not signed_path:
            raise AppException(
                "Storage returned an invalid signed download URL.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_sign_failed",
            )

        if signed_path.startswith("http"):
            full_url = signed_path
        else:
            prefix = "/storage/v1" if not signed_path.startswith("/storage/v1") else ""
            full_url = f"{base_url}{prefix}{signed_path}"

        if download_filename:
            sep = "&" if "?" in full_url else "?"
            full_url = f"{full_url}{sep}download={quote(download_filename)}"
        return full_url

    async def delete_object(self, *, bucket: str, path: str) -> None:
        base_url, secret_key = self._ensure_configured()
        url = f"{base_url}/storage/v1/object/{bucket}"
        headers = {"apikey": secret_key, "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.request(
                    "DELETE", url, headers=headers, json={"prefixes": [path]}
                )
        except httpx.HTTPError as exc:
            logger.warning("storage_delete_failed", extra={"error_type": type(exc).__name__})
            raise AppException(
                "Failed to remove file from secure storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_delete_failed",
            ) from exc

        # Treat 404 as idempotent cleanup success.
        if resp.status_code not in (200, 204, 404):
            logger.warning("storage_delete_rejected", extra={"status_code": resp.status_code})
            raise AppException(
                "Secure storage could not delete the requested file.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_delete_failed",
            )

    async def download_bytes(self, *, bucket: str, path: str) -> bytes:
        """Download private object bytes from Supabase Storage (backend-only)."""
        base_url, secret_key = self._ensure_configured()
        url = f"{base_url}/storage/v1/object/{bucket}/{self._encode_path(path)}"
        headers = {"apikey": secret_key}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("storage_download_failed", extra={"error_type": type(exc).__name__})
            raise AppException(
                "Failed to retrieve file from secure storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_download_failed",
            ) from exc

        if resp.status_code == 404:
            raise AppException(
                "Stored report PDF file was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="report_file_not_found",
            )
        if resp.status_code != 200:
            raise AppException(
                "Unable to retrieve stored PDF file.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="storage_download_failed",
            )
        return resp.content
