const state = {
  user: null,
  authMeta: null,
  issues: [],
  filterStatus: "all",
  currentIssueId: null,
  issueData: null, // { issue, validation, puzzles_count, generated_at, output_dir, pdf_ready }
  activeTab: "meta",
  selectedTheme: 1,
  selectedList: 1,
  expandedTheme: 1,
  sidebarOnlyPending: false,
  editingThemes: new Set(),
  openThemeMenu: null,
  epigraphCtx: { themeIndex: 1, seed: 0 },
  secretCtx: {
    themeIndex: 1,
    listIndex: 1,
    filterTheme: "all",
    onlyAssigned: false,
    previewData: null,
    previewSolution: false,
  },
  promptContext: null, // { type: 'large' | 'small', themeIndex }
  viewerAsset: "cover-main",
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 3200);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    let detail = `Error ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || detail;
    } catch {}
    throw new Error(detail);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res.text();
}

function escapeHtml(str = "") {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function statusLabel(s) {
  const map = {
    borrador: "Borrador",
    curacion: "Curación",
    visto_bueno: "Visto bueno",
    en_formacion: "En formación",
    publicado: "Publicado",
    archivado: "Archivado",
    pendiente: "Pendiente",
    revision: "Revisión",
    aprobada: "Aprobada",
  };
  return map[s] || s;
}

function normalizeGridWord(w) {
  return w
    .trim()
    .replaceAll(/[áàäâÁÀÄÂ]/g, "A")
    .replaceAll(/[éèëêÉÈËÊ]/g, "E")
    .replaceAll(/[íìïîÍÌÏÎ]/g, "I")
    .replaceAll(/[óòöôÓÒÖÔ]/g, "O")
    .replaceAll(/[úùüûÚÙÜÛ]/g, "U")
    .toUpperCase();
}

/* ==================== CATÁLOGO ==================== */

async function loadCatalog() {
  state.issues = await api("/api/issues");
  renderCatalog();
}

function renderCatalog() {
  const grid = $("#issues-grid");
  const filtered =
    state.filterStatus === "all"
      ? state.issues
      : state.issues.filter((i) => i.status === state.filterStatus);

  if (!filtered.length) {
    grid.innerHTML = `<div class="card"><p class="muted">No hay números en esta vista. Crea el primero con <strong>+ Nuevo número</strong>.</p></div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((it) => {
      const pct = it.total_lists ? Math.round((it.approved_lists / it.total_lists) * 100) : 0;
      const links = [];
      if (it.links?.amazon)
        links.push(`<a class="link-chip" href="${escapeHtml(it.links.amazon)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Amazon ↗</a>`);
      if (it.links?.tiktok_shop)
        links.push(`<a class="link-chip" href="${escapeHtml(it.links.tiktok_shop)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">TikTok Shop ↗</a>`);
      if (it.links?.website)
        links.push(`<a class="link-chip" href="${escapeHtml(it.links.website)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Web ↗</a>`);
      if (it.links?.other)
        links.push(`<a class="link-chip" href="${escapeHtml(it.links.other)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Enlace ↗</a>`);

      const metaBits = [it.edition_date, it.price, it.isbn ? `ISBN ${it.isbn}` : ""]
        .filter(Boolean)
        .join(" · ");

      return `
        <article class="card issue-card" data-open-issue="${escapeHtml(it.id)}">
          <div class="issue-card-top">
            <div>
              <div class="issue-num">Número ${String(it.number).padStart(2, "0")}</div>
              <div class="issue-title">${escapeHtml(it.title)}</div>
              <p class="muted">${escapeHtml(it.subtitle || "")}</p>
            </div>
            <span class="status-badge status-${escapeHtml(it.status)}">${statusLabel(it.status)}</span>
          </div>
          ${metaBits ? `<div class="hint" style="margin:0">${escapeHtml(metaBits)}</div>` : ""}
          <div>
            <div class="actions-between" style="font-size:12px">
              <span>Visto bueno: <strong>${it.approved_lists}/${it.total_lists}</strong></span>
              <span class="muted">${it.pdf_ready ? "PDF A5 listo" : it.puzzles_generated ? "Sopas generadas" : `${it.curated_lists} curadas`}</span>
            </div>
            <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
          </div>
          ${links.length ? `<div class="links-row">${links.join("")}</div>` : ""}
        </article>
      `;
    })
    .join("");

  $$("[data-open-issue]").forEach((card) => {
    card.addEventListener("click", () => openIssue(card.dataset.openIssue));
  });
}

function showCatalogView() {
  state.currentIssueId = null;
  $("#view-auth").classList.add("hidden");
  $("#view-admin").classList.add("hidden");
  $("#view-catalog").classList.remove("hidden");
  $("#view-issue").classList.add("hidden");
  $("#btn-back-catalog").classList.add("hidden");
  $("#issue-tabs").classList.add("hidden");
  $("#header-title").textContent = "Glosario del mundo";
  $("#header-subtitle").textContent = "A5 · 15×15 · Affinity Publisher";
  loadCatalog();
}

/* ==================== AUTH Y PANEL ADMIN ==================== */

function roleLabel(r) {
  return { admin: "Admin", editor: "Editor", revisor: "Revisor" }[r] || r;
}

function applyRoleChrome() {
  const user = state.user;
  const isAdmin = user?.role === "admin";
  const canEdit = user?.role === "admin" || user?.role === "editor";
  const showLogout =
    Boolean(user) &&
    Boolean(
      state.authMeta?.auth_required ||
        state.authMeta?.has_session_cookie ||
        state.authMeta?.external_request ||
        user?.has_password
    );
  $("#btn-open-admin").classList.toggle("hidden", !isAdmin);
  $("#btn-new-issue").classList.toggle("hidden", !canEdit);
  $("#btn-reset-draft")?.classList.toggle("hidden", !canEdit);
  $("#btn-logout").classList.toggle("hidden", !showLogout);
  if (user) {
    $("#user-pill").textContent = `${user.name} · ${roleLabel(user.role)}`;
    $("#user-pill").classList.remove("hidden");
  } else {
    $("#user-pill").classList.add("hidden");
  }
}

async function openAdminView() {
  state.currentIssueId = null;
  $("#view-auth").classList.add("hidden");
  $("#view-catalog").classList.add("hidden");
  $("#view-issue").classList.add("hidden");
  $("#view-admin").classList.remove("hidden");
  $("#btn-back-catalog").classList.remove("hidden");
  $("#issue-tabs").classList.add("hidden");
  $("#header-title").textContent = "Equipo y acceso";
  $("#header-subtitle").textContent = "Administración";
  await refreshAdminData();
}

