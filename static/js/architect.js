/* Révision d'une proposition par l'architecte : palette, produits, quantités, notes, contrôle et envoi. */
"use strict";
(() => {
  const ed = document.getElementById("editor");
  if (!ed || ed.dataset.editable !== "1") return;
  const id = ed.dataset.proposalId;
  const tbody = ed.querySelector("[data-items] tbody");

  function refreshTotals() {
    let total = 0;
    tbody.querySelectorAll("tr").forEach((tr) => {
      const qty = Math.max(1, Number(tr.querySelector("[data-qty]").value) || 1);
      const sub = qty * Number(tr.dataset.price);
      tr.querySelector("[data-subtotal]").textContent = `${sub} DT`;
      total += sub;
    });
    ed.querySelector("[data-live-total]").textContent = `${total} DT`;
    const budget = Number(ed.dataset.budget);
    ed.querySelector("[data-live-total]").style.color = total > budget ? "var(--err)" : "";
  }

  function bindRow(tr) {
    tr.querySelector("[data-qty]").addEventListener("input", refreshTotals);
    tr.querySelector("[data-remove]")?.addEventListener("click", () => { tr.remove(); refreshTotals(); });
  }
  tbody.querySelectorAll("tr").forEach(bindRow);

  function payload() {
    const items = [...tbody.querySelectorAll("tr")].map((tr) => ({
      product_id: Number(tr.dataset.productId),
      quantity: Math.max(1, Number(tr.querySelector("[data-qty]").value) || 1),
      comment: tr.querySelector("[data-comment]").value,
    }));
    const colors = [...ed.querySelectorAll("[data-palette] input[type=color]")].map((c) => ({ hex: c.value.toUpperCase(), role: c.dataset.role || undefined, name: c.dataset.name || undefined }));
    return { image_id: Number(ed.dataset.imageId) || undefined, items, note: ed.querySelector("[data-note]").value, style: ed.querySelector("[data-style]").value || undefined, palette: colors.length ? { colors } : undefined };
  }

  async function save() {
    const p = await api(`/api/proposals/${id}`, { method: "PATCH", json: payload() });
    renderChecks(p.checks);
    return p;
  }

  ed.querySelector("[data-save]").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try { await save(); flash(T.saved, "success"); } catch (err) { flash(err.message); } finally { btn.disabled = false; }
  });
  ed.querySelector("[data-send]").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const p = await save();
      if (!p.checks.ok) { flash(p.checks.alerts.map((a) => a.message).join(" ")); return; }
      await api(`/api/proposals/${id}/send`, { method: "POST", json: {} });
      location.reload();
    } catch (err) { flash(err.message); if (err.data?.details) renderChecks(err.data.details); } finally { btn.disabled = false; }
  });

  // Recherche de produits à ajouter
  const search = ed.querySelector("[data-search]");
  const cat = ed.querySelector("[data-search-cat]");
  const results = ed.querySelector("[data-results]");
  let timer;
  async function runSearch() {
    const q = search.value.trim();
    if (!q && !cat.value) { results.replaceChildren(); return; }
    const params = new URLSearchParams({ page_size: "8", in_stock: "1" });
    if (q) params.set("q", q);
    if (cat.value) params.set("category", cat.value);
    const data = await api(`/api/products?${params}`);
    results.replaceChildren();
    if (!data.items.length) { results.textContent = T.noResult; return; }
    data.items.forEach((p) => {
      const row = document.createElement("div");
      row.className = "row between";
      row.innerHTML = `<span><span class="swatch"></span> <strong></strong> <span class="muted"></span></span><button type="button" class="btn small secondary"></button>`;
      row.querySelector(".swatch").style.background = p.color_hex || "#eee";
      row.querySelector("strong").textContent = p.name;
      row.querySelector(".muted").textContent = `${p.category.name} · ${p.price} DT${p.width_cm ? ` · ${p.width_cm}×${p.depth_cm} cm` : ""}`;
      const add = row.querySelector("button");
      add.textContent = T.add;
      add.addEventListener("click", () => addProduct(p));
      results.append(row);
    });
  }
  function addProduct(p) {
    const existing = tbody.querySelector(`tr[data-product-id="${p.id}"]`);
    if (existing) { const q = existing.querySelector("[data-qty]"); q.value = Number(q.value) + 1; refreshTotals(); return; }
    const tr = document.createElement("tr");
    tr.dataset.productId = p.id; tr.dataset.price = p.price;
    tr.innerHTML = `<td><a target="_blank"></a><div class="small muted"></div></td><td class="num"></td>
      <td class="num"><input type="number" min="1" max="99" value="1" data-qty style="width:70px"></td>
      <td><input type="text" data-comment maxlength="500"></td><td class="num" data-subtotal></td>
      <td><button type="button" class="btn ghost small" data-remove>✕</button></td>`;
    tr.querySelector("a").href = `/catalogue/${p.id}/`; tr.querySelector("a").textContent = p.name;
    tr.querySelector(".small").textContent = p.category.name;
    tr.children[1].textContent = `${p.price} DT`;
    tbody.append(tr);
    bindRow(tr);
    refreshTotals();
  }
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => runSearch().catch((e) => flash(e.message)), 300); });
  cat.addEventListener("change", () => runSearch().catch((e) => flash(e.message)));
})();
