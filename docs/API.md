# Signature Background Remover: Dokumentasi API

API ini menghapus background kertas dari gambar tanda tangan bertinta hitam dan mengembalikan **PNG RGBA transparan** dengan resolusi yang sama dengan gambar asli. Semua pemrosesan dilakukan di memori server, tanpa layanan eksternal, dan gambar tidak disimpan.

- **Versi:** 1.1.0
- **Base URL (dari aplikasi di server yang sama):** `http://127.0.0.1:8999`
- **Base URL (dari container Docker lain di network yang sama):** `http://signature-bg-remover:8000`
- **Swagger UI interaktif:** `{BASE_URL}/docs`
- **OpenAPI JSON:** `{BASE_URL}/openapi.json`

## Ringkasan Endpoint

| Method | Path | Fungsi |
|---|---|---|
| `GET` | `/health` | Pemeriksaan kesehatan server |
| `POST` | `/api/remove` | Hapus background, kembalikan PNG transparan |

Saat ini hanya API; halaman web (UI) tidak disajikan.

## Autentikasi

Tidak ada. API ditujukan untuk jaringan internal. Di `docker-compose.yml`, port hanya terbuka di `127.0.0.1`, sehingga API hanya bisa dipanggil dari server itu sendiri. Jika server dibuka ke internet, lindungi lewat reverse proxy (Nginx/Caddy) dengan HTTPS, dan tambahkan basic auth, IP allowlist, atau rate limit di sana.

## Batasan

| Batasan | Nilai default | Variabel env |
|---|---|---|
| Ukuran file maksimum | 5 MB | `MAX_UPLOAD_MB` |
| Jumlah piksel maksimum | 40.000.000 (±40 MP) | `MAX_PIXELS` |
| Panjang sisi maksimum | 10.000 px | `MAX_SIDE` |
| Panjang sisi minimum | 16 px | `MIN_SIDE` |
| Format yang diterima | JPEG, PNG, WEBP | – |
| Job paralel per worker | jumlah CPU ÷ 2 | `MAX_CONCURRENT_JOBS` |

Request di atas batas job paralel tidak ditolak. Request tersebut menunggu giliran.

---

## `GET /health`

Cek apakah server hidup. Cocok untuk load balancer, Docker healthcheck, atau monitoring.

**Respon `200 OK`**

```json
{"status": "ok"}
```

---

## `POST /api/remove`

Mengunggah satu gambar tanda tangan dan menerima PNG transparan.

### Request

- **Content-Type:** `multipart/form-data`

| Field | Tipe | Wajib | Default | Rentang | Keterangan |
|---|---|---|---|---|---|
| `file` | file | ya | – | – | Gambar `.jpg`, `.jpeg`, `.png`, atau `.webp`. MIME part harus `image/jpeg`, `image/png`, atau `image/webp`. |
| `sensitivity` | integer | tidak | `50` | 0–100 | Sensitivitas tinta. Makin tinggi, makin banyak tinta pudar atau goresan tipis yang terambil. |
| `noise_reduction` | integer | tidak | `40` | 0–100 | Makin tinggi, makin besar ukuran bintik atau debu yang dibuang. |
| `contrast` | integer | tidak | `50` | 0–100 | Makin tinggi, makin banyak bagian goresan yang menjadi pekat (alpha 255). |
| `edge_smoothing` | integer | tidak | `30` | 0–100 | Makin tinggi, makin halus tepi goresan. |

Validasi yang dilakukan server:
1. Ekstensi nama file. Nama file hanya dipakai untuk mengecek ekstensi, tidak pernah dipakai sebagai path.
2. MIME type dari part `file`.
3. Ukuran file.
4. Isi file benar-benar gambar JPEG, PNG, atau WEBP, dan bisa di-decode utuh.
5. Resolusi gambar berada dalam batas.

Orientasi EXIF dari foto HP diterapkan otomatis. Area transparan pada PNG input diperlakukan sebagai kertas.

### Respon sukses: `200 OK`

| Header | Nilai |
|---|---|
| `Content-Type` | `image/png` |
| `Content-Disposition` | `attachment; filename="signature-transparent.png"` |
| `Cache-Control` | `no-store` |

Body berupa biner PNG dengan karakteristik berikut:
- Mode **RGBA** (8-bit, 4 kanal).
- Lebar dan tinggi sama dengan gambar input, setelah rotasi EXIF diterapkan.
- Piksel kertas bernilai `(0, 0, 0, 0)`, yaitu transparan penuh.
- Piksel tinta berwarna hitam `(0, 0, 0)` dengan alpha 1–255. Bagian tengah goresan bernilai ±255, sedangkan tepi anti-aliasing bernilai di antaranya.

### Respon error

Semua error dikembalikan sebagai JSON:

```json
{"detail": "Pesan error yang bisa ditampilkan ke pengguna."}
```

| Status | Kapan terjadi | Contoh `detail` |
|---|---|---|
| `400` | File kosong | `File kosong.` |
| `400` | File rusak atau bukan gambar | `File gambar rusak atau tidak dapat dibaca.` |
| `400` | Resolusi terlalu kecil | `Resolusi gambar terlalu kecil (minimal 16px).` |
| `413` | File melebihi batas ukuran | `Ukuran file melebihi 5 MB.` |
| `413` | Resolusi melebihi batas | `Resolusi gambar terlalu besar (maks 10000px per sisi, 40 MP).` |
| `415` | Ekstensi tidak didukung | `Format file tidak didukung. Gunakan JPG, JPEG, PNG, atau WEBP.` |
| `415` | MIME type tidak didukung | `Tipe MIME tidak didukung. Gunakan JPG, JPEG, PNG, atau WEBP.` |
| `415` | Isi file bukan JPG, PNG, atau WEBP | `Isi file bukan JPG, PNG, atau WEBP yang valid.` |
| `422` | Field `file` tidak ada, atau parameter bukan angka 0–100 | `Parameter tidak valid. Nilai pengaturan harus 0-100.` |
| `500` | Kesalahan tak terduga di server | `Terjadi kesalahan internal saat memproses gambar.` |