async function refreshAdminData() {
  const [data, edSettings] = await Promise.all([
    api("/api/admin/users"),
    api("/api/settings"),
  ]);
  $("#adm-contact-email").value = edSettings.contact_email || "";
  $("#adm-anecdote-cta").value = edSettings.anecdote_cta_text || "Comparte tus anécdotas a nuestro correo";
  $("#adm-cta-preview").textContent = `Vista previa: «${edSettings.formatted_anecdote_cta}»`;
  const sec = data.security;
  $("#adm-security-status").innerHTML = `
    <p style="margin:0 0 6px"><strong>Dominio público:</strong> <code>${escapeHtml(sec.public_url)}</code></p>
    <p style="margin:0 0 6px"><strong>Acceso externo:</strong> ${
      sec.cf_access_enabled
        ? `<span class="status-badge status-aprobada">Cloudflare Access JWT (${escapeHtml(sec.cf_team_domain)}) + invitaciones</span>`
        : `<span class="status-badge status-aprobada">Invitaciones privadas + sesiones firmadas (HTTPS Cloudflare Tunnel)</span>`
    }</p>
    <p style="margin:0"><strong>Modo local (127.0.0.1):</strong> ${
      sec.auth_required
        ? `<span class="status-badge status-aprobada">Exige contraseña también en local</span>`
        : `<span class="status-badge status-borrador">Acceso directo local libre (externo siempre protegido)</span>`
    }</p>
  `;

  $("#adm-users-list").innerHTML = data.users
    .map(
      (u) => `
      <div class="team-row">
        <div>
          <strong>${escapeHtml(u.name)}</strong> <span class="muted">(${escapeHtml(u.email)})</span>
          <div class="hint" style="margin:2px 0 0">Estado: ${u.status === "active" ? "Activo" : "Suspendido"}${u.last_login ? ` · Último acceso: ${escapeHtml(u.last_login)}` : ""}</div>
        </div>
        <div class="team-row-actions">
          <select class="adm-role-select" data-user-email="${escapeHtml(u.email)}">
            <option value="revisor" ${u.role === "revisor" ? "selected" : ""}>Revisor</option>
            <option value="editor" ${u.role === "editor" ? "selected" : ""}>Editor</option>
            <option value="admin" ${u.role === "admin" ? "selected" : ""}>Admin</option>
          </select>
          <button class="btn-subtle btn-sm adm-toggle-status" data-user-email="${escapeHtml(u.email)}" data-next-status="${u.status === "active" ? "suspended" : "active"}">
            ${u.status === "active" ? "Suspender" : "Reactivar"}
          </button>
        </div>
      </div>
    `
    )
    .join("");

  $("#adm-invites-list").innerHTML = data.invitations.length
    ? data.invitations
        .map(
          (inv) => `
          <div class="team-row">
            <div>
              <strong>${escapeHtml(inv.name || inv.email)}</strong> <span class="muted">(${escapeHtml(inv.email)})</span>
              <div class="hint" style="margin:2px 0 0">Rol: ${roleLabel(inv.role)} · Expira: ${escapeHtml(inv.expires_at)}</div>
            </div>
            <div class="team-row-actions">
              <button class="btn-subtle btn-sm adm-copy-invite" data-invite-url="${escapeHtml(inv.invite_url)}">Copiar enlace</button>
              <button class="btn-subtle btn-sm adm-revoke-invite" data-invite-token="${escapeHtml(inv.token)}">Revocar</button>
            </div>
          </div>
        `
        )
        .join("")
    : `<p class="muted">No hay invitaciones pendientes.</p>`;

  $$(".adm-role-select").forEach((sel) => {
    sel.addEventListener("change", async () => {
      try {
        await api(`/api/admin/users/${encodeURIComponent(sel.dataset.userEmail)}`, {
          method: "PATCH",
          body: JSON.stringify({ role: sel.value }),
        });
        toast("Rol actualizado");
        await refreshAdminData();
      } catch (err) {
        toast(err.message);
        await refreshAdminData();
      }
    });
  });

  $$(".adm-toggle-status").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api(`/api/admin/users/${encodeURIComponent(btn.dataset.userEmail)}`, {
          method: "PATCH",
          body: JSON.stringify({ status: btn.dataset.nextStatus }),
        });
        toast("Estado del colaborador actualizado");
        await refreshAdminData();
      } catch (err) {
        toast(err.message);
      }
    });
  });

  $$(".adm-copy-invite").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(btn.dataset.inviteUrl);
      toast("Enlace de invitación copiado");
    });
  });

  $$(".adm-revoke-invite").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/admin/invitations/${encodeURIComponent(btn.dataset.inviteToken)}`, {
        method: "DELETE",
      });
      toast("Invitación revocada");
      await refreshAdminData();
    });
  });
}

async function bootstrapApp() {
  const path = window.location.pathname;
  const inviteMatch = path.match(/^\/invite\/([^/]+)$/);

  if (inviteMatch) {
    const token = inviteMatch[1];
    $("#view-catalog").classList.add("hidden");
    $("#view-issue").classList.add("hidden");
    $("#view-admin").classList.add("hidden");
    $("#view-auth").classList.remove("hidden");
    $("#auth-card-login").classList.add("hidden");
    $("#btn-new-issue").classList.add("hidden");
    try {
      const inv = await api(`/api/auth/invite/${encodeURIComponent(token)}`);
      $("#auth-card-invite").classList.remove("hidden");
      $("#invite-summary").textContent = `Invitación para ${inv.email} con rol de ${roleLabel(inv.role)}.`;
      $("#invite-name").value = inv.name || "";
      $("#form-accept-invite").onsubmit = async (e) => {
        e.preventDefault();
        try {
          await api("/api/auth/accept-invite", {
            method: "POST",
            body: JSON.stringify({
              token,
              name: $("#invite-name").value.trim(),
              password: $("#invite-password").value,
            }),
          });
          window.history.replaceState({}, "", "/");
          await bootstrapApp();
          toast("Cuenta activada. ¡Bienvenido!");
        } catch (err) {
          toast(err.message);
        }
      };
    } catch (err) {
      $("#auth-card-login").classList.remove("hidden");
      toast(err.message);
    }
    return;
  }

  const me = await api("/api/auth/me");
  state.authMeta = me;
  state.user = me.user;
  applyRoleChrome();

  if (!me.authenticated) {
    $("#view-catalog").classList.add("hidden");
    $("#view-issue").classList.add("hidden");
    $("#view-admin").classList.add("hidden");
    $("#view-auth").classList.remove("hidden");
    $("#auth-card-invite").classList.add("hidden");
    $("#auth-card-login").classList.remove("hidden");
    $("#login-cf-hint").classList.toggle("hidden", !me.cf_access_enabled);
    return;
  }

  showCatalogView();
}

/* ==================== ESTUDIO DEL NÚMERO ==================== */

async function openIssue(issueId, keepTab = false) {
  state.currentIssueId = issueId;
  state.issueData = await api(`/api/issues/${issueId}`);
  const issue = state.issueData.issue;

  $("#view-catalog").classList.add("hidden");
  $("#view-issue").classList.remove("hidden");
  $("#btn-back-catalog").classList.remove("hidden");
  $("#issue-tabs").classList.remove("hidden");
  $("#header-title").textContent = `Nº ${String(issue.number).padStart(2, "0")} — ${issue.title}`;
  $("#header-subtitle").textContent = statusLabel(issue.status);

  renderMetaForm();
  renderThemesTab();
  renderListsTab();
  renderAnecdoteTab();
  renderExportTab();
  if (!keepTab) switchTab("meta");
}

function switchTab(tab) {
  state.activeTab = tab;
  $$("#issue-tabs .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  ["meta", "themes", "lists", "anecdote", "export"].forEach((t) => {
    $(`#tab-${t}`).classList.toggle("hidden", t !== tab);
  });
  if (tab === "export") loadSvgAsset(state.viewerAsset);
  if (tab === "anecdote") refreshAnecdotePreview();
}

const DIFFICULTY_INFO = {
  suave: "Suave (Baja): 0–2 falsos inicios de 3 letras, 0 de 4+ y 0 casi-palabras.",
  natural: "Natural (Media): 6–10 falsos inicios de 3 letras, 1–2 de 4+ y 1–2 casi-palabras.",
  atenta: "Atenta (Alta): ~18–25 falsos inicios de 3 letras, 6–10 de 4+ y 4–6 casi-palabras.",
  laberinto: "Laberinto (Experta): 30+ falsos inicios, 12–18 de 4+, 8–12 casi-palabras y alfabeto local.",
  progresiva: "Progresiva: Temas 1–2 Suave · Temas 3–5 Natural · Temas 6–7 Atenta · Tema 8 Laberinto.",
};

function updateDifficultyHint() {
  const val = $("#meta-difficulty")?.value || "natural";
  const el = $("#meta-difficulty-desc");
  if (el) el.textContent = DIFFICULTY_INFO[val] || "";
}

/* ---------- Ficha y ventas ---------- */
function renderMetaForm() {
  const i = state.issueData.issue;
  $("#meta-number").value = i.number;
  $("#meta-status").value = i.status;
  $("#meta-title").value = i.title || "";
  $("#meta-subtitle").value = i.subtitle || "";
  $("#meta-tagline").value = i.tagline || "";
  $("#meta-date").value = i.edition_date || "";
  $("#meta-price").value = i.price || "";
  $("#meta-isbn").value = i.isbn || "";
  $("#meta-sku").value = i.sku || "";
  $("#meta-notes").value = i.notes || "";
  $("#meta-link-amazon").value = i.links?.amazon || "";
  $("#meta-link-tiktok").value = i.links?.tiktok_shop || "";
  $("#meta-link-website").value = i.links?.website || "";
  $("#meta-link-other").value = i.links?.other || "";
  $("#meta-pagesize").value = i.specs?.page_size || "A5";
  $("#meta-difficulty").value = i.specs?.difficulty || "natural";
  updateDifficultyHint();
  $("#meta-bleed").value = i.specs?.bleed_mm ?? 3.0;
  $("#meta-safety").value = i.specs?.safety_margin_mm ?? 5.0;
  $("#meta-cropmarks").checked = i.specs?.include_crop_marks ?? true;
  $("#meta-overprint").checked = i.specs?.overprint_black_text ?? false;
  $("#meta-dotted").value = i.specs?.dotted_pages_count ?? 8;
  $("#meta-seed").value = i.specs?.seed ?? 1001;
  $("#meta-diagonals").checked = i.specs?.allow_diagonals ?? true;
  $("#meta-backwards").checked = i.specs?.allow_backwards ?? true;
}

