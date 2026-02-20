const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("fileInput");
const browseBtn = document.getElementById("browseBtn");
const fileList = document.getElementById("fileList");
const processBtn = document.getElementById("processBtn");
const statusEl = document.getElementById("status");
const missRateInput = document.getElementById("missRate");
const seedInput = document.getElementById("seed");

/** @type {File|null} */
let selectedFile = null;

function setStatus(message, tone = "neutral") {
  statusEl.textContent = message;
  statusEl.dataset.tone = tone;
}

function pickSinglePdf(files) {
  for (const file of files) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      continue;
    }
    return file;
  }
  return null;
}

function renderFileList() {
  fileList.innerHTML = "";
  if (!selectedFile) {
    const li = document.createElement("li");
    li.textContent = "No file selected";
    li.className = "empty";
    fileList.appendChild(li);
    return;
  }

  const li = document.createElement("li");
  li.textContent = `${selectedFile.name} (${(selectedFile.size / 1024 / 1024).toFixed(2)} MB)`;
  fileList.appendChild(li);
}

function addFiles(files) {
  const pdfFiles = files.filter((file) => file.name.toLowerCase().endsWith(".pdf"));
  if (pdfFiles.length === 0) {
    setStatus("Please choose a PDF file.", "error");
    return;
  }
  selectedFile = pdfFiles[0];
  renderFileList();
  if (pdfFiles.length > 1) {
    setStatus(`Only one file is allowed. Using "${selectedFile.name}".`, "neutral");
  } else {
    setStatus(`"${selectedFile.name}" ready.`);
  }
}

function apiCandidates() {
  const localHostLike = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
  const usingLiveServer = window.location.port === "5500";
  if (localHostLike && usingLiveServer) {
    return [
      "http://127.0.0.1:8000/api/redact",
      "http://localhost:8000/api/redact",
      "/api/redact",
    ];
  }
  return ["/api/redact"];
}

async function postRedact(formData) {
  const targets = apiCandidates();
  let lastError = null;

  for (let i = 0; i < targets.length; i += 1) {
    const target = targets[i];
    try {
      const response = await fetch(target, {
        method: "POST",
        body: formData,
      });

      if (response.ok) {
        return response;
      }

      const body = await response.json().catch(() => ({ detail: "" }));
      const detail = body.detail || `Request failed (${response.status})`;
      if ((response.status === 404 || response.status === 405) && i < targets.length - 1) {
        continue;
      }
      throw new Error(detail);
    } catch (error) {
      lastError = error;
    }
  }

  throw lastError || new Error("Failed to contact the redaction API.");
}

async function processFiles() {
  if (!selectedFile) {
    setStatus("Please add one PDF file.", "error");
    return;
  }

  const missRate = Number(missRateInput.value);
  if (Number.isNaN(missRate) || missRate < 0 || missRate > 1) {
    setStatus("Miss rate must be between 0.0 and 1.0.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("file", selectedFile, selectedFile.name);
  formData.append("miss_rate", String(missRate));

  const seed = seedInput.value.trim();
  if (seed.length > 0) {
    formData.append("seed", seed);
  }

  setStatus("Processing PDFs...");
  processBtn.disabled = true;

  try {
    const response = await postRedact(formData);

    if (!response.ok) {
      const data = await response.json().catch(() => ({ detail: "Unknown error" }));
      throw new Error(data.detail || "Failed to process PDFs");
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename=\"?([^\";]+)\"?/i);
    const downloadName = match ? match[1] : "redacted.pdf";
    anchor.download = downloadName;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);

    setStatus(`Done. Downloaded ${downloadName}.`, "success");
  } catch (error) {
    const message =
      error.message ||
      "Processing failed. If you are on Live Server (5500), make sure backend is running on 127.0.0.1:8000.";
    setStatus(message, "error");
  } finally {
    processBtn.disabled = false;
  }
}

dropzone.addEventListener("click", () => fileInput.click());
browseBtn.addEventListener("click", (event) => {
  event.stopPropagation();
  fileInput.click();
});
dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    fileInput.click();
  }
});

["dragenter", "dragover"].forEach((eventName) => {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    event.stopPropagation();
    dropzone.classList.add("dragging");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    event.stopPropagation();
    dropzone.classList.remove("dragging");
  });
});

dropzone.addEventListener("drop", (event) => {
  const files = [...event.dataTransfer.files];
  addFiles(files);
});

fileInput.addEventListener("change", () => {
  const files = [...fileInput.files];
  addFiles(files);
  fileInput.value = "";
});

processBtn.addEventListener("click", processFiles);

renderFileList();
setStatus("Add one PDF to begin.");
