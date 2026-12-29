"""S3-compatible object storage (Garage default; Cloudflare R2 and
AWS S3 work via the same env config).

Env: S3_ENDPOINT_URL (omit for AWS), S3_REGION, S3_BUCKET,
S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY, S3_PATH_STYLE=true|false
(Garage: true).
"""
import os


class ObjectStorage:
    def __init__(self, bucket=None, client=None):
        self.bucket = bucket or os.environ.get("S3_BUCKET", "retainiq")
        if client is not None:
            self.client = client
            return
        import boto3
        from botocore.config import Config
        path_style = os.environ.get("S3_PATH_STYLE", "true") == "true"
        self.client = boto3.client(
            "s3",
            endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
            region_name=os.environ.get("S3_REGION", "garage"),
            aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY"),
            config=Config(s3={"addressing_style":
                              "path" if path_style else "virtual"}))

    def put(self, key, blob: bytes):
        # Immutability: model artifacts are write-once. Refuse to
        # overwrite an existing key; new versions get new keys.
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            raise FileExistsError(
                f"immutable artifact already exists: {key}")
        except FileExistsError:
            raise
        except Exception:
            pass
        self.client.put_object(Bucket=self.bucket, Key=key, Body=blob)
        return f"s3://{self.bucket}/{key}"

    def enable_versioning(self):
        """Bucket versioning where the S3 backend supports it
        (AWS S3/R2; Garage support varies by version)."""
        try:
            self.client.put_bucket_versioning(
                Bucket=self.bucket,
                VersioningConfiguration={"Status": "Enabled"})
            return True
        except Exception:
            return False

    def get(self, key) -> bytes:
        resp = self.client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def model_key(self, org_id, version, filename):
        return f"{org_id}/models/model-v{version}/{filename}"