async function saveMetaForm() {
  const i = state.issueData.issue;
  const payload = {
    number: Number($("#meta-number").value) || i.number,
    status: $("#meta-status").value,
    title: $("#meta-title").value.trim(),
    subtitle: $("#meta-subtitle").value.trim(),
    tagline: $("#meta-tagline").value.trim(),
    edition_date: $("#meta-date").value.trim(),
    price: $("#meta-price").value.trim(),
    isbn: $("#meta-isbn").value.trim(),
    sku: $("#meta-sku").value.trim(),
    notes: $("#meta-notes").value,
    links: {
      amazon: $("#meta-link-amazon").value.trim(),
      tiktok_shop: $("#meta-link-tiktok").value.trim(),
      website: $("#meta-link-website").value.trim(),
      other: $("#meta-link-other").value.trim(),
    },
    specs: {
      ...i.specs,
      page_size: $("#meta-pagesize").value,
      page_width_mm: $("#meta-pagesize").value === "MEDIA_CARTA" ? 139.7 : 148.0,
      page_height_mm: $("#meta-pagesize").value === "MEDIA_CARTA" ? 215.9 : 210.0,
      difficulty: $("#meta-difficulty").value || "natural",
      bleed_mm: Number($("#meta-bleed").value) || 3.0,
      safety_margin_mm: Number($("#meta-safety").value) || 5.0,
      include_crop_marks: $("#meta-cropmarks").checked,
      overprint_black_text: $("#meta-overprint").checked,
      dotted_pages_count: Number($("#meta-dotted").value) || 0,
      seed: Number($("#meta-seed").value) || 1001,
      allow_diagonals: $("#meta-diagonals").checked,
      allow_backwards: $("#meta-backwards").checked,
    },
  };
  await api(`/api/issues/${state.currentIssueId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  toast("Ficha del número guardada");
  await openIssue(state.currentIssueId, true);
}

/* ---------- 1. Temas ---------- */
function renderThemesTab() {
  const issue = state.issueData.issue;
  const canEdit = state.user?.role === "admin" || state.user?.role === "editor";
  const container = $("#themes-list");
  container.innerHTML = issue.themes
    .map((t) => {
      const approved = t.lists.filter((l) => l.status === "aprobada").length;
      const curated = t.lists.filter((l) => l.words.length >= issue.specs.words_per_puzzle).length;
      const isEditing = state.editingThemes.has(t.index);
      const isMenuOpen = state.openThemeMenu === t.index;

      if (isEditing) {
        return `
          <article class="card theme-card" data-theme-card="${t.index}">
            <div class="theme-card-head">
              <span class="theme-badge">Tema ${String(t.index).padStart(2, "0")} · Editando</span>
              <button class="btn-subtle btn-sm" data-cancel-edit-theme="${t.index}">Cancelar</button>
            </div>
            <div>
              <label>Título del tema (máx. 32 caracteres para 1 línea)
                <input type="text" data-theme-field="title" maxlength="48" value="${escapeHtml(t.title)}" />
              </label>
              <label>Intención sensorial (referencia «Glosario del mundo»)
                <textarea rows="3" data-theme-field="sensory_brief" placeholder="Sonidos, olores, texturas y gestos cotidianos...">${escapeHtml(t.sensory_brief)}</textarea>
              </label>
              <label>Epígrafe literario para la portada de sección
                <textarea rows="3" data-theme-field="epigraph" placeholder="Breve frase ensayística o poética...">${escapeHtml(t.epigraph)}</textarea>
              </label>
              <label>Autor / obra del epígrafe (opcional; déjalo vacío si es original)
                <input type="text" data-theme-field="epigraph_author" value="${escapeHtml(t.epigraph_author || "")}" placeholder="Ej. Antonio Machado · Campos de Castilla" />
              </label>
            </div>
            <div class="theme-card-footer">
              <button class="btn-subtle btn-sm" data-open-epigraphs="${t.index}">Explorar 6 epígrafes</button>
              <div style="display:flex; gap:6px">
                <button class="btn-subtle btn-sm" data-cancel-edit-theme="${t.index}">Cancelar</button>
                <button class="btn-primary btn-sm" data-save-theme="${t.index}">Guardar</button>
              </div>
            </div>
          </article>
        `;
      }

      const menuHtml = canEdit
        ? `
          <div class="popover-wrap">
            <button class="btn-icon-more ${isMenuOpen ? "open" : ""}" data-toggle-theme-menu="${t.index}" aria-label="Acciones del tema" data-tip="Acciones del tema (editar, epígrafes, curación)">⋯</button>
            ${
              isMenuOpen
                ? `<div class="popover-menu" role="menu">
                    <button class="popover-item" data-open-epigraphs="${t.index}">Explorar epígrafes (6 opciones)</button>
                    <button class="popover-item" data-edit-theme="${t.index}">Editar tema</button>
                    <div class="popover-sep"></div>
                    <button class="popover-item" data-run-agy="${t.index}">Curar listas con agy CLI</button>
                    <button class="popover-item" data-open-large-prompt="${t.index}">Prompt / JSON (manual)</button>
                  </div>`
                : ""
            }
          </div>
        `
        : "";

      const authorLine = t.epigraph_author
        ? `<p class="theme-read-author">— ${escapeHtml(t.epigraph_author)}</p>`
        : "";

      return `
        <article class="card theme-card" data-theme-card="${t.index}">
          <div class="stack" style="gap:10px">
            <div class="theme-card-head">
              <span class="theme-badge">Tema ${String(t.index).padStart(2, "0")} · ${approved}/10 aprobadas</span>
              ${menuHtml}
            </div>
            <h3 class="theme-read-title">${escapeHtml(t.title)}</h3>
            <div class="theme-field-block">
              <span class="theme-field-label">Intención sensorial</span>
              <p class="theme-read-brief">${escapeHtml(t.sensory_brief || "Sin descripción sensorial todavía.")}</p>
            </div>
            <div class="theme-field-block">
              <span class="theme-field-label">Epígrafe (portada de sección)</span>
              <blockquote class="theme-read-epigraph">${escapeHtml(t.epigraph || "Sin epígrafe asignado todavía.")}</blockquote>
              ${authorLine}
            </div>
          </div>
          <div class="theme-card-footer">
            <span class="muted" style="font-size:12px">${curated}/10 listas curadas</span>
            <button class="btn-subtle btn-sm" data-goto-theme-lists="${t.index}" data-tip="Abrir las 10 listas de este tema en la pestaña de visto bueno">Ver listas →</button>
          </div>
        </article>
      `;
    })
    .join("");

  $$("[data-toggle-theme-menu]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const idx = Number(btn.dataset.toggleThemeMenu);
      state.openThemeMenu = state.openThemeMenu === idx ? null : idx;
      renderThemesTab();
    });
  });

  $$("[data-edit-theme]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.openThemeMenu = null;
      state.editingThemes.add(Number(btn.dataset.editTheme));
      renderThemesTab();
    });
  });

  $$("[data-cancel-edit-theme]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.editingThemes.delete(Number(btn.dataset.cancelEditTheme));
      renderThemesTab();
    });
  });

  $$("[data-open-epigraphs]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.openThemeMenu = null;
      openEpigraphModal(Number(btn.dataset.openEpigraphs));
    });
  });

  $$("[data-goto-theme-lists]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedTheme = Number(btn.dataset.gotoThemeLists);
      state.expandedTheme = state.selectedTheme;
      state.selectedList = 1;
      $("#list-live-preview").classList.add("hidden");
      switchTab("lists");
      renderListsTab();
    });
  });

  $$("[data-save-theme]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.saveTheme);
      const card = $(`[data-theme-card="${idx}"]`);
      const body = {
        title: card.querySelector('[data-theme-field="title"]').value.trim(),
        sensory_brief: card.querySelector('[data-theme-field="sensory_brief"]').value.trim(),
        epigraph: card.querySelector('[data-theme-field="epigraph"]').value.trim(),
        epigraph_author: card.querySelector('[data-theme-field="epigraph_author"]').value.trim(),
      };
      await api(`/api/issues/${state.currentIssueId}/themes/${idx}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      state.editingThemes.delete(idx);
      toast(`Tema ${String(idx).padStart(2, "0")} guardado`);
      await openIssue(state.currentIssueId, true);
    });
  });

  $$("[data-open-large-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.openThemeMenu = null;
      openLargePromptModal(Number(btn.dataset.openLargePrompt));
    });
  });

  $$("[data-run-agy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.runAgy);
      state.openThemeMenu = null;
      renderThemesTab();
      toast(`Curando Tema ${String(idx).padStart(2, "0")} con agy CLI...`);
      try {
        const r = await api(`/api/issues/${state.currentIssueId}/run/large-agy/${idx}`, {
          method: "POST",
        });
        toast(`Tema ${String(idx).padStart(2, "0")}: ${r.updated_lists} listas curadas vía agy CLI`);
        await openIssue(state.currentIssueId, true);
      } catch (err) {
        toast(err.message);
      }
    });
  });
}

async function openEpigraphModal(themeIndex, seed = 0) {
  state.epigraphCtx = { themeIndex, seed };
  const theme = state.issueData.issue.themes.find((t) => t.index === themeIndex);
  $("#epigraph-modal-title").textContent = `Epígrafes · Tema ${String(themeIndex).padStart(2, "0")}: ${theme?.title || ""}`;
  $("#epigraph-options-grid").innerHTML = `<p class="muted">Buscando citas y redactando propuestas...</p>`;
  if (!$("#modal-epigraphs").open) $("#modal-epigraphs").showModal();
  await loadEpigraphOptions();
}

async function loadEpigraphOptions() {
  const { themeIndex, seed } = state.epigraphCtx;
  const includeWq = $("#chk-epigraph-wikiquote").checked;
  const data = await api(
    `/api/issues/${state.currentIssueId}/themes/${themeIndex}/epigraph-options?seed=${seed}&include_wikiquote=${includeWq}`
  );
  renderEpigraphOptions(data.options || []);
}

