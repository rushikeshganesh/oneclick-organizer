"use strict";

const DEMO_MESSY = [
  { name: "scan_0042.pdf", meta: "420 KB · random name" },
  { name: "document_final.docx", meta: "88 KB · Word document" },
  { name: "Screenshot 2026-12-22.png", meta: "1.2 MB · PNG capture" },
  { name: "DSC_0421.jpg", meta: "4.6 MB · EXIF: iPhone 15" },
  { name: "trip_movie.mkv", meta: "2.40 GB · video file" },
  { name: "my_web_app/", meta: "folder · has package.json" },
  { name: "OldFolder/", meta: "folder · empty" },
  { name: "q4_export.xlsx", meta: "190 KB · Bank Statement" },
  { name: "nda_signed.pdf", meta: "310 KB · Legal document" },
  { name: "setup_v2.exe", meta: "64 MB · Windows installer" },
];

const DEMO_ORGANIZED = [
  { folder: "Documents/Invoices & Receipts", count: "1 file · scan_0042.pdf", tag: "Smart docs", cls: "chip-doc" },
  { folder: "Documents/Resumes & CVs", count: "1 file · document_final.docx", tag: "Smart docs", cls: "chip-doc" },
  { folder: "Documents/Tax & Finance", count: "1 file · q4_export.xlsx", tag: "Smart docs", cls: "chip-doc" },
  { folder: "Documents/Contracts & Legal", count: "1 file · nda_signed.pdf", tag: "Smart docs", cls: "chip-doc" },
  { folder: "Images/Screenshots", count: "1 file · Screenshot 2026-12-22.png", tag: "Screenshot", cls: "chip-img" },
  { folder: "Images/Photos/2026/12 - Dec", count: "1 file · DSC_0421.jpg", tag: "EXIF Date", cls: "chip-img" },
  { folder: "Big Files/Huge (1 GB+)", count: "1 file · trip_movie.mkv (2.40 GB)", tag: "Big File", cls: "chip-big" },
  { folder: "Installers/Apps", count: "1 file · setup_v2.exe (64 MB)", tag: "Subcategory", cls: "chip-big" },
  { folder: "Folders/Code & Projects", count: "1 folder · my_web_app/", tag: "Project", cls: "chip-dir" },
  { folder: "Folders/Empty Folders", count: "1 folder · OldFolder/", tag: "Folder", cls: "chip-dir" },
];

const demoWindow = document.getElementById("demo-window");
const demoList = document.getElementById("demo-list");
const demoBadge = document.getElementById("demo-status-badge");
const demoNote = document.getElementById("demo-note");
const organizeBtn = document.getElementById("demo-organize-btn");
const undoBtn = document.getElementById("demo-undo-btn");

function renderMessy() {
  demoWindow.dataset.state = "messy";
  demoBadge.textContent = "10 unsorted items";
  demoNote.textContent = "Zero rules configured. Runs completely locally.";
  organizeBtn.disabled = false;
  undoBtn.disabled = true;

  demoList.innerHTML = "";
  for (const item of DEMO_MESSY) {
    const el = document.createElement("div");
    el.className = "demo-item";
    const title = document.createElement("strong");
    title.textContent = item.name;
    const meta = document.createElement("small");
    meta.textContent = item.meta;
    el.append(title, meta);
    demoList.append(el);
  }
}

function renderOrganized() {
  demoWindow.dataset.state = "organized";
  demoBadge.textContent = "Organized in 0.08s";
  demoNote.textContent = "Instant Undo restores every file & removes empty folders.";
  organizeBtn.disabled = true;
  undoBtn.disabled = false;

  demoList.innerHTML = "";
  for (const group of DEMO_ORGANIZED) {
    const el = document.createElement("div");
    el.className = "demo-item";
    const tag = document.createElement("span");
    tag.className = `chip-tag ${group.cls}`;
    tag.textContent = group.tag;
    const title = document.createElement("strong");
    title.textContent = group.folder;
    const meta = document.createElement("small");
    meta.textContent = group.count;
    el.append(tag, title, meta);
    demoList.append(el);
  }
}

organizeBtn.addEventListener("click", renderOrganized);
undoBtn.addEventListener("click", renderMessy);
renderMessy();

// Light / Dark theme toggle (defaults to Light mode)
const themeBtn = document.getElementById("theme-toggle");
const themeIcon = document.getElementById("theme-icon");

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const isDark = theme === "dark";
  themeIcon.textContent = isDark ? "☀️" : "🌙";
  themeBtn.setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
  localStorage.setItem("axon_theme", theme);
}

const savedTheme = localStorage.getItem("axon_theme");
setTheme(savedTheme === "dark" ? "dark" : "light");

themeBtn.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(next);
});

// Privacy-friendly traffic ping (zero cookies, runs once per page load)
(function trackVisit() {
  const host = window.location.hostname;
  if (host === "127.0.0.1" || host === "localhost" || window.location.protocol === "file:") return;
  const isNewVisit = !sessionStorage.getItem("axon_visited");
  if (isNewVisit) sessionStorage.setItem("axon_visited", "1");
  fetch("/api/track", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ isNewVisit, referrer: document.referrer || "" }),
    keepalive: true,
  }).catch(() => {});
})();

// Early-access waitlist form (Cloudflare Workers + D1 backend)
const form = document.getElementById("waitlist-form");
const emailInput = document.getElementById("waitlist-email");
const submitBtn = document.getElementById("waitlist-submit");
const statusEl = document.getElementById("form-status");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = emailInput.value.trim();
  const botField = (form.elements["bot-field"]?.value || "").trim();
  statusEl.classList.remove("is-error");

  if (!email || !emailInput.checkValidity()) {
    statusEl.classList.add("is-error");
    statusEl.textContent = "Please enter a valid email address.";
    emailInput.focus();
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Saving...";

  try {
    const isLocalPreview =
      window.location.hostname === "127.0.0.1" ||
      window.location.hostname === "localhost" ||
      window.location.protocol === "file:";

    if (isLocalPreview) {
      const saved = JSON.parse(localStorage.getItem("axon_waitlist") || "[]");
      if (!saved.includes(email)) saved.push(email);
      localStorage.setItem("axon_waitlist", JSON.stringify(saved));
      statusEl.textContent = "Preview saved locally. Live signups are stored in Cloudflare D1.";
    } else {
      const resp = await fetch("/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ email, botField }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.error || `HTTP ${resp.status}`);
      }
      statusEl.textContent = data.alreadySignedUp
        ? "You're already on the early-access list! Watch your inbox."
        : "You're on the list! We'll email you when OneClick Organizer goes live.";
    }
    emailInput.value = "";
  } catch (err) {
    statusEl.classList.add("is-error");
    statusEl.textContent = err.message || "Could not submit right now. Please try again in a moment.";
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Notify Me";
  }
});
