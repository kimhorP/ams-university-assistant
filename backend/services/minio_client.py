from minio import Minio
from minio.error import S3Error
import os
from dotenv import load_dotenv

load_dotenv()

class MinioClient:
    def __init__(self):
        self.client = Minio(
            os.getenv("MINIO_ENDPOINT"),
            access_key=os.getenv("MINIO_ACCESS_KEY"),
            secret_key=os.getenv("MINIO_SECRET_KEY"),
            secure=os.getenv("MINIO_SECURE", "False").lower() == "true"
        )
        self.bucket = os.getenv("MINIO_BUCKET", "documents")

    def get_presigned_url(self, file_path):
        try:
            return self.client.presigned_get_object(self.bucket, file_path)
        except S3Error as e:
            print(f"Error generating presigned URL for {file_path}: {e}")
            return None
