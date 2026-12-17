/* SmartDeco — comportements des pages (sans framework, sans compilation). */
"use strict";

const T = JSON.parse(document.getElementById("i18n")?.textContent || "{}");

function csrf() {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

/** Appel de l'API REST avec la session du site. Lève une Error avec le message du serveur. */
async function api(url, { method = "GET", json, form } = {}) {
  const headers = { "X-CSRFToken": csrf(), Accept: "application/json" };
  let body;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  else if (form) body = form;
  const res = await fetch(url, { method, headers, body, credentials: "same-origin" });
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch (_) { /* réponse vide */ }
  if (!res.ok) {
    const err = new Error((data && data.message) || T.error);
    err.data = data; err.status = res.status;
    throw err;
  }
  return data;
}
window.api = api;
window.T = T;

function flash(text, kind = "error") {
  let box = document.querySelector("ul.messages");
  if (!box) {
    box = document.createElement("ul");
    box.className = "messages";
    document.querySelector("main").prepend(box);
  }
  const li = document.createElement("li");
  li.className = kind;
  li.textContent = text;
  box.appendChild(li);
  li.scrollIntoView({ block: "nearest", behavior: "smooth" });
  setTimeout(() => li.remove(), kind === "error" ? 20000 : 6000);
}
window.flash = flash;

function reloadWith(params) {
  const url = new URL(location.href);
  Object.entries(params || {}).forEach(([k, v]) => url.searchParams.set(k, v));
  location.href = url.toString();
}

/* ---------- navigation, langue, confirmations ---------- */
document.querySelector("[data-toggle-nav]")?.addEventListener("click", () => document.getElementById("nav").classList.toggle("open"));
document.querySelectorAll("[data-autosubmit]").forEach((el) => el.addEventListener("change", () => el.form.submit()));
document.addEventListener("submit", (e) => {
  const f = e.target;
  if (f.dataset.confirm && !confirm(f.dataset.confirm)) e.preventDefault();
});

/* ---------- boutons d'API génériques : data-post / data-delete ---------- */
document.addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-post], [data-delete]");
  if (!btn) return;
  e.preventDefault();
  if (btn.dataset.confirm && !confirm(btn.dataset.confirm)) return;
  btn.disabled = true;
  try {
    const url = btn.dataset.post || btn.dataset.delete;
    const data = await api(url, { method: btn.dataset.post ? "POST" : "DELETE", json: btn.dataset.json ? JSON.parse(btn.dataset.json) : btn.dataset.post ? {} : undefined });
    if (btn.dataset.then === "job" && data && data.id) return trackJob(data.id);
    if (btn.dataset.flash) flash(btn.dataset.flash, "success");
    if (btn.dataset.then !== "stay") location.reload();
  } catch (err) {
    flash(err.message);
  } finally {
    btn.disabled = false;
  }
});

/* ---------- formulaires d'API génériques : data-api-form ---------- */
document.addEventListener("submit", async (e) => {
  const f = e.target.closest("form[data-api-form]");
  if (!f) return;
  e.preventDefault();
  if (f.dataset.confirm && !confirm(f.dataset.confirm)) return;
  // Les données sont lues avant de désactiver le bouton : un bouton désactivé n'envoie pas sa valeur.
  const fd = new FormData(f, e.submitter && e.submitter.name ? e.submitter : undefined);
  const btn = e.submitter || f.querySelector("[type=submit]");
  if (btn) btn.disabled = true;
  try {
    let opts;
    if (f.enctype === "multipart/form-data") opts = { method: "POST", form: fd };
    else {
      const json = {};
      fd.forEach((v, k) => { if (k !== "csrfmiddlewaretoken") json[k] = v; });
      if (f.dataset.number) f.dataset.number.split(",").forEach((k) => { if (json[k] !== undefined && json[k] !== "") json[k] = Number(json[k]); });
      opts = { method: f.dataset.method || "POST", json };
    }
    const data = await api(f.dataset.apiForm, opts);
    if (f.dataset.then === "share") return showShare(f, data);
    if (f.dataset.then === "job") return trackJob(data.id);
    if (f.dataset.then === "stay-flash") return flash(T.saved, "success");
    location.reload();
  } catch (err) {
    flash(err.message);
    if (err.data && err.data.details && err.data.details.alerts) renderChecks(err.data.details);
  } finally {
    if (btn) btn.disabled = false;
  }
});

function showShare(form, data) {
  const url = new URL(data.path, location.origin).toString();
  const out = form.querySelector("[data-share-out]");
  out.value = url;
  out.hidden = false;
  out.select();
  navigator.clipboard?.writeText(url).then(() => flash(T.copied, "success"), () => {});
}