function renderEpigraphOptions(options) {
  const grid = $("#epigraph-options-grid");
  grid.innerHTML = options
    .map((opt, idx) => {
      const isLit = opt.kind === "literary";
      const badgeCls =
        opt.rights?.includes("✓") ? "status-aprobada" : "status-revision";
      const headerLabel = isLit
        ? `Cita literaria`
        : opt.style_label || "Original";
      const authorLine = isLit
        ? `<div class="epigraph-option-meta"><strong>${escapeHtml(opt.author)}</strong>${opt.work ? ` · ${escapeHtml(opt.work)}` : ""}${opt.year ? ` (${escapeHtml(opt.year)})` : ""}</div>`
        : `<div class="epigraph-option-meta">Redacción editorial para «Glosario del mundo»</div>`;

      return `
        <article class="epigraph-option-card">
          <div class="stack" style="gap:8px">
            <div class="epigraph-option-head">
              <span class="theme-badge">${escapeHtml(headerLabel)}</span>
              <span class="status-badge ${badgeCls}">${escapeHtml(opt.rights || "")}</span>
            </div>
            <blockquote class="epigraph-option-text">«${escapeHtml(opt.text)}»</blockquote>
            ${authorLine}
          </div>
          <div class="actions-end">
            <button type="button" class="btn-subtle btn-sm" data-choose-epigraph="${idx}">Usar este epígrafe</button>
          </div>
        </article>
      `;
    })
    .join("");

  $$("[data-choose-epigraph]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const opt = options[Number(btn.dataset.chooseEpigraph)];
      const { themeIndex } = state.epigraphCtx;
      const authorStr = opt.author
        ? opt.work && opt.work !== "Wikiquote en español"
          ? `${opt.author} · ${opt.work}`
          : opt.author
        : "";
      await api(`/api/issues/${state.currentIssueId}/themes/${themeIndex}`, {
        method: "PATCH",
        body: JSON.stringify({
          epigraph: opt.text,
          epigraph_author: authorStr,
        }),
      });
      $("#modal-epigraphs").close();
      state.editingThemes.delete(themeIndex);
      toast(`Epígrafe actualizado en Tema ${String(themeIndex).padStart(2, "0")}`);
      await openIssue(state.currentIssueId, true);
    });
  });
}

/* ---------- 2. Listas y visto bueno ---------- */
function renderListsTab() {
  const { issue, validation } = state.issueData;
  const pct = validation.total_lists
    ? Math.round((validation.approved_lists / validation.total_lists) * 100)
    : 0;
  $("#approval-summary").textContent = `${validation.approved_lists} / ${validation.total_lists} aprobadas`;
  $("#validation-summary").textContent = ` · ${validation.ready_lists} válidas · ${validation.errors_count} errores · ${validation.warnings_count} avisos`;
  $("#approval-bar").style.width = `${pct}%`;

  const secretCount = countIssueSecretWords(issue);
  const btnSecret = $("#btn-open-secret-words");
  if (btnSecret) {
    btnSecret.textContent = secretCount > 0 ? `✦ Palabras secretas (${secretCount})` : "✦ Palabras secretas";
  }

  const sidebar = $("#lists-sidebar");
  const filterHtml = `
    <div class="sidebar-filter-row">
      <span>Temas (8)</span>
      <label class="inline-check" style="font-size:11.5px; color:var(--ink-secondary)">
        <input id="chk-sidebar-pending" type="checkbox" ${state.sidebarOnlyPending ? "checked" : ""} />
        Solo pendientes
      </label>
    </div>
  `;

  const groupsHtml = issue.themes
    .map((t) => {
      const appCount = t.lists.filter((l) => l.status === "aprobada").length;
      const isExpanded = state.expandedTheme === t.index;
      const completeCls = appCount === t.lists.length && t.lists.length > 0 ? "complete" : "";
      const visibleLists = state.sidebarOnlyPending
        ? t.lists.filter((l) => l.status !== "aprobada")
        : t.lists;

      const items = isExpanded
        ? `<div class="sidebar-group-items">
            ${
              visibleLists.length
                ? visibleLists
                    .map((wl) => {
                      const active =
                        t.index === state.selectedTheme && wl.index === state.selectedList;
                      const globalNum =
                        (t.index - 1) * issue.specs.puzzles_per_theme + wl.index;
                      const hasSecret = Boolean(wl.secret_word && wl.secret_word.trim());
                      return `
                        <button class="sidebar-item ${active ? "active" : ""}" data-select-list="${t.index}:${wl.index}" title="${escapeHtml(wl.title || `Lista ${wl.index}`)}${hasSecret ? ` · Secreta: ${wl.secret_word}` : ""}">
                          <span class="sidebar-item-label">${String(globalNum).padStart(2, "0")}. ${escapeHtml(wl.title || `Lista ${wl.index}`)}</span>
                          <span style="display:inline-flex; align-items:center">
                            ${hasSecret ? `<span class="secret-star" title="Palabra secreta: ${escapeHtml(wl.secret_word)}">✦</span>` : ""}
                            <span class="dot-status dot-${wl.status}" title="${statusLabel(wl.status)}"></span>
                          </span>
                        </button>
                      `;
                    })
                    .join("")
                : `<div class="hint" style="margin:4px 8px">Todas aprobadas ✓</div>`
            }
          </div>`
        : "";

      return `
        <div class="sidebar-group">
          <button class="sidebar-group-toggle ${isExpanded ? "expanded" : ""}" data-toggle-theme="${t.index}" title="${escapeHtml(t.title)}">
            <span class="sidebar-group-left">
              <span class="sidebar-chevron">▸</span>
              <span class="sidebar-group-name">${String(t.index).padStart(2, "0")}. ${escapeHtml(t.title)}</span>
            </span>
            <span class="sidebar-count-pill ${completeCls}">${appCount}/${t.lists.length}</span>
          </button>
          ${items}
        </div>
      `;
    })
    .join("");

  sidebar.innerHTML = filterHtml + groupsHtml;

  $("#chk-sidebar-pending").addEventListener("change", (e) => {
    state.sidebarOnlyPending = e.target.checked;
    renderListsTab();
  });

  $$("[data-toggle-theme]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tIdx = Number(btn.dataset.toggleTheme);
      if (state.expandedTheme === tIdx) {
        state.expandedTheme = null;
      } else {
        state.expandedTheme = tIdx;
        if (state.selectedTheme !== tIdx) {
          state.selectedTheme = tIdx;
          state.selectedList = 1;
          $("#list-live-preview").classList.add("hidden");
        }
      }
      renderListsTab();
    });
  });

  $$("[data-select-list]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [tIdx, lIdx] = btn.dataset.selectList.split(":").map(Number);
      state.selectedTheme = tIdx;
      state.expandedTheme = tIdx;
      state.selectedList = lIdx;
      $("#list-live-preview").classList.add("hidden");
      renderListsTab();
    });
  });

  renderSelectedListEditor();
}

