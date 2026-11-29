from minio import Minio
from minio.error import S3Error
import os
from dotenv import load_dotenv

load_dotenv()

DEFAULT_REGION = "us-east-1"


class SiloClient:
    def __init__(self):
        self.endpoint = os.getenv("SILO_ENDPOINT")
        self.access_key = os.getenv("SILO_ACCESS_KEY")
        self.secret_key = os.getenv("SILO_SECRET_KEY")
        self.secure = os.getenv("SILO_SECURE", "False").lower() == "true"
        self.bucket = os.getenv("SILO_BUCKET", "documents")

        # Used for server-side calls; resolves the container hostname.
        self.client = self._build(self.endpoint)

        # Presigned URLs are opened by the browser, so they must be signed
        # against an endpoint the host can resolve. Falls back to the internal
        # endpoint when no public one is configured (local development).
        self.public_endpoint = os.getenv("SILO_PUBLIC_ENDPOINT") or self.endpoint
        self.presign_client = (
            self.client if self.public_endpoint == self.endpoint else None
        )

    def _build(self, endpoint: str, region: str | None = None) -> Minio:
        return Minio(
            endpoint,
            access_key=self.access_key,
            secret_key=self.secret_key,
            secure=self.secure,
            region=region,
        )

    def _get_presign_client(self) -> Minio:
        if self.presign_client is None:
            # Resolve the bucket region through the internal endpoint, then pin
            # it on the signing client so signing needs no further network calls.
            try:
                region = self.client._get_region(self.bucket)
            except Exception:
                region = os.getenv("SILO_REGION") or DEFAULT_REGION
            self.presign_client = self._build(self.public_endpoint, region=region)
        return self.presign_client

    def get_presigned_url(self, file_path):
        try:
            return self._get_presign_client().presigned_get_object(
                self.bucket, file_path
            )
        except S3Error as e:
            print(f"Error generating presigned URL for {file_path}: {e}")
            return None
