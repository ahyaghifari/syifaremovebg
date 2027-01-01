# Signature Background Remover

API standalone untuk menghapus background kertas dari foto/scan tanda tangan tinta hitam dan menghasilkan **PNG RGBA transparan**. Semua pemrosesan berjalan lokal (OpenCV + NumPy + Pillow), tanpa API eksternal dan tanpa internet.

## Fitur

- `POST /api/remove`: upload JPG, JPEG, PNG, WEBP (maks 5 MB), respon PNG RGBA dengan resolusi sama dengan aslinya
- Pengaturan: sensitivitas tinta, noise reduction, contrast enhancement, edge smoothing
- Garis kertas bergaris biru/merah ikut terhapus
- Gambar diproses di memori, tidak pernah disimpan ke disk

> Saat ini hanya API. Halaman web di [frontend/](frontend/) disimpan tetapi tidak disajikan server.

## Algoritma

Kode: [app/image_processor.py](app/image_processor.py).

| Langkah | Teknik | Alasan |
|---|---|---|
| 1 | `ImageOps.exif_transpose`, kanal tercerah `max(R,G,B)` | Foto HP sering berotasi lewat EXIF. Tinta hitam gelap di semua kanal, sedangkan garis kertas biru/merah tetap terang di salah satu kanal, jadi ikut terhapus seperti kertas. |
| 2 | **Estimasi kertas lokal**: morphological *closing* (kernel elips) pada salinan kecil + median blur | Closing menghapus goresan gelap tapi mempertahankan gradasi cahaya/bayangan. Dikerjakan di resolusi kecil agar cepat. |
| 3 | **Flat-field division**: `ink = 1 - gray / paper` | Menormalkan kontras & pencahayaan tidak merata: kertas ≈ 0 di mana pun, tinta ≈ 0.8. |
| 4 | Threshold otomatis dari statistik gambar (median + k·MAD tekstur kertas; persentil tinta solid) | Tidak ada angka tetap: menyesuaikan kualitas kertas, kamera, dan kompresi JPEG. |
| 5 | **Alpha matting sederhana**: `alpha = smoothstep((ink - lo) / (hi - lo))` | Inti goresan opaque, tepi anti-aliasing dan goresan tipis mendapat alpha parsial, jadi tepi halus dan garis tipis tidak hilang. |
| 6 | Gaussian blur sub-piksel pada peta densitas (edge smoothing) | Menghaluskan tepi bergerigi tanpa menebalkan/menipiskan goresan. |
| 7 | **Hysteresis connected components** | Blob dipertahankan hanya jika berisi piksel tinta kuat dan tidak terlalu kecil. Bintik/debu hilang tanpa *opening* yang bisa mengikis goresan. |
| 8 | RGB = hitam murni, paper = `(0,0,0,0)` | Tidak ada halo putih/abu-abu ketika ditempel di dokumen berwarna. |

**Sengaja tidak dipakai:** *adaptive threshold*. Hasilnya biner (tepi kasar, goresan pudar terputus), dan block size-nya gagal pada goresan tebal. Flat-field division menyelesaikan masalah yang sama (pencahayaan tidak merata) tetapi intensitasnya tetap kontinu.

> Semua output dihitamkan. Tanda tangan bertinta biru juga akan menjadi hitam.

## Persyaratan Sistem

- Python 3.12 (sudah diuji juga dengan 3.13+), pip
- RAM ±1 GB per proses worker untuk gambar besar (40 MP)
- Opsional: Docker 24+ dan Docker Compose v2

## Instalasi: Windows 11

```powershell
cd signature-background-remover
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1      # kalau diblokir: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Cek: http://127.0.0.1:8000/health, coba API lewat http://127.0.0.1:8000/docs

## Instalasi: Linux (Ubuntu/Debian)

```bash
sudo apt install -y python3.12 python3.12-venv
cd signature-background-remover
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

Mode development (auto reload): `uvicorn app.main:app --reload`.

## Docker

```bash
docker compose up -d --build
docker compose logs -f
```

API tersedia di http://127.0.0.1:8999 (hanya dari server itu sendiri; ubah di `ports` pada `docker-compose.yml`). Container berjalan sebagai user non-root, filesystem read-only, dan memiliki healthcheck ke `/health`.

Tanpa Compose:

```bash
docker build -t signature-bg-remover .
docker run -d -p 8000:8000 --name sigbg signature-bg-remover
```

Untuk production, letakkan di belakang reverse proxy (Nginx/Caddy) dengan HTTPS dan `client_max_body_size 6m`.

## Konfigurasi (environment variable)

| Variabel | Default | Keterangan |
|---|---|---|
| `MAX_UPLOAD_MB` | `5` | Batas ukuran upload |
| `MAX_PIXELS` | `40000000` | Batas jumlah piksel (anti decompression bomb) |
| `MAX_SIDE` | `10000` | Batas panjang sisi maksimum (px) |
| `MIN_SIDE` | `16` | Batas panjang sisi minimum (px) |
| `MAX_CONCURRENT_JOBS` | CPU/2 | Job pemrosesan paralel per worker |
| `WEB_CONCURRENCY` | `2` | Jumlah worker uvicorn (Docker) |

