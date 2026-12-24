import os

MAX_UPLOAD_MB = float(os.getenv("MAX_UPLOAD_MB", "12"))
MAX_UPLOAD_BYTES = int(MAX_UPLOAD_MB * 1024 * 1024)
MAX_PIXELS = int(os.getenv("MAX_PIXELS", str(40_000_000)))  # ~ 8000 x 5000
MAX_SIDE = int(os.getenv("MAX_SIDE", "10000"))
MIN_SIDE = int(os.getenv("MIN_SIDE", "16"))
MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", str(max(1, (os.cpu_count() or 2) // 2))))

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_MIME = {"image/jpeg", "image/jpg", "image/pjpeg", "image/png", "image/webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}  # verified from file content, not from the name