/* ---------- suivi d'une tâche IA (brouillon, rendu) ---------- */
async function trackJob(jobId) {
  const box = document.getElementById("job");
  if (box) box.hidden = false;
  const bar = box?.querySelector(".progress > div");
  const step = box?.querySelector("[data-step]");
  for (;;) {
    let job;
    try { job = await api(`/api/jobs/${jobId}`); } catch (err) { flash(err.message); return; }
    if (bar) bar.style.width = `${job.progress}%`;
    if (step) step.textContent = job.step;
    if (job.status === "DONE") { flash(T.draftReady, "success"); setTimeout(() => location.reload(), 500); return; }
    if (job.status === "FAILED") { flash(`${T.failed} : ${job.error || ""}`); if (box) box.hidden = true; return; }
    await new Promise((r) => setTimeout(r, 1200));
  }
}
window.trackJob = trackJob;
const pending = document.querySelector("[data-track-job]");
if (pending) trackJob(pending.dataset.trackJob);

/* ---------- comparaison avant / après ---------- */
document.querySelectorAll(".compare").forEach((cmp) => {
  const range = cmp.querySelector("input[type=range]");
  const after = cmp.querySelector(".after");
  const handle = cmp.querySelector(".handle");
  const set = () => { after.style.clipPath = `inset(0 0 0 ${range.value}%)`; handle.style.left = `${range.value}%`; };
  range?.addEventListener("input", set);
  if (range) set();
});
document.querySelectorAll(".versions button").forEach((b) => b.addEventListener("click", () => {
  const after = document.querySelector(".compare .after");
  if (after) after.src = b.dataset.src;
  document.querySelectorAll(".versions button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll("[data-image-target]").forEach((el) => { el.dataset.imageId = b.dataset.id; });
  document.querySelectorAll("[data-thumb]").forEach((el) => el.classList.toggle("secondary", Number(b.dataset.thumb || 0) !== Number(el.dataset.thumb)));
}));

/* ---------- recoloration en un clic ---------- */
const recolor = document.getElementById("recolor");
if (recolor) {
  let hex = null;
  const custom = recolor.querySelector("input[type=color]");
  recolor.querySelectorAll("button.swatch").forEach((s) => s.addEventListener("click", () => {
    hex = s.dataset.hex;
    custom.value = hex.toLowerCase();
    recolor.querySelectorAll("button.swatch").forEach((x) => x.classList.toggle("selected", x === s));
  }));
  custom?.addEventListener("input", () => { hex = custom.value.toUpperCase(); recolor.querySelectorAll("button.swatch").forEach((x) => x.classList.remove("selected")); });
  recolor.querySelector("[data-apply]")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const zone = recolor.querySelector("select[name=zone]").value;
    const imageId = recolor.dataset.imageId;
    if (!hex) hex = custom.value.toUpperCase();
    btn.disabled = true;
    try {
      const img = await api(`/api/images/${imageId}/recolor`, { method: "POST", json: { targets: [{ zone, hex }] } });
      reloadWith({ image: img.id });
    } catch (err) { flash(err.message); } finally { btn.disabled = false; }
  });
}

/* ---------- avis sur un brouillon (pouce) ---------- */
document.querySelectorAll("[data-thumb]").forEach((b) => b.addEventListener("click", async () => {
  const target = document.querySelector("[data-image-target]");
  const id = target?.dataset.imageId;
  if (!id) return;
  const reason = b.dataset.thumb === "-1" ? (document.querySelector("select[name=feedback_reason]")?.value || "") : "";
  try {
    await api(`/api/images/${id}/feedback`, { method: "POST", json: { thumb: Number(b.dataset.thumb), reason } });
    flash(T.thanks, "success");
    document.querySelectorAll("[data-thumb]").forEach((x) => x.classList.toggle("secondary", x !== b));
    document.querySelector(`.versions button[data-id="${id}"]`)?.setAttribute("data-thumb", b.dataset.thumb);
  } catch (err) { flash(err.message); }
}));

/* ---------- liste d'achat ---------- */
document.querySelectorAll("[data-shopping-qty]").forEach((input) => input.addEventListener("change", async () => {
  try {
    await api(input.dataset.url, { method: "POST", json: { product_id: Number(input.dataset.shoppingQty), quantity: Number(input.value) } });
    location.reload();
  } catch (err) { flash(err.message); }
}));

/* ---------- résultat du contrôle automatique ---------- */
function renderChecks(checks) {
  const box = document.getElementById("checks");
  if (!box || !checks) return;
  const ul = document.createElement("ul");
  ul.className = "alerts";
  (checks.alerts || []).forEach((a) => {
    const li = document.createElement("li");
    li.innerHTML = `<span class="badge ${a.level === "error" ? "err" : "warn"}"></span> `;
    li.querySelector("span").textContent = a.level === "error" ? "✕" : "!";
    li.append(document.createTextNode(a.message));
    ul.appendChild(li);
  });
  box.querySelector("[data-checks-list]").replaceChildren(ul);
  box.querySelector("[data-total]").textContent = checks.total;
  box.querySelector("[data-remaining]").textContent = checks.remaining;
  box.querySelector("[data-ok]").hidden = !checks.ok;
}
window.renderChecks = renderChecks;

/* ---------- catalogue : ajout à la liste d'achat d'un projet ---------- */
document.querySelectorAll("form[data-add-to-project]").forEach((f) => {
  const sync = () => { f.dataset.apiForm = `/api/projects/${f.project.value}/shopping-list`; };
  f.project.addEventListener("change", sync);
  sync();
  f.dataset.then = "stay-flash";
});