Jika `MAX_UPLOAD_MB` diubah, ubah juga `MAX_BYTES` di [frontend/js/app.js](frontend/js/app.js).

## API

Dokumentasi lengkap (error, contoh Python/JS/Node/PHP, panduan parameter): [docs/API.md](docs/API.md).

### `GET /health`
```json
{"status": "ok"}
```

### `POST /api/remove`
`multipart/form-data`:

| Field | Tipe | Default | Keterangan |
|---|---|---|---|
| `file` | file | wajib | JPG/JPEG/PNG/WEBP, ≤ 5 MB |
| `sensitivity` | int 0–100 | 50 | Tinggi = tinta pudar/tipis ikut terambil |
| `noise_reduction` | int 0–100 | 40 | Tinggi = bintik yang lebih besar dibuang |
| `contrast` | int 0–100 | 50 | Tinggi = goresan lebih pekat/solid |
| `edge_smoothing` | int 0–100 | 30 | Tinggi = tepi lebih halus |

Respon `200`: `image/png` (RGBA), `Content-Disposition: attachment; filename="signature-transparent.png"`.

Error (JSON `{"detail": "..."}`): `400` file rusak/kosong/resolusi terlalu kecil, `413` file/resolusi terlalu besar, `415` format/MIME tidak didukung, `422` parameter di luar 0–100, `500` kesalahan internal (detail hanya dicatat di log server).

Contoh:

```bash
curl -F "file=@ttd.jpg;type=image/jpeg" -F sensitivity=60 \
     http://localhost:8000/api/remove -o signature-transparent.png
```

Dokumentasi interaktif (Swagger): http://localhost:8000/docs

## Mengubah Parameter Pemrosesan

- **Per request:** empat field form di atas.
- **Default API & algoritma:** `ProcessingParams` di [app/image_processor.py](app/image_processor.py). Konstanta lanjutan:
  - `BG_WORK_SIZE` / `BG_KERNEL`: skala estimasi kertas. Naikkan `BG_KERNEL` jika goresan sangat tebal (spidol) ikut terhapus di bagian tengah.
  - Faktor `k` dan `floor` di `compute_thresholds`: batas bawah tinta.
  - `4e-5` di `extract_signature`: luas bintik maksimum (relatif terhadap luas gambar) pada noise reduction 100.

Panduan cepat:

| Gejala | Ubah |
|---|---|
| Goresan tipis putus/hilang | Sensitivitas naik, noise reduction turun |
| Bintik/serat kertas tersisa | Noise reduction naik, sensitivitas turun |
| Tinta terlihat abu-abu/tipis | Contrast naik |
| Tepi bergerigi | Edge smoothing naik |
| Tepi terlalu lembut/blur | Edge smoothing turun |

## Testing

```bash
pip install pytest httpx
pytest -q
```

Test ([tests/test_image_processor.py](tests/test_image_processor.py)) membuat tanda tangan sintetis yang mask tintanya diketahui, lalu memeriksa piksel PNG hasil decode: background polos, goresan tipis, tebal, kompleks (termasuk titik kecil), noise ringan, pencahayaan tidak merata + bayangan, alpha bergradasi di tepi, kanal RGBA, alpha 0 pada kertas, dimensi sama, serta validasi API (MIME, ekstensi, file rusak, ukuran, parameter).

## Troubleshooting

| Masalah | Solusi |
|---|---|
| `py -3.12` tidak ditemukan (Windows) | Install Python 3.12 dari python.org, centang "Add to PATH". |
| `ImportError: libGL.so.1` (Linux) | Pastikan memakai `opencv-python-headless` (sesuai requirements), bukan `opencv-python`. |
| Port 8000 sudah dipakai | `uvicorn app.main:app --port 8080` atau ubah mapping port di `docker-compose.yml`. |
| Upload gagal "melebihi 5 MB" | Kompres foto atau naikkan `MAX_UPLOAD_MB` (dan `MAX_BYTES` di app.js). |
| "Resolusi gambar terlalu besar" | Perkecil gambar atau naikkan `MAX_PIXELS` / `MAX_SIDE`. |
| Bagian tengah goresan spidol tebal berlubang | Naikkan `BG_KERNEL` (mis. 25). |
| Bayangan gelap tajam ikut menjadi tinta | Foto ulang dengan cahaya lebih rata; algoritma menangani bayangan lembut, bukan bayangan tajam. |
| Proses lambat di server kecil | Turunkan `WEB_CONCURRENCY`/`MAX_CONCURRENT_JOBS`, atau batasi resolusi input. |
| Di belakang Nginx muncul `413` | Set `client_max_body_size 6m;`. |

## Struktur

```text
app/
  main.py              FastAPI app, routes, error handling
  config.py            limit (env var)
  validation.py        validasi ekstensi, MIME, ukuran, isi & resolusi gambar
  image_processor.py   algoritma ekstraksi tanda tangan
frontend/              UI web (belum dipakai, tidak disajikan server)
tests/                 unit & API test
Dockerfile, docker-compose.yml, requirements.txt
```
