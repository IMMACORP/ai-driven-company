"""Bedrock connectivity helper (M0: chỉ kiểm tra reachability cho /ready).

Model routing thật (Haiku/Sonnet/Opus) + prompt caching làm ở Milestone 3.1.
"""

from __future__ import annotations

from app.core.config import settings


async def ping_bedrock() -> bool:
    """Kiểm tra có thể khởi tạo Bedrock client (creds/region hợp lệ).

    Không gọi InvokeModel để tránh tốn token; chỉ xác nhận client dựng được.
    Trả False (không raise) khi thiếu creds — local dev có thể chưa cấu hình.
    """
    try:
        import boto3  # import lười: tránh cost khi không cần

        client = boto3.client("bedrock", region_name=settings.aws_region)
        # gọi nhẹ — list_foundation_models; bắt mọi lỗi để /ready không sập
        client.list_foundation_models()
        return True
    except Exception:
        return False
