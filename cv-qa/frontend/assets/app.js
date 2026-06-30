const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  });
  children.forEach((c) => node.appendChild(c));
  return node;
}

async function api(path, opts = {}) {
  const res = await fetch(`/api${path}`, {
    ...opts,
    headers: { ...(opts.headers || {}) },
  });
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const detail = (data && data.detail) ? data.detail : (typeof data === "string" ? data : "Request failed");
    throw new Error(detail);
  }
  return data;
}

function addMessage(role, body, citations = []) {
  const messages = $("messages");
  const msg = el("div", { class: `msg ${role}` }, [
    el("div", { class: "msgHeader", text: role === "user" ? "You" : "Assistant" }),
    el("div", { class: "msgBody", text: body }),
  ]);

  if (citations && citations.length) {
    const cites = el("div", { class: "citations" });
    citations.forEach((c, i) => {
      const head = `${i + 1}. ${c.filename}${c.page ? ` (page ${c.page})` : ""}`;
      const meta = c.score != null ? `Relevance score: ${c.score}` : "";
      cites.appendChild(
        el("div", { class: "cite" }, [
          el("div", { class: "citeHead", text: head }),
          meta ? el("div", { class: "docMeta", text: meta }) : el("div", { class: "docMeta", text: "" }),
          el("div", { class: "citeSnippet", text: c.snippet }),
        ])
      );
    });

    // Sources are optional by default
    const details = el("details", { class: "sources" }, [
      el("summary", { text: "Show sources (citations)" }),
      cites,
    ]);
    msg.appendChild(details);
  }

  messages.appendChild(msg);
  messages.scrollTop = messages.scrollHeight;
}

async function refreshDocuments() {
  const docs = await api("/documents");
  const list = $("docList");
  list.innerHTML = "";
  if (!docs.length) {
    list.appendChild(el("div", { class: "docMeta", text: "No documents ingested yet." }));
    return;
  }
  docs.forEach((d) => {
    list.appendChild(
      el("div", { class: "docItem" }, [
        el("div", {}, [
          el("div", { text: d.filename }),
          el("div", { class: "docMeta", text: `${d.num_chunks} chunks • ${d.created_at}` }),
        ]),
        el("div", { class: "docMeta", text: d.doc_id }),
      ])
    );
  });
}

async function refreshSyncStatus() {
  const s = await api("/sync/status");
  $("syncStatus").textContent = `Folder: ${s.sync_folder}\nLast sync: ${s.last_sync_at ?? "-"}\nLast error: ${s.last_error ?? "-"}`;
}

async function ingestSelected() {
  const files = $("fileInput").files;
  if (!files || !files.length) return;
  $("ingestStatus").textContent = "Ingesting...";
  const fd = new FormData();
  Array.from(files).forEach((f) => fd.append("files", f));
  try {
    const res = await api("/ingest", { method: "POST", body: fd });
    $("ingestStatus").textContent = `Ingested ${res.ingested.length} file(s).`;
    await refreshDocuments();
  } catch (e) {
    $("ingestStatus").textContent = `Error: ${e.message}`;
  }
}

async function ask() {
  const q = $("queryInput").value.trim();
  if (!q) return;
  $("queryInput").value = "";
  addMessage("user", q);
  const includeGlobal = $("globalToggle").checked;
  try {
    const res = await api("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: q,
        include_global_knowledge: includeGlobal,
        top_k: 6,
        model: "llama3",
      }),
    });
    addMessage("assistant", res.answer, res.citations || []);
  } catch (e) {
    addMessage("assistant", `Error: ${e.message}`);
  }
}

async function saveSync() {
  const folder = $("syncFolder").value.trim();
  if (!folder) return;
  const fd = new FormData();
  fd.append("sync_folder", folder);
  const s = await api("/sync/configure", { method: "POST", body: fd });
  $("syncStatus").textContent = `Folder: ${s.sync_folder}\nLast sync: ${s.last_sync_at ?? "-"}\nLast error: ${s.last_error ?? "-"}`;
}

async function syncNow() {
  const s = await api("/sync/now", { method: "POST" });
  $("syncStatus").textContent = `Folder: ${s.sync_folder}\nLast sync: ${s.last_sync_at ?? "-"}\nLast error: ${s.last_error ?? "-"}`;
}

window.addEventListener("DOMContentLoaded", async () => {
  $("ingestBtn").addEventListener("click", ingestSelected);
  $("askBtn").addEventListener("click", ask);
  $("clearBtn").addEventListener("click", () => {
    $("messages").innerHTML = "";
    $("queryInput").value = "";
    $("queryInput").focus();
  });
  $("queryInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") ask();
  });
  $("saveSyncBtn").addEventListener("click", saveSync);
  $("syncNowBtn").addEventListener("click", syncNow);

  try { await refreshDocuments(); } catch {}
  try { await refreshSyncStatus(); } catch {}
});

