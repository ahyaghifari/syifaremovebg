(() => {
  const MAX_BYTES = 12 * 1024 * 1024;
  const EXTS = ["jpg", "jpeg", "png", "webp"];
  const MIMES = ["image/jpeg", "image/png", "image/webp"];
  const DEFAULTS = { sensitivity: 50, noise_reduction: 40, contrast: 50, edge_smoothing: 30 };

  const $ = (id) => document.getElementById(id);
  const dz = $("dropzone"), input = $("file-input"), preview = $("preview");
  const processBtn = $("process"), resetBtn = $("reset"), errorEl = $("error");
  const results = $("results"), before = $("before"), after = $("after"), download = $("download");
  const sliders = Object.keys(DEFAULTS).map($);

  let file = null, srcUrl = null, outUrl = null;

  const showError = (msg) => { errorEl.textContent = msg; errorEl.hidden = !msg; };
  const fmtSize = (b) => (b < 1024 * 1024 ? (b / 1024).toFixed(0) + " KB" : (b / 1048576).toFixed(2) + " MB");

  function validate(f) {
    const ext = (f.name.split(".").pop() || "").toLowerCase();
    if (!EXTS.includes(ext) || (f.type && !MIMES.includes(f.type))) return "Format tidak didukung. Gunakan JPG, JPEG, PNG, atau WEBP.";
    if (f.size === 0) return "File kosong.";
    if (f.size > MAX_BYTES) return `Ukuran file ${fmtSize(f.size)} melebihi batas 12 MB.`;
    return null;
  }

  function clearResult() {
    if (outUrl) URL.revokeObjectURL(outUrl);
    outUrl = null;
    after.removeAttribute("src");
    download.removeAttribute("href");
    results.hidden = true;
  }

  function setFile(f) {
    showError("");
    const err = validate(f);
    if (err) return showError(err);

    const url = URL.createObjectURL(f);
    const probe = new Image();
    probe.onload = () => {
      clearResult();
      if (srcUrl) URL.revokeObjectURL(srcUrl);
      file = f; srcUrl = url;
      preview.src = before.src = url;
      preview.hidden = false;
      dz.classList.add("has-image");
      $("file-name").textContent = f.name;
      $("file-info").textContent = `${probe.naturalWidth}×${probe.naturalHeight} · ${fmtSize(f.size)}`;
      $("file-meta").hidden = false;
      processBtn.disabled = resetBtn.disabled = false;
    };
    probe.onerror = () => { URL.revokeObjectURL(url); showError("File gambar rusak atau tidak dapat dibaca."); };
    probe.src = url;
  }

  async function run() {
    if (!file) return;
    showError("");
    const body = new FormData();
    body.append("file", file, file.name);
    sliders.forEach((s) => body.append(s.id, s.value));

    processBtn.disabled = true;
    processBtn.querySelector(".spinner").hidden = false;
    processBtn.querySelector(".label").textContent = "Memproses…";
    try {
      const res = await fetch("/api/remove", { method: "POST", body });
      if (!res.ok) {
        let msg = "Gagal memproses gambar.";
        try { msg = (await res.json()).detail || msg; } catch { /* non-JSON error */ }
        throw new Error(msg);
      }
      const blob = await res.blob();
      clearResult();
      outUrl = URL.createObjectURL(new Blob([blob], { type: "image/png" }));
      after.src = download.href = outUrl;
      after.onload = () => { $("result-info").textContent = `· PNG RGBA ${after.naturalWidth}×${after.naturalHeight}`; };
      results.hidden = false;
      results.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      showError(e.message === "Failed to fetch" ? "Tidak dapat terhubung ke server." : e.message);
    } finally {
      processBtn.disabled = !file;
      processBtn.querySelector(".spinner").hidden = true;
      processBtn.querySelector(".label").textContent = "Remove Background";
    }
  }

  function reset() {
    clearResult();
    if (srcUrl) URL.revokeObjectURL(srcUrl);
    file = srcUrl = null;
    input.value = "";
    preview.hidden = true;
    preview.removeAttribute("src");
    before.removeAttribute("src");
    dz.classList.remove("has-image");
    $("file-meta").hidden = true;
    processBtn.disabled = resetBtn.disabled = true;
    showError("");
  }

  input.addEventListener("change", () => input.files[0] && setFile(input.files[0]));
  ["dragenter", "dragover"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
  dz.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files[0];
    if (f) setFile(f);
  });

  sliders.forEach((s) => s.addEventListener("input", () => { document.querySelector(`output[for=${s.id}]`).textContent = s.value; }));
  $("defaults").addEventListener("click", () => sliders.forEach((s) => { s.value = DEFAULTS[s.id]; s.dispatchEvent(new Event("input")); }));
  processBtn.addEventListener("click", run);
  resetBtn.addEventListener("click", reset);
})();
