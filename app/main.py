import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import config
from app.image_processor import ProcessingParams, process_bytes
from app.validation import ValidationError, validate_upload

log = logging.getLogger("signature")
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Signature Background Remover", version="1.0.0", docs_url="/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

# ponytail: in-process semaphore caps CPU-heavy jobs per worker; use a job queue if you need cross-worker limits
_jobs = asyncio.Semaphore(config.MAX_CONCURRENT_JOBS)


@app.exception_handler(ValidationError)
async def _validation_error(_: Request, exc: ValidationError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def _bad_request(_: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Parameter tidak valid. Nilai pengaturan harus 0-100."}, status_code=422)


@app.exception_handler(Exception)
async def _unexpected(_: Request, exc: Exception):
    log.exception("Unhandled error")  # details go to the server log only
    return JSONResponse({"detail": "Terjadi kesalahan internal saat memproses gambar."}, status_code=500)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(FRONTEND / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/remove", response_class=Response, responses={200: {"content": {"image/png": {}}}})
async def remove_background(
    file: UploadFile = File(...),
    sensitivity: int = Form(50, ge=0, le=100),
    noise_reduction: int = Form(40, ge=0, le=100),
    contrast: int = Form(50, ge=0, le=100),
    edge_smoothing: int = Form(30, ge=0, le=100),
):
    # Read at most limit+1 bytes so an oversized upload is rejected without buffering all of it.
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    validate_upload(file.filename, file.content_type, data)

    params = ProcessingParams(sensitivity, noise_reduction, contrast, edge_smoothing)
    async with _jobs:
        png = await run_in_threadpool(process_bytes, data, params)

    return Response(
        png,
        media_type="image/png",
        headers={
            "Content-Disposition": 'attachment; filename="signature-transparent.png"',
            "Cache-Control": "no-store",
        },
    )