function renderSelectedListEditor() {
  const { issue, validation } = state.issueData;
  const theme = issue.themes.find((t) => t.index === state.selectedTheme);
  const wl = theme?.lists.find((l) => l.index === state.selectedList);
  if (!theme || !wl) return;

  const globalNum = (theme.index - 1) * issue.specs.puzzles_per_theme + wl.index;
  const alerts = validation.alerts.filter(
    (a) => a.theme_index === theme.index && a.list_index === wl.index
  );

  const hasSecret = Boolean(wl.secret_word && wl.secret_word.trim());
  const secretGrid = hasSecret ? normalizeGridWord(wl.secret_word) : "";
  const editor = $("#list-editor");
  editor.innerHTML = `
    <div class="actions-between" style="margin-bottom:12px; flex-wrap:wrap">
      <div>
        <div class="issue-num">Sopa Nº ${String(globalNum).padStart(2, "0")} · Tema ${String(theme.index).padStart(2, "0")}: ${escapeHtml(theme.title)}</div>
        <h2 style="margin:2px 0 0">${escapeHtml(wl.title || "Sin título")}</h2>
      </div>
      <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap">
        <button type="button" id="btn-edit-wl-secret" class="secret-pill ${hasSecret ? "active" : ""}" data-tip="${hasSecret ? "Editar o quitar la palabra secreta oculta en esta sopa" : "Agregar una palabra secreta oculta en esta sopa (no aparece en lista ni respuestas)"}">
          ${hasSecret ? `✦ Secreta: ${escapeHtml(secretGrid)}` : "✦ Palabra secreta"}
        </button>
        <span class="status-badge status-${wl.status}">${statusLabel(wl.status)}</span>
      </div>
    </div>

    <div class="form-row two-col">
      <label>Título de la sopa
        <input id="wl-title" type="text" value="${escapeHtml(wl.title)}" />
      </label>
      <label>Micro-subtítulo sensorial (opcional)
        <input id="wl-subtitle" type="text" value="${escapeHtml(wl.subtitle)}" placeholder="Ej. Lo que huele antes de amanecer" />
      </label>
    </div>

    <label>Glosario (20 palabras, una por línea: 1–15 principales, 16–20 reserva para el motor 15×15)
      <textarea id="wl-words" rows="10" class="mono" placeholder="Escribe 20 palabras en español (con tildes y ñ)...">${escapeHtml(wl.words.join("\n"))}</textarea>
    </label>

    <div id="wl-chips" class="word-chips-grid"></div>

    ${
      alerts.length
        ? `<div class="alert-list">${alerts
            .map((a) => `<div class="alert-item alert-${a.level}">${escapeHtml(a.message)}</div>`)
            .join("")}</div>`
        : ""
    }

    <div class="form-row two-col" style="margin-top:12px">
      <label>Estado de visto bueno
        <select id="wl-status">
          <option value="pendiente" ${wl.status === "pendiente" ? "selected" : ""}>Pendiente</option>
          <option value="borrador" ${wl.status === "borrador" ? "selected" : ""}>Borrador</option>
          <option value="revision" ${wl.status === "revision" ? "selected" : ""}>Requiere revisión</option>
          <option value="aprobada" ${wl.status === "aprobada" ? "selected" : ""}>Aprobada ✓</option>
        </select>
      </label>
      <label>Nota del editor
        <input id="wl-note" type="text" value="${escapeHtml(wl.reviewer_note)}" placeholder="Ej. Cambiar una palabra por otra más sonora" />
      </label>
    </div>

    <div class="actions-between" style="margin-top:10px; flex-wrap:wrap">
      <div style="display:flex; gap:8px">
        <button id="btn-preview-wl" class="btn-subtle" data-tip="Genera una vista previa instantánea de esta sopa 15×15 seleccionando 15 de tus 20 palabras">Previsualizar sopa 15×15</button>
        <button id="btn-save-wl" class="btn-subtle" data-tip="Guarda tus cambios y valida longitud, Ñ y duplicados sin cambiar de lista">Guardar lista</button>
      </div>
      <div style="display:flex; gap:8px">
        <button id="btn-approve-next" class="btn-mint" data-tip="Marca esta lista como aprobada y avanza automáticamente a la siguiente">Aprobar y siguiente →</button>
      </div>
    </div>
  `;

  const updateChips = () => {
    const raw = $("#wl-words").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    $("#wl-chips").innerHTML = raw
      .map((w, idx) => {
        const gw = normalizeGridWord(w);
        const valid = /^[A-ZÑ]{3,15}$/.test(gw);
        const cls = !valid ? "invalid" : idx >= 15 ? "reserve" : "";
        const tag = idx >= 15 ? `R${idx - 14}` : String(idx + 1).padStart(2, "0");
        return `<div class="word-chip ${cls}"><span><strong>${tag}</strong> ${escapeHtml(w)}</span><small>${escapeHtml(gw)} (${gw.length})</small></div>`;
      })
      .join("");
  };
  updateChips();
  $("#wl-words").addEventListener("input", updateChips);

  $("#btn-save-wl").addEventListener("click", () => saveCurrentList(null, false));
  $("#btn-approve-next").addEventListener("click", () => saveCurrentList("aprobada", true));
  $("#btn-preview-wl").addEventListener("click", () => previewCurrentList(false));
  $("#btn-edit-wl-secret").addEventListener("click", () =>
    openSecretWordsModal(theme.index, wl.index)
  );
}

async function saveCurrentList(forceStatus = null, advance = false) {
  const words = $("#wl-words").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  const payload = {
    title: $("#wl-title").value.trim(),
    subtitle: $("#wl-subtitle").value.trim(),
    words,
    status: forceStatus || $("#wl-status").value,
    reviewer_note: $("#wl-note").value.trim(),
  };
  await api(
    `/api/issues/${state.currentIssueId}/themes/${state.selectedTheme}/lists/${state.selectedList}`,
    { method: "PATCH", body: JSON.stringify(payload) }
  );

  if (advance) {
    const perTheme = state.issueData.issue.specs.puzzles_per_theme;
    const themesCount = state.issueData.issue.specs.themes_count;
    if (state.selectedList < perTheme) {
      state.selectedList += 1;
    } else if (state.selectedTheme < themesCount) {
      state.selectedTheme += 1;
      state.expandedTheme = state.selectedTheme;
      state.selectedList = 1;
    }
    $("#list-live-preview").classList.add("hidden");
  }
  toast(forceStatus === "aprobada" ? "Lista aprobada" : "Lista guardada");
  await openIssue(state.currentIssueId, true);
}

async function previewCurrentList(showSolution = false, customSeed = null) {
  await saveCurrentList(null, false);
  const q = new URLSearchParams({ solution: String(showSolution) });
  if (customSeed !== null) q.set("seed", String(customSeed));
  try {
    const data = await api(
      `/api/issues/${state.currentIssueId}/preview-list/${state.selectedTheme}/${state.selectedList}?${q}`
    );
    const panel = $("#list-live-preview");
    panel.classList.remove("hidden");
    const reserveText = data.reserve_words.map((r) => `${r.display_word} (${r.reason})`).join(", ");
    const ds = data.decoy_stats || {};
    const diffLabel = (data.difficulty || "natural").replace(/^./, (c) => c.toUpperCase());
    const sp = data.secret_placement;
    const secretInfo = sp
      ? ` · ✦ Secreta: <strong>${escapeHtml(sp.grid_word)}</strong> (F${sp.row + 1}, C${sp.col + 1} ${escapeHtml(sp.direction)} — oculta en lista y respuestas)`
      : "";
    panel.innerHTML = `
      <div class="actions-between" style="margin-bottom:10px; flex-wrap:wrap">
        <div>
          <strong>Vista previa (15×15)</strong>
          <span class="muted"> · Dificultad: <strong>${escapeHtml(diffLabel)}</strong> · Señuelos: ${ds.prefix3 ?? 0} (3+) / ${ds.prefix4 ?? 0} (4+) / ${ds.near_matches ?? 0} casi-palabras · Semilla ${data.seed} · ${data.intersections} cruces${secretInfo} · Reserva: ${escapeHtml(reserveText || "ninguna")}</span>
        </div>
        <div style="display:flex; gap:8px">
          <button id="btn-live-toggle-sol" class="btn-subtle btn-sm">${showSolution ? "Ocultar solución" : "Ver solución"}</button>
          <button id="btn-live-reseed" class="btn-subtle btn-sm">Probar otra semilla</button>
        </div>
      </div>
      <div class="svg-stage">${data.svg}</div>
    `;
    $("#btn-live-toggle-sol").addEventListener("click", () =>
      previewCurrentList(!showSolution, data.seed)
    );
    $("#btn-live-reseed").addEventListener("click", () =>
      previewCurrentList(showSolution, data.seed + 13)
    );
  } catch (err) {
    toast(err.message);
  }
}

/* ---------- Interfaz especial: Palabras secretas ---------- */
function countIssueSecretWords(issue) {
  let count = 0;
  for (const t of issue.themes || []) {
    for (const wl of t.lists || []) {
      if (wl.secret_word && wl.secret_word.trim()) count += 1;
    }
  }
  return count;
}

function openSecretWordsModal(themeIndex = null, listIndex = null) {
  if (!state.issueData?.issue) return;
  const issue = state.issueData.issue;
  state.secretCtx.themeIndex = themeIndex || state.selectedTheme || 1;
  state.secretCtx.listIndex = listIndex || state.selectedList || 1;
  state.secretCtx.previewData = null;
  state.secretCtx.previewSolution = false;

  const sel = $("#secret-filter-theme");
  sel.innerHTML = [
    `<option value="all">Todos los temas (80 sopas)</option>`,
    ...issue.themes.map(
      (t) =>
        `<option value="${t.index}">Tema ${String(t.index).padStart(2, "0")} · ${escapeHtml(t.title)}</option>`
    ),
  ].join("");
  sel.value = state.secretCtx.filterTheme;
  $("#chk-secret-only-assigned").checked = state.secretCtx.onlyAssigned;

  renderSecretWordsModal();
  if (!$("#modal-secret-words").open) $("#modal-secret-words").showModal();
}

function renderSecretWordsModal() {
  const issue = state.issueData.issue;
  const total = issue.themes.reduce((acc, t) => acc + t.lists.length, 0);
  const activeCount = countIssueSecretWords(issue);
  const badge = $("#secret-modal-count");
  badge.textContent = `${activeCount} / ${total} activas`;
  badge.className = `status-badge ${activeCount > 0 ? "status-aprobada" : "status-borrador"}`;

  const filterTheme = state.secretCtx.filterTheme;
  const onlyAssigned = state.secretCtx.onlyAssigned;

  const items = [];
  for (const t of issue.themes) {
    if (filterTheme !== "all" && Number(filterTheme) !== t.index) continue;
    for (const wl of t.lists) {
      const hasSecret = Boolean(wl.secret_word && wl.secret_word.trim());
      if (onlyAssigned && !hasSecret) continue;
      const gNum = (t.index - 1) * issue.specs.puzzles_per_theme + wl.index;
      const isSelected =
        t.index === state.secretCtx.themeIndex && wl.index === state.secretCtx.listIndex;
      items.push(`
        <button type="button" class="secret-puzzle-item ${isSelected ? "active" : ""}" data-secret-pick="${t.index}:${wl.index}">
          <span class="secret-puzzle-item-name">${String(gNum).padStart(2, "0")}. ${escapeHtml(wl.title || `Lista ${wl.index}`)}</span>
          ${hasSecret ? `<span class="secret-mini-tag">✦ ${escapeHtml(normalizeGridWord(wl.secret_word))}</span>` : ""}
        </button>
      `);
    }
  }

  $("#secret-puzzle-list").innerHTML = items.length
    ? items.join("")
    : `<p class="hint" style="margin:8px">Ninguna sopa coincide con el filtro actual.</p>`;

  $$("[data-secret-pick]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [tIdx, lIdx] = btn.dataset.secretPick.split(":").map(Number);
      state.secretCtx.themeIndex = tIdx;
      state.secretCtx.listIndex = lIdx;
      state.secretCtx.previewData = null;
      state.secretCtx.previewSolution = false;
      renderSecretWordsModal();
    });
  });

  renderSecretEditorPane();
}

