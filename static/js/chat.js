/* Chat de l'agent conseiller : historique, envoi (avec photo), correction d'un message, note. */
"use strict";
(() => {
  const root = document.getElementById("chat");
  const msgs = root.querySelector("[data-msgs]");
  const form = root.querySelector("[data-send]");
  const history = root.querySelector("[data-history]");
  const welcome = msgs.innerHTML;
  const visitor = root.dataset.visitor === "1";
  let convId = root.dataset.conversationId || sessionStorage.getItem("smartdeco.conv") || null;
  if (!visitor) sessionStorage.removeItem("smartdeco.conv");
  if (!root.dataset.conversationId && !visitor) convId = null;

  /** Rendu sûr : texte échappé, liens markdown [texte](https://…) conservés (citations de produits vérifiées). */
  function richText(el, text) {
    const re = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
    let last = 0, m;
    while ((m = re.exec(text))) {
      el.append(document.createTextNode(text.slice(last, m.index)));
      const a = document.createElement("a");
      a.href = m[2]; a.textContent = m[1]; a.target = "_blank"; a.rel = "noopener noreferrer";
      el.append(a);
      last = re.lastIndex;
    }
    el.append(document.createTextNode(text.slice(last)));
  }

  function addMessage(m) {
    const div = document.createElement("div");
    div.className = `msg ${m.role === "CLIENT" ? "client" : "agent"}`;
    div.dataset.id = m.id || "";
    richText(div, m.content);
    if (m.role === "CLIENT" && m.id) {
      const edit = document.createElement("button");
      edit.type = "button"; edit.className = "edit"; edit.textContent = T.correct;
      edit.addEventListener("click", () => correct(m));
      div.append(edit);
    }
    msgs.append(div);
    msgs.scrollTop = msgs.scrollHeight;
    return div;
  }

  function setMeta(data) {
    const link = root.querySelector("[data-project-link]");
    if ("project_id" in data) {
      link.hidden = !data.project_id;
      if (data.project_id) { link.href = `/projets/${data.project_id}/`; link.textContent = `${T.projectCreated} → ${T.open}`; }
    }
    const q = root.querySelector("[data-questions]");
    if (q && data.questions_asked !== undefined && !visitor) q.textContent = `(${data.questions_asked}/3)`;
    if ("rating" in data) root.querySelectorAll("[data-star]").forEach((s) => s.classList.toggle("on", !!data.rating && Number(s.dataset.star) <= data.rating));
  }

  async function loadHistory() {
    if (!history) return;
    const { items } = await api("/api/agent/conversations");
    history.replaceChildren();
    items.forEach((c) => {
      const a = document.createElement("a");
      a.href = `?conversation=${c.id}`;
      a.className = String(c.id) === String(convId) ? "active" : "";
      a.dataset.testid = "conversation";
      const title = document.createElement("div"); title.textContent = c.title;
      const meta = document.createElement("div"); meta.className = "small muted";
      meta.textContent = `${new Date(c.created_at).toLocaleDateString()} · ${c.message_count} ${T.messages}${c.project ? " · " + c.project.name : ""}${c.rating ? " · " + "★".repeat(c.rating) : ""}`;
      a.append(title, meta);
      a.addEventListener("click", (e) => { e.preventDefault(); open(c.id); });
      history.append(a);
    });
  }

  async function open(id) {
    const data = await api(`/api/agent/conversations/${id}`);
    convId = id;
    if (visitor) sessionStorage.setItem("smartdeco.conv", id);
    msgs.innerHTML = welcome;
    data.messages.forEach(addMessage);
    setMeta(data);
    history?.querySelectorAll("a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `?conversation=${id}`));
    history && window.history.replaceState(null, "", `?conversation=${id}`);
  }

  async function ensureConversation() {
    if (convId) return convId;
    const body = root.dataset.projectId ? { project_id: Number(root.dataset.projectId) } : {};
    const c = await api("/api/agent/conversations", { method: "POST", json: body });
    convId = c.id;
    if (visitor) sessionStorage.setItem("smartdeco.conv", c.id);
    return convId;
  }

  function thinking() {
    const d = document.createElement("div");
    d.className = "msg agent typing"; d.textContent = T.thinking;
    msgs.append(d); msgs.scrollTop = msgs.scrollHeight;
    return d;
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const content = form.content.value.trim();
    const file = form.photo?.files[0];
    if (!content && !file) return;
    const btn = form.querySelector("[type=submit]");
    btn.disabled = true;
    const shown = addMessage({ role: "CLIENT", content: content + (file ? `\n[${T.photo}]` : "") });
    form.content.value = "";
    const wait = thinking();
    try {
      const id = await ensureConversation();
      const fd = new FormData();
      fd.append("content", content);
      if (file) fd.append("photo", file);
      const res = await api(`/api/agent/conversations/${id}/messages`, { method: "POST", form: fd });
      wait.remove();
      if (form.photo) { form.photo.value = ""; root.querySelector("[data-photo-name]").hidden = true; }
      // Le message affiché reçoit son identifiant (pour la correction) en rechargeant la conversation.
      shown.remove();
      await open(id);
      setMeta({ project_id: res.project_id, questions_asked: res.state.questions_asked });
      loadHistory().catch(() => {});
    } catch (err) {
      wait.remove();
      flash(err.message);
    } finally {
      btn.disabled = false;
      form.content.focus();
    }
  });
  form.content.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
  form.photo?.addEventListener("change", () => {
    const n = root.querySelector("[data-photo-name]");
    n.hidden = !form.photo.files[0];
    n.textContent = form.photo.files[0] ? `📷 ${form.photo.files[0].name}` : "";
  });

  async function correct(m) {
    const text = prompt(T.correctPrompt, m.content.replace(/\n\[Photo jointe[^\]]*\]$/, ""));
    if (!text || !text.trim()) return;
    const wait = thinking();
    try {
      await api(`/api/agent/conversations/${convId}/messages/${m.id}/correct`, { method: "POST", json: { content: text.trim() } });
      wait.remove();
      await open(convId);
    } catch (err) { wait.remove(); flash(err.message); }
  }

  root.querySelector("[data-new]").addEventListener("click", () => {
    convId = null;
    sessionStorage.removeItem("smartdeco.conv");
    msgs.innerHTML = welcome;
    setMeta({ project_id: null, rating: null });
    history?.querySelectorAll("a").forEach((a) => a.classList.remove("active"));
    if (history) window.history.replaceState(null, "", location.pathname + (root.dataset.projectId ? `?projet=${root.dataset.projectId}` : ""));
    form.content.focus();
  });

  root.querySelectorAll("[data-star]").forEach((s) => s.addEventListener("click", async () => {
    if (!convId) return;
    try {
      const r = await api(`/api/agent/conversations/${convId}/rating`, { method: "POST", json: { rating: Number(s.dataset.star) } });
      setMeta({ rating: r.rating });
      flash(T.thanks, "success");
      loadHistory().catch(() => {});
    } catch (err) { flash(err.message); }
  }));

  loadHistory().catch(() => {});
  if (convId) open(convId).catch(() => { convId = null; sessionStorage.removeItem("smartdeco.conv"); });
})();