Detail teknis error `500` hanya dicatat di log server dan tidak dikirim ke klien.

---

## Contoh Penggunaan

### curl (Linux/macOS)

```bash
curl -f -F "file=@ttd.jpg;type=image/jpeg" \
     -F sensitivity=60 -F noise_reduction=40 -F contrast=50 -F edge_smoothing=30 \
     http://127.0.0.1:8999/api/remove -o signature-transparent.png
```

### curl.exe (Windows PowerShell)

```powershell
curl.exe -f -F "file=@ttd.jpg;type=image/jpeg" -F sensitivity=60 `
  http://127.0.0.1:8999/api/remove -o signature-transparent.png
```

### Python (`requests`)

```python
import requests

with open("ttd.jpg", "rb") as f:
    r = requests.post(
        "http://127.0.0.1:8999/api/remove",
        files={"file": ("ttd.jpg", f, "image/jpeg")},
        data={"sensitivity": 60},
        timeout=60,
    )

if r.ok:
    with open("signature-transparent.png", "wb") as out:
        out.write(r.content)
else:
    print(r.status_code, r.json()["detail"])
```

### JavaScript (browser, dari origin yang sama)

```js
const fd = new FormData();
fd.append("file", fileInput.files[0]);
fd.append("sensitivity", "60");

const res = await fetch("/api/remove", { method: "POST", body: fd });
if (!res.ok) throw new Error((await res.json()).detail);
const url = URL.createObjectURL(await res.blob());
imgElement.src = url; // atau pakai <a href={url} download="signature-transparent.png">
```

### Node.js (18+)

```js
import { readFile, writeFile } from "node:fs/promises";

const fd = new FormData();
fd.append("file", new Blob([await readFile("ttd.jpg")], { type: "image/jpeg" }), "ttd.jpg");
fd.append("sensitivity", "60");

const res = await fetch("http://127.0.0.1:8999/api/remove", { method: "POST", body: fd });
if (!res.ok) throw new Error((await res.json()).detail);
await writeFile("signature-transparent.png", Buffer.from(await res.arrayBuffer()));
```

### PHP (cURL)

```php
$ch = curl_init("http://127.0.0.1:8999/api/remove");
curl_setopt_array($ch, [
    CURLOPT_POST => true,
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_POSTFIELDS => [
        "file" => new CURLFile("ttd.jpg", "image/jpeg", "ttd.jpg"),
        "sensitivity" => 60,
    ],
]);
$body = curl_exec($ch);
$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

if ($status === 200) {
    file_put_contents("signature-transparent.png", $body);
} else {
    echo json_decode($body, true)["detail"];
}
```

---

## Panduan Memilih Parameter

| Gejala pada hasil | Penyesuaian |
|---|---|
| Goresan tipis putus atau hilang | Naikkan `sensitivity` (60–80), turunkan `noise_reduction` |
| Masih ada bintik atau serat kertas | Naikkan `noise_reduction` (60–80), turunkan `sensitivity` |
| Tinta tampak abu-abu atau kurang pekat | Naikkan `contrast` (70–90) |
| Tepi goresan bergerigi | Naikkan `edge_smoothing` (50–70) |
| Tepi terlalu lembut atau blur | Turunkan `edge_smoothing` (0–15) |
| Garis kertas bergaris biru/merah masih tampak samar | Turunkan `sensitivity` (25–35) |

Nilai default sudah cocok untuk sebagian besar foto atau scan tanda tangan di kertas putih.

### Kertas bergaris

Garis kertas berwarna (biru, merah) otomatis dianggap kertas dan dihapus. Pada scan yang sangat bersih, garis tipis kadang masih tersisa samar; turunkan `sensitivity` ke sekitar 30. Garis **abu-abu atau hitam** belum bisa dihapus karena warnanya tidak bisa dibedakan dari tinta.

## Catatan Integrasi

- **CORS:** tidak diaktifkan. Pemanggilan dari JavaScript di domain lain akan diblokir browser. Panggilan server-ke-server (PHP, Python, Node, backend HRIS) tidak terpengaruh. Jika perlu akses dari domain lain, letakkan API di belakang reverse proxy yang sama dengan aplikasi pemanggil.
- **Timeout:** gambar 12 MP umumnya selesai di bawah 2 detik. Pasang timeout klien minimal 30–60 detik untuk gambar besar atau saat server sibuk.
- **RAM:** pemakaian RAM mengikuti resolusi gambar, bukan ukuran file: ±24 MB per megapiksel per gambar yang sedang diproses (12 MP ±320 MB, 40 MP ±970 MB). Total RAM yang dibutuhkan adalah `WEB_CONCURRENCY × MAX_CONCURRENT_JOBS × RAM per gambar`. Batasi lewat `MAX_PIXELS`.
- **Verifikasi transparansi:** jika ingin memastikan hasil, buka PNG dan cek mode `RGBA`. Contoh di Python: `Image.open(path).mode == "RGBA"`. Untuk mengecek piksel pojok yang berupa kertas: `Image.open(path).getpixel((0, 0))[3] == 0`.
- **Warna tinta:** semua output dihitamkan. Tanda tangan bertinta biru juga akan menjadi hitam.
- **Privasi:** gambar diproses di memori dan tidak disimpan. Respon dikirim dengan `Cache-Control: no-store`.