function renderSecretEditorPane() {
  const issue = state.issueData.issue;
  const theme = issue.themes.find((t) => t.index === state.secretCtx.themeIndex);
  const wl = theme?.lists.find((l) => l.index === state.secretCtx.listIndex);
  const pane = $("#secret-editor-pane");
  if (!theme || !wl) {
    pane.innerHTML = `<p class="muted">Selecciona una sopa de la columna izquierda.</p>`;
    return;
  }

  const gNum = (theme.index - 1) * issue.specs.puzzles_per_theme + wl.index;
  const currentSecret = (wl.secret_word || "").trim();
  const currentGrid = currentSecret ? normalizeGridWord(currentSecret) : "";
  const reserveWords = (wl.words || []).slice(issue.specs.words_per_puzzle || 15);
  const mainGridSet = new Set(
    (wl.words || []).slice(0, issue.specs.words_per_puzzle || 15).map((w) => normalizeGridWord(w))
  );

  const reserveHtml = reserveWords.length
    ? `<div class="secret-reserve-grid">${reserveWords
        .map((w, idx) => {
          const gw = normalizeGridWord(w);
          const isSel = currentGrid && currentGrid === gw;
          return `
            <button type="button" class="secret-reserve-pill ${isSel ? "selected" : ""}" data-secret-from-reserve="${escapeHtml(w)}">
              <span><strong>R${idx + 1}</strong> ${escapeHtml(w)}</span>
              <small>${escapeHtml(gw)} (${gw.length})</small>
            </button>
          `;
        })
        .join("")}</div>`
    : `<p class="hint" style="margin:0">Esta lista tiene ${wl.words.length} palabras (sin margen de reserva). Puedes escribir una palabra manual abajo.</p>`;

  const pv = state.secretCtx.previewData;
  const sp = pv?.secret_placement;
  const verifyHtml = pv
    ? `<div class="secret-verify-stage">
        <div class="actions-between" style="width:100%; flex-wrap:wrap; gap:8px">
          <div style="font-size:12.5px">
            ${
              sp
                ? `<span class="status-badge status-aprobada">✓ Incrustada en rejilla</span> <strong>${escapeHtml(sp.grid_word)}</strong> · Fila ${sp.row + 1}, Col ${sp.col + 1} (${escapeHtml(sp.direction)}) · <em>oculta en lista y respuestas</em>`
                : `<span class="status-badge status-borrador">Sin palabra secreta</span> Solo las 15 palabras visibles`
            }
          </div>
          <label class="inline-check" style="font-size:12px">
            <input id="chk-secret-verify-sol" type="checkbox" ${state.secretCtx.previewSolution ? "checked" : ""} />
            Ver solución impresa (confirmar que NO se resalta)
          </label>
        </div>
        ${pv.svg}
      </div>`
    : "";

  pane.innerHTML = `
    <div class="actions-between" style="flex-wrap:wrap">
      <div>
        <div class="issue-num">Sopa Nº ${String(gNum).padStart(2, "0")} · Tema ${String(theme.index).padStart(2, "0")}: ${escapeHtml(theme.title)}</div>
        <h3 style="margin:2px 0 0; font-size:16px">${escapeHtml(wl.title || `Lista ${wl.index}`)}</h3>
      </div>
      ${
        currentSecret
          ? `<span class="secret-mini-tag" style="font-size:12px; padding:3px 10px">✦ Activa: ${escapeHtml(currentSecret)} (${escapeHtml(currentGrid)})</span>`
          : `<span class="status-badge status-borrador">Sin palabra secreta</span>`
      }
    </div>

    <div class="secret-section-box">
      <span class="theme-field-label">Opción 1 · Elegir de las palabras de reserva (1 clic)</span>
      <p class="hint" style="margin:0">Son las palabras 16–20 de esta sopa. Al elegir una, se incrusta oculta en la rejilla y queda fuera de la lista a buscar y de las respuestas.</p>
      ${reserveHtml}
    </div>

    <div class="secret-section-box">
      <span class="theme-field-label">Opción 2 · Escribir palabra secreta manual</span>
      <div class="form-row" style="display:flex; gap:8px; align-items:center; flex-wrap:wrap">
        <input id="secret-manual-input" type="text" style="flex:1; min-width:200px" value="${escapeHtml(currentSecret)}" placeholder="Ej. susurro, dedicatoria o guiño (3 a 15 letras)" />
        <button type="button" id="btn-secret-save" class="btn-primary btn-sm">Guardar</button>
        <button type="button" id="btn-secret-clear" class="btn-subtle btn-sm" ${currentSecret ? "" : "disabled"}>Quitar</button>
      </div>
      <div id="secret-manual-feedback" class="hint" style="margin:0"></div>
    </div>

    <div class="actions-between" style="flex-wrap:wrap">
      <span class="hint" style="margin:0">Puedes probar cómo queda la rejilla 15×15 y comprobar que no sale en las soluciones.</span>
      <button type="button" id="btn-secret-verify" class="btn-subtle btn-sm">Verificar en rejilla 15×15</button>
    </div>

    ${verifyHtml}
  `;

  const updateFeedback = () => {
    const val = $("#secret-manual-input").value.trim();
    const fb = $("#secret-manual-feedback");
    if (!val) {
      fb.textContent = "Vacío = esta sopa no tendrá palabra secreta (comportamiento por defecto).";
      fb.style.color = "var(--ink-muted)";
      return;
    }
    const gw = normalizeGridWord(val);
    if (!/^[A-ZÑ]{3,15}$/.test(gw)) {
      fb.textContent = `Inválida («${gw}»): debe tener entre 3 y 15 letras en español, sin espacios ni números (conserva Ñ).`;
      fb.style.color = "var(--strawberry)";
      return;
    }
    if (mainGridSet.has(gw)) {
      fb.textContent = `En rejilla: ${gw} (${gw.length} letras) · Nota: está entre las primeras 15 palabras; el motor la sacará de la lista visible y usará una de reserva.`;
      fb.style.color = "var(--banana)";
      return;
    }
    fb.textContent = `Válida ✓ · Se incrustará como «${gw}» (${gw.length} letras), oculta en lista y respuestas.`;
    fb.style.color = "var(--mint)";
  };
  updateFeedback();
  $("#secret-manual-input").addEventListener("input", updateFeedback);
  $("#secret-manual-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveSecretWordFor(theme.index, wl.index, $("#secret-manual-input").value.trim());
    }
  });

  $$("[data-secret-from-reserve]").forEach((btn) => {
    btn.addEventListener("click", () => {
      saveSecretWordFor(theme.index, wl.index, btn.dataset.secretFromReserve);
    });
  });

  $("#btn-secret-save").addEventListener("click", () => {
    saveSecretWordFor(theme.index, wl.index, $("#secret-manual-input").value.trim());
  });

  $("#btn-secret-clear").addEventListener("click", () => {
    saveSecretWordFor(theme.index, wl.index, "");
  });

  $("#btn-secret-verify").addEventListener("click", () => {
    verifySecretWordGrid(state.secretCtx.previewSolution);
  });

  $("#chk-secret-verify-sol")?.addEventListener("change", (e) => {
    verifySecretWordGrid(e.target.checked);
  });
}

async function saveSecretWordFor(themeIndex, listIndex, word) {
  try {
    const res = await api(
      `/api/issues/${state.currentIssueId}/themes/${themeIndex}/lists/${listIndex}/secret-word`,
      {
        method: "PATCH",
        body: JSON.stringify({ secret_word: word }),
      }
    );
    state.secretCtx.previewData = null;
    toast(
      res.secret_word
        ? `Palabra secreta guardada: ${res.grid_word}`
        : "Palabra secreta quitada de esta sopa"
    );
    await openIssue(state.currentIssueId, true);
    renderSecretWordsModal();
  } catch (err) {
    toast(err.message);
  }
}

async function verifySecretWordGrid(showSolution = false) {
  const { themeIndex, listIndex } = state.secretCtx;
  state.secretCtx.previewSolution = showSolution;
  const btn = $("#btn-secret-verify");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Verificando...";
  }
  try {
    const data = await api(
      `/api/issues/${state.currentIssueId}/preview-list/${themeIndex}/${listIndex}?solution=${showSolution}`
    );
    state.secretCtx.previewData = data;
    renderSecretEditorPane();
  } catch (err) {
    toast(err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Verificar en rejilla 15×15";
    }
  }
}

/* ---------- 3. Anécdota ---------- */
function renderAnecdoteTab() {
  const { issue, editorial_settings } = state.issueData;
  const anec = issue.anecdote || { enabled: true, title: "", body: "", max_pages: 3 };
  $("#anec-enabled").checked = anec.enabled !== false;
  $("#anec-title").value = anec.title || "";
  $("#anec-body").value = anec.body || "";
  $("#anec-max-pages").value = String(anec.max_pages || 3);
  $("#anec-cta-preview").textContent =
    editorial_settings?.formatted_anecdote_cta || "Comparte tus anécdotas a nuestro correo.";
  updateAnecdoteStats();
}

function updateAnecdoteStats() {
  const txt = $("#anec-body").value.trim();
  const words = txt ? txt.split(/\s+/).length : 0;
  const estPages = !words ? 0 : Math.min(Number($("#anec-max-pages").value) || 3, Math.max(1, Math.ceil(words / 220)));
  $("#anec-stats").textContent = `${words} palabras · ~${estPages} ${estPages === 1 ? "página" : "páginas"}`;
}

async function saveAnecdote(silent = false) {
  const payload = {
    enabled: $("#anec-enabled").checked,
    title: $("#anec-title").value.trim(),
    body: $("#anec-body").value.trim(),
    max_pages: Number($("#anec-max-pages").value) || 3,
  };
  const res = await api(`/api/issues/${state.currentIssueId}/anecdote`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  state.issueData.issue.anecdote = res.anecdote;
  if (!silent) {
    toast(`Anécdota guardada (${res.pages_media_carta} pág. Media Carta · ${res.pages_a5} pág. A5)`);
  }
  await refreshAnecdotePreview();
}

async function refreshAnecdotePreview() {
  const fmt = encodeURIComponent($("#anec-preview-format")?.value || "MEDIA_CARTA");
  const stage = $("#anec-svg-stage");
  try {
    const data = await api(`/api/issues/${state.currentIssueId}/svg/anecdote?page_format=${fmt}`);
    if (!data.pages?.length) {
      stage.innerHTML = `<p class="muted">Aún no hay texto guardado para la anécdota (o está desactivada).</p>`;
      return;
    }
    stage.innerHTML = data.pages.join("");
  } catch (err) {
    stage.innerHTML = `<p class="muted">${escapeHtml(err.message)}</p>`;
  }
}

/* ---------- 4. Producción y visor ---------- */
function renderExportTab() {
  const { issue, puzzles_count, output_dir, pdfs_ready } = state.issueData;
  $("#export-path-info").textContent = `Carpeta de salida: ${output_dir} (subcarpetas media-carta/ y a5/)`;
  const secretCount = countIssueSecretWords(issue);
  const secEl = $("#export-secret-summary");
  if (secEl) {
    secEl.innerHTML = `
      <span>✦ <strong>${secretCount}</strong> ${secretCount === 1 ? "sopa lleva" : "sopas llevan"} palabra secreta (oculta en lista y respuestas)</span>
      <button type="button" id="btn-export-open-secrets" class="btn-subtle btn-sm">Definir palabras secretas</button>
    `;
    $("#btn-export-open-secrets").addEventListener("click", () => openSecretWordsModal());
  }
  const pdfMcBtn = $("#btn-open-pdf-mc");
  const pdfA5Btn = $("#btn-open-pdf-a5");
  if (pdfs_ready?.["media-carta"]) {
    pdfMcBtn.href = `/api/issues/${issue.id}/pdf?page_format=media-carta&t=${Date.now()}`;
    pdfMcBtn.classList.remove("hidden");
  } else {
    pdfMcBtn.classList.add("hidden");
  }
  if (pdfs_ready?.a5) {
    pdfA5Btn.href = `/api/issues/${issue.id}/pdf?page_format=a5&t=${Date.now()}`;
    pdfA5Btn.classList.remove("hidden");
  } else {
    pdfA5Btn.classList.add("hidden");
  }

  $("#viewer-sections").innerHTML = issue.themes
    .map(
      (t) =>
        `<button class="viewer-item" data-asset="section-${t.index}">${String(t.index).padStart(2, "0")}. ${escapeHtml(t.title)}</button>`
    )
    .join("");

  const select = $("#viewer-puzzle-select");
  if (puzzles_count > 0) {
    const opts = [];
    for (let i = 1; i <= puzzles_count; i++) {
      opts.push(`<option value="puzzle-${i}">Sopa Nº ${String(i).padStart(2, "0")}</option>`);
    }
    select.innerHTML = opts.join("");
    select.disabled = false;
  } else {
    select.innerHTML = `<option value="">Aún sin generar</option>`;
    select.disabled = true;
  }

  $$(".viewer-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.viewerAsset = btn.dataset.asset;
      loadSvgAsset(state.viewerAsset);
    });
  });
}

async function loadSvgAsset(asset) {
  $$(".viewer-item").forEach((b) => b.classList.toggle("active", b.dataset.asset === asset));
  const id = state.currentIssueId;
  const fmt = encodeURIComponent($("#viewer-format-select")?.value || "MEDIA_CARTA");
  let url = "";
  if (asset === "cover-main") url = `/api/issues/${id}/svg/cover-main?page_format=${fmt}`;
  else if (asset === "anecdote") {
    try {
      const data = await api(`/api/issues/${id}/svg/anecdote?page_format=${fmt}`);
      $("#svg-stage").innerHTML = data.pages?.length
        ? data.pages.join("")
        : `<p class="muted">Este número aún no tiene una anécdota guardada (agrégala en la pestaña 3. Anécdota).</p>`;
    } catch (err) {
      $("#svg-stage").innerHTML = `<p class="muted">${escapeHtml(err.message)}</p>`;
    }
    return;
  }
  else if (asset === "cover-solutions") url = `/api/issues/${id}/svg/cover-solutions?page_format=${fmt}`;
  else if (asset === "dotted-page") url = `/api/issues/${id}/svg/dotted-page?page_format=${fmt}`;
  else if (asset.startsWith("section-")) {
    url = `/api/issues/${id}/svg/section/${asset.split("-")[1]}?page_format=${fmt}`;
  } else if (asset.startsWith("puzzle-")) {
    const n = asset.split("-")[1];
    const sol = $("#viewer-toggle-solution").checked;
    const go = $("#viewer-toggle-gridonly").checked;
    url = `/api/issues/${id}/svg/puzzle/${n}?solution=${sol}&grid_only=${go}&page_format=${fmt}`;
  }
  if (!url) return;
  try {
    const svg = await api(url);
    $("#svg-stage").innerHTML = svg;
  } catch (err) {
    $("#svg-stage").innerHTML = `<p class="muted">${escapeHtml(err.message)}</p>`;
  }
}

/* ---------- Modales de Prompt (Nivel 2 y Nivel 3) ---------- */
async function openLargePromptModal(themeIndex) {
  const data = await api(`/api/issues/${state.currentIssueId}/prompts/large/${themeIndex}`);
  state.promptContext = { type: "large", themeIndex };
  $("#prompt-modal-title").textContent = `Curación Nivel 3 (Modelo grande) — Tema ${String(themeIndex).padStart(2, "0")}`;
  $("#prompt-modal-desc").textContent =
    "Copia este prompt en tu modelo grande favorito (o aquí mismo en Antigravity) y pega abajo el JSON resultante para cargar las 10 listas de 20 palabras.";
  $("#prompt-text").value = data.prompt;
  $("#import-json-text").value = "";
  $("#modal-prompt").showModal();
}

async function openSmallPromptModal() {
  const data = await api(`/api/issues/${state.currentIssueId}/prompts/small`);
  state.promptContext = { type: "small" };
  $("#prompt-modal-title").textContent = "Limpieza Nivel 2 (Modelo pequeño)";
  $("#prompt-modal-desc").textContent =
    "Prompt compacto con las alertas determinísticas actuales (duplicados, longitudes o subcadenas) para que un modelo pequeño devuelva únicamente los parches JSON.";
  $("#prompt-text").value = data.prompt;
  $("#import-json-text").value = "";
  $("#modal-prompt").showModal();
}

/* ==================== EVENTOS GLOBALES ==================== */

$("#btn-back-catalog").addEventListener("click", showCatalogView);
$("#brand-home").addEventListener("click", () => {
  if (state.user) showCatalogView();
});

$$("#status-filters .pill-filter").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$("#status-filters .pill-filter").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.filterStatus = btn.dataset.status;
    renderCatalog();
  });
});

$$("#issue-tabs .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

$("#btn-save-meta").addEventListener("click", saveMetaForm);
$("#meta-difficulty").addEventListener("change", updateDifficultyHint);

$("#btn-new-issue").addEventListener("click", () => {
  const nextNum = state.issues.length ? Math.max(...state.issues.map((i) => i.number)) + 1 : 1;
  $("#new-number").value = nextNum;
  $("#new-title").value = "";
  $("#new-date").value = "";
  $("#new-themes").value = "";
  $("#modal-new-issue").showModal();
});
$("#btn-cancel-new").addEventListener("click", () => $("#modal-new-issue").close());
$("#form-new-issue").addEventListener("submit", async (e) => {
  e.preventDefault();
  const themes = $("#new-themes").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  try {
    const created = await api("/api/issues", {
      method: "POST",
      body: JSON.stringify({
        number: Number($("#new-number").value),
        title: $("#new-title").value.trim(),
        subtitle: $("#new-subtitle").value.trim(),
        edition_date: $("#new-date").value.trim(),
        themes,
      }),
    });
    $("#modal-new-issue").close();
    toast("Número creado");
    await openIssue(created.id);
  } catch (err) {
    toast(err.message);
  }
});

$("#btn-open-secret-words").addEventListener("click", () =>
  openSecretWordsModal(state.selectedTheme, state.selectedList)
);
$("#btn-close-secret-words").addEventListener("click", () => $("#modal-secret-words").close());
$("#secret-filter-theme").addEventListener("change", (e) => {
  state.secretCtx.filterTheme = e.target.value;
  renderSecretWordsModal();
});
$("#chk-secret-only-assigned").addEventListener("change", (e) => {
  state.secretCtx.onlyAssigned = e.target.checked;
  renderSecretWordsModal();
});

$("#btn-small-prompt").addEventListener("click", openSmallPromptModal);
$("#btn-run-small-api").addEventListener("click", async () => {
  const btn = $("#btn-run-small-api");
  btn.disabled = true;
  btn.textContent = "Limpiando vía API...";
  try {
    const r = await api(`/api/issues/${state.currentIssueId}/run/small-api`, { method: "POST" });
    toast(`Limpieza API (${r.model}): ${r.updated_lists} listas actualizadas`);
    await openIssue(state.currentIssueId, true);
  } catch (err) {
    toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Limpiar vía API (Nivel 2)";
  }
});
$("#btn-approve-theme").addEventListener("click", async () => {
  const res = await api(
    `/api/issues/${state.currentIssueId}/themes/${state.selectedTheme}/approve-valid`,
    { method: "POST" }
  );
  toast(`${res.approved} listas válidas aprobadas en el tema ${String(state.selectedTheme).padStart(2, "0")}`);
  await openIssue(state.currentIssueId, true);
});

$("#btn-reset-draft").addEventListener("click", async () => {
  if (!confirm("¿Regresar todas las 80 listas de este número al estado «Borrador»? Las palabras y títulos se conservarán intactos.")) {
    return;
  }
  try {
    const res = await api(`/api/issues/${state.currentIssueId}/reset-lists-status`, {
      method: "POST",
      body: JSON.stringify({ status: "borrador" }),
    });
    toast(`${res.updated} listas regresadas a borrador`);
    await openIssue(state.currentIssueId, true);
  } catch (err) {
    toast(err.message);
  }
});

$("#btn-close-prompt").addEventListener("click", () => $("#modal-prompt").close());
$("#btn-copy-prompt").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("#prompt-text").value);
  toast("Prompt copiado al portapapeles");
});
$("#btn-apply-import").addEventListener("click", async () => {
  const raw = $("#import-json-text").value.trim();
  if (!raw) return toast("Pega un JSON válido primero");
  try {
    if (state.promptContext?.type === "large") {
      const r = await api(
        `/api/issues/${state.currentIssueId}/import/theme/${state.promptContext.themeIndex}`,
        { method: "POST", body: JSON.stringify({ raw_json: raw }) }
      );
      toast(`Importadas ${r.updated_lists} listas en el tema`);
    } else {
      const r = await api(`/api/issues/${state.currentIssueId}/import/small-updates`, {
        method: "POST",
        body: JSON.stringify({ raw_json: raw }),
      });
      toast(`Parches aplicados en ${r.updated_lists} listas`);
    }
    $("#modal-prompt").close();
    await openIssue(state.currentIssueId, true);
  } catch (err) {
    toast(err.message);
  }
});

$("#btn-run-generate").addEventListener("click", async () => {
  const btn = $("#btn-run-generate");
  btn.disabled = true;
  btn.textContent = "Generando paquete...";
  const fmtVal = $("#export-format-select")?.value || "both";
  const formats =
    fmtVal === "both"
      ? ["MEDIA_CARTA", "A5"]
      : fmtVal === "media-carta"
        ? ["MEDIA_CARTA"]
        : ["A5"];
  try {
    const res = await api(`/api/issues/${state.currentIssueId}/generate`, {
      method: "POST",
      body: JSON.stringify({
        only_approved: $("#chk-only-approved").checked,
        formats,
      }),
    });
    const labels = Object.values(res.formats || {})
      .map((f) => f.format_label)
      .join(" + ");
    toast(`Exportadas ${res.puzzles_exported} sopas (${labels})`);
    await openIssue(state.currentIssueId, true);
    state.viewerAsset = "puzzle-1";
    $("#viewer-puzzle-select").value = "puzzle-1";
    loadSvgAsset("puzzle-1");
  } catch (err) {
    toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Generar y exportar paquete";
  }
});

$("#viewer-format-select").addEventListener("change", () => {
  loadSvgAsset(state.viewerAsset);
});

$("#viewer-puzzle-select").addEventListener("change", (e) => {
  if (e.target.value) {
    state.viewerAsset = e.target.value;
    loadSvgAsset(state.viewerAsset);
  }
});
$("#viewer-toggle-solution").addEventListener("change", () => {
  if (state.viewerAsset.startsWith("puzzle-")) loadSvgAsset(state.viewerAsset);
});
$("#viewer-toggle-gridonly").addEventListener("change", () => {
  if (state.viewerAsset.startsWith("puzzle-")) loadSvgAsset(state.viewerAsset);
});

$("#btn-open-admin").addEventListener("click", openAdminView);
$("#btn-close-admin").addEventListener("click", showCatalogView);

$("#btn-logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" });
  state.user = null;
  window.location.href = "/login";
});

$("#form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: $("#login-email").value.trim(),
        password: $("#login-password").value,
      }),
    });
    window.history.replaceState({}, "", "/");
    await bootstrapApp();
  } catch (err) {
    toast(err.message);
  }
});

$("#form-create-invite").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const inv = await api("/api/admin/invitations", {
      method: "POST",
      body: JSON.stringify({
        email: $("#adm-inv-email").value.trim(),
        name: $("#adm-inv-name").value.trim(),
        role: $("#adm-inv-role").value,
        valid_days: Number($("#adm-inv-days").value) || 7,
      }),
    });
    const box = $("#adm-new-invite-box");
    box.classList.remove("hidden");
    box.innerHTML = `<strong>Enlace creado para ${escapeHtml(inv.email)}:</strong><br><code>${escapeHtml(inv.invite_url)}</code><br><small>Comparte este enlace directamente con tu colaborador: al abrirlo creará su contraseña y entrará al estudio de inmediato.</small>`;
    $("#adm-inv-email").value = "";
    $("#adm-inv-name").value = "";
    await refreshAdminData();
    toast("Invitación creada");
  } catch (err) {
    toast(err.message);
  }
});

$("#form-editorial-settings").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/admin/settings", {
      method: "PATCH",
      body: JSON.stringify({
        contact_email: $("#adm-contact-email").value.trim(),
        anecdote_cta_text: $("#adm-anecdote-cta").value.trim(),
      }),
    });
    $("#adm-cta-preview").textContent = `Vista previa: «${res.formatted_anecdote_cta}»`;
    toast("Correo de contacto guardado");
  } catch (err) {
    toast(err.message);
  }
});

$("#anec-body").addEventListener("input", updateAnecdoteStats);
$("#anec-max-pages").addEventListener("change", updateAnecdoteStats);
$("#anec-preview-format").addEventListener("change", refreshAnecdotePreview);
$("#btn-anec-save").addEventListener("click", () => saveAnecdote(false));
$("#btn-anec-preview").addEventListener("click", () => saveAnecdote(true));

$("#form-set-password").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/auth/set-password", {
      method: "POST",
      body: JSON.stringify({ password: $("#adm-my-password").value }),
    });
    $("#adm-my-password").value = "";
    if (state.user) {
      state.user.has_password = true;
      applyRoleChrome();
    }
    toast("Contraseña guardada");
  } catch (err) {
    toast(err.message);
  }
});

$("#btn-close-epigraphs").addEventListener("click", () => $("#modal-epigraphs").close());
$("#chk-epigraph-wikiquote").addEventListener("change", loadEpigraphOptions);
$("#btn-epigraph-shuffle").addEventListener("click", () => {
  state.epigraphCtx.seed += 1;
  loadEpigraphOptions();
});
$("#btn-epigraph-ai").addEventListener("click", async () => {
  const btn = $("#btn-epigraph-ai");
  btn.disabled = true;
  btn.textContent = "Redactando con agy...";
  try {
    const data = await api(
      `/api/issues/${state.currentIssueId}/themes/${state.epigraphCtx.themeIndex}/epigraph-ai`,
      { method: "POST" }
    );
    renderEpigraphOptions(data.options || []);
    toast("3 epígrafes originales generados con agy CLI");
  } catch (err) {
    toast(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Redactar 3 con agy CLI";
  }
});

// Cerrar popover ⋯ al hacer clic fuera
document.addEventListener("click", () => {
  if (state.openThemeMenu !== null) {
    state.openThemeMenu = null;
    if (state.activeTab === "themes" && state.issueData) renderThemesTab();
  }
});

bootstrapApp();
