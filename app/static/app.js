(() => {
  const THEME_KEY = "sb-theme";
  // localStorage so a second tab in this browser can share the same unlock token.
  // Other devices keep their own tokens — the server allows concurrent sessions.
  const SESSION_KEY = "sb-session";

  function persistSession() {
    try {
      if (state.token && state.storyId) {
        localStorage.setItem(SESSION_KEY, JSON.stringify({
          storyId: state.storyId,
          token: state.token,
          tab: state.tab,
          chapterId: state.chapterId,
          chapterReturn: state.chapterReturn,
          stage: state.stage,
        }));
      } else {
        localStorage.removeItem(SESSION_KEY);
      }
    } catch (_) { /* private mode / quota */ }
    try { sessionStorage.removeItem(SESSION_KEY); } catch (_) { /* migrate away */ }
  }

  function clearPersistedSession() {
    try { localStorage.removeItem(SESSION_KEY); } catch (_) { /* ignore */ }
    try { sessionStorage.removeItem(SESSION_KEY); } catch (_) { /* ignore */ }
  }

  function readPersistedSession() {
    try {
      const raw = localStorage.getItem(SESSION_KEY) || sessionStorage.getItem(SESSION_KEY);
      if (!raw) return null;
      const saved = JSON.parse(raw);
      if (!saved || !saved.storyId || !saved.token) return null;
      return saved;
    } catch (_) {
      return null;
    }
  }

  function adoptPersistedToken() {
    const saved = readPersistedSession();
    if (!saved) return false;
    if (state.storyId && saved.storyId !== state.storyId) return false;
    state.storyId = saved.storyId;
    state.token = saved.token;
    return true;
  }

  function resolveTheme(pref) {
    const p = pref === "light" || pref === "dark" || pref === "system" ? pref : "system";
    if (p === "light" || p === "dark") return p;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function getThemePref() {
    try {
      const v = localStorage.getItem(THEME_KEY);
      return v === "light" || v === "dark" || v === "system" ? v : "system";
    } catch (_) {
      return "system";
    }
  }

  function applyTheme(pref) {
    const p = pref === "light" || pref === "dark" || pref === "system" ? pref : "system";
    try {
      localStorage.setItem(THEME_KEY, p);
    } catch (_) { /* ignore */ }
    const resolved = resolveTheme(p);
    document.documentElement.setAttribute("data-theme", resolved);
    document.documentElement.style.colorScheme = resolved;
    ["s_ui_theme", "s_ui_theme_locked"].forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.value !== p) el.value = p;
    });
  }

  function syncThemeControls() {
    const p = getThemePref();
    ["s_ui_theme", "s_ui_theme_locked"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = p;
    });
  }

  const state = {
    stories: [],
    storyId: null,
    token: null,
    tab: "intake",
    stage: "plan",
    chapterId: null,
    chapterReturn: "outline",
    selectedChar: null,
    selectedVersion: null,
    saveTimer: null,
    pollTimer: null,
    heartbeatTimer: null,
    copySourceId: null,
    copySourcePasswordless: false,
    jobId: null,
    abort: null,
    pendingParsed: null,
    pendingJobType: null,
    pendingChapterId: null,
    pendingProse: null,
    lastDoneWasCutoff: false,
    aiBusy: false,
    elapsedTimer: null,
    aiStartedAt: null,
    chatDrawerOpen: false,
    lastChatScope: null,
    // After explicit Clear chat, do not re-seed from Intake/Cast handoff.
    skipHandoffScopes: {},
    selectedBeatId: null,
    beats: [],
    chapterMeta: null,
    expandSource: null,
    pendingNotesDelta: null,
    pendingEvo: null,
    draftSelfReview: false,
    pendingSelfReview: false,
    selectionRewrite: null,
    rewriteUndo: [],
    rewriteRedo: [],
    rewriteFlashTimer: null,
    rewriteHighlight: null, // { start, end } persistent yellow mark in Edit
    tts: {
      abort: null,
      audio: null,
      objectUrl: null,
      mediaSource: null,
      timer: null,
      startedAt: null,
      pausedAt: null,
      pausedTotal: 0,
      label: "",
      lastRequest: null,
      playId: 0,
      queue: null, // [{ chapterId, label, source, beatId, text? }]
      queueIndex: 0,
      playbackStarted: false,
      paused: false,
      savedSelection: null, // last non-empty read-from selection (click clears native sel)
    },
  };

  // Keep each Kokoro stream short so MediaSource doesn't hit QuotaExceeded (~10–15 min).
  const TTS_CHUNK_CHARS = 2200;

  const HANDOFF_CHAIN = {
    cast: ["intake"],
    outline: ["cast", "intake"],
  };

  const UPDATE_LABELS = {
    intake: "Apply",
    cast: "Apply",
    outline: "Apply chapter suggestions",
    chapter_plan: "Apply beats to list",
    chapter_write: "Apply revision to this segment",
  };

  // Continuity is form-only (no chat). Manuscript / Full story / AI log / Settings also off.
  const TAB_SCOPE = {
    intake: "intake",
    cast: "cast",
    outline: "outline",
    chapter: "chapter",
  };
  const CHAT_JOB = {
    intake: "intake_chat",
    cast: "cast_chat",
    outline: "outline_chat",
    chapter: null, // depends on stage
  };
  const EXTRACT_JOB = {
    intake: "intake_extract",
    cast: "cast_extract",
    outline: "outline_extract",
    chapter: null,
  };

  const $ = (id) => document.getElementById(id);

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    if (state.token) headers["X-Session-Token"] = state.token;
    const res = await fetch(path, { ...opts, headers });
    let body = null;
    const text = await res.text();
    if (text) {
      try { body = JSON.parse(text); } catch { body = { detail: text }; }
    }
    if (!res.ok) {
      const err = new Error((body && body.detail) || res.statusText);
      err.status = res.status;
      throw err;
    }
    return body;
  }

  function isMobileShell() {
    return window.matchMedia("(max-width: 900px)").matches;
  }

  function syncMobileChrome() {
    const unlocked = !$("chromeUnlocked").classList.contains("hidden");
    const chatOn = !!TAB_SCOPE[state.tab];
    document.body.classList.toggle("m-unlocked", unlocked);
    document.body.classList.toggle("m-chapter", state.tab === "chapter");
    document.body.classList.toggle("m-no-chat", !chatOn);
    document.body.classList.toggle("m-chat-open", !!state.chatDrawerOpen && isMobileShell());

    document.querySelectorAll("#mTabbar button[data-tab]").forEach((b) => {
      const onMs = state.tab === "fullstory" && b.dataset.tab === "manuscript";
      b.classList.toggle("on", b.dataset.tab === state.tab || onMs);
    });
    if (["continuity", "ailog", "settings", "chapter"].includes(state.tab)) {
      document.querySelectorAll("#mTabbar button[data-tab]").forEach((b) => b.classList.remove("on"));
    }

    document.querySelectorAll("[data-read-mode]").forEach((b) => {
      b.classList.toggle(
        "on",
        (state.tab === "manuscript" && b.dataset.readMode === "manuscript")
          || (state.tab === "fullstory" && b.dataset.readMode === "fullstory"),
      );
    });
  }

  function show(view) {
    ["viewList", "viewCreate", "viewUnlock", "viewStory"].forEach((id) => {
      $(id).classList.toggle("active", id === view);
      $(id).classList.toggle("hidden", id !== view);
    });
    const unlocked = view === "viewStory";
    $("chromeLocked").classList.toggle("hidden", unlocked);
    $("chromeUnlocked").classList.toggle("hidden", !unlocked);
    if (!unlocked) setChatDrawer(false);
    syncMobileChrome();
  }

  function setLockUi(unlocked) {
    const badge = $("lockBadge");
    if (badge) {
      badge.innerHTML = unlocked
        ? `<span aria-hidden="true">◇</span> Unlocked`
        : `Locked`;
      badge.className = "badge " + (unlocked ? "unlocked" : "locked");
    }
    if ($("btnLock")) $("btnLock").disabled = !unlocked;
    if (!unlocked) {
      if ($("brand")) $("brand").textContent = "Story";
      if ($("crumb")) $("crumb").classList.add("hidden");
    }
  }

  function setSave(msg) {
    const el = $("saveState");
    if (!el) return;
    el.classList.remove("saving", "err");
    if (msg === "Saving…") el.classList.add("saving");
    if (msg === "Couldn't save") el.classList.add("err");
    el.innerHTML = `<span class="dot" aria-hidden="true"></span> ${esc(msg)}`;
  }

  function setAiStatus(text) {
    $("aiStatus").textContent = text;
    $("aiStatusWrap").classList.toggle("busy", state.aiBusy && text !== "Idle");
  }

  const CHAT_H_KEY = "sb-chat-sheet-height-px";

  function readStoredChatHeight() {
    try {
      const local = localStorage.getItem(CHAT_H_KEY);
      if (local) return parseFloat(local);
    } catch (_) { /* ignore */ }
    try {
      const session = sessionStorage.getItem(CHAT_H_KEY);
      if (session) return parseFloat(session);
    } catch (_) { /* ignore */ }
    return null;
  }

  function applyChatSheetHeight(px) {
    const phoneH = window.innerHeight || 800;
    const min = Math.max(220, phoneH * 0.28);
    const max = phoneH * 0.92;
    const h = Math.min(max, Math.max(min, px));
    document.documentElement.style.setProperty("--m-chat-h", `${h}px`);
    try { localStorage.setItem(CHAT_H_KEY, String(h)); } catch (_) {}
    try { sessionStorage.setItem(CHAT_H_KEY, String(h)); } catch (_) {}
    return h;
  }

  function restoreChatSheetHeight() {
    const stored = readStoredChatHeight();
    if (stored && !Number.isNaN(stored)) applyChatSheetHeight(stored);
    else applyChatSheetHeight((window.innerHeight || 800) * 0.7);
  }

  function setChatDrawer(open) {
    state.chatDrawerOpen = !!open;
    if (isMobileShell()) {
      if (open) restoreChatSheetHeight();
      $("split").classList.toggle("chat-sheet-open", state.chatDrawerOpen);
      $("split").classList.remove("chat-drawer-open");
    } else {
      $("split").classList.toggle("chat-drawer-open", state.chatDrawerOpen);
      $("split").classList.remove("chat-sheet-open");
      if ($("btnChatExpand")) {
        $("btnChatExpand").textContent = state.chatDrawerOpen ? "Dock chat" : "Expand chat";
      }
    }
    syncMobileChrome();
  }

  function updateFieldsLabel() {
    const btn = $("btnUpdateFields");
    if (!btn) return;
    let key = state.tab;
    if (state.tab === "chapter") key = state.stage === "plan" ? "chapter_plan" : "chapter_write";
    btn.textContent = UPDATE_LABELS[key] || "Apply";
    const show = !!TAB_SCOPE[state.tab] || state.tab === "chapter";
    btn.classList.toggle("hidden", !show);
    syncApplyEnabled();
  }

  function chatHasMessages() {
    const log = $("chatLog");
    if (!log) return false;
    return log.querySelectorAll(".bubble").length > 0;
  }

  function syncApplyEnabled() {
    const btn = $("btnUpdateFields");
    if (!btn) return;
    // Chapter write "Apply revision" can run from empty chat with a default prompt
    const allowEmpty = state.tab === "chapter" && state.stage === "write";
    btn.disabled = state.aiBusy || (!allowEmpty && !chatHasMessages());
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function autogrow(el) {
    if (!el || el.tagName !== "TEXTAREA") return;
    // Chapter draft is a fixed scrollable editor — never grow the page.
    if (el.classList.contains("draft-editor") || el.id === "f_segment") return;
    el.style.height = "auto";
    el.style.height = `${Math.max(el.scrollHeight, 40)}px`;
  }

  function autogrowAll(root) {
    (root || document).querySelectorAll("textarea[data-autogrow]").forEach(autogrow);
  }

  function applyFmt(textarea, kind) {
    if (!textarea || textarea.tagName !== "TEXTAREA") return;
    const start = textarea.selectionStart ?? 0;
    const end = textarea.selectionEnd ?? 0;
    const val = textarea.value;
    const selected = val.slice(start, end);
    let next = val;
    let caretStart = start;
    let caretEnd = end;
    if (kind === "bold") {
      const wrap = selected || "bold";
      next = val.slice(0, start) + `**${wrap}**` + val.slice(end);
      caretStart = start + 2;
      caretEnd = caretStart + wrap.length;
    } else if (kind === "italic") {
      const wrap = selected || "italic";
      next = val.slice(0, start) + `*${wrap}*` + val.slice(end);
      caretStart = start + 1;
      caretEnd = caretStart + wrap.length;
    } else if (kind === "ul" || kind === "ol") {
      const blockStart = val.lastIndexOf("\n", start - 1) + 1;
      const blockEndIdx = val.indexOf("\n", end);
      const blockEnd = blockEndIdx === -1 ? val.length : blockEndIdx;
      const block = val.slice(blockStart, blockEnd) || (kind === "ul" ? "item" : "item");
      const lines = block.split("\n");
      const formatted = lines.map((line, i) => {
        const bare = line.replace(/^\s*(?:[-*•]|\d+\.)\s+/, "");
        return kind === "ul" ? `- ${bare || "item"}` : `${i + 1}. ${bare || "item"}`;
      }).join("\n");
      next = val.slice(0, blockStart) + formatted + val.slice(blockEnd);
      caretStart = blockStart;
      caretEnd = blockStart + formatted.length;
    } else {
      return;
    }
    textarea.value = next;
    textarea.focus();
    textarea.setSelectionRange(caretStart, caretEnd);
    autogrow(textarea);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function openExpand(title, source) {
    const overlay = $("expandOverlay");
    const body = $("expandBody");
    if (!overlay || !body || !source) return;
    state.expandSource = source;
    $("expandTitle").textContent = title || "Edit";
    body.value = source.value || "";
    overlay.classList.add("open");
    overlay.setAttribute("aria-hidden", "false");
    body.focus();
    autogrow(body);
  }

  function closeExpand(save) {
    const overlay = $("expandOverlay");
    const body = $("expandBody");
    if (save && state.expandSource && body) {
      state.expandSource.value = body.value;
      state.expandSource.dispatchEvent(new Event("input", { bubbles: true }));
      state.expandSource.dispatchEvent(new Event("blur", { bubbles: true }));
      autogrow(state.expandSource);
    }
    state.expandSource = null;
    if (overlay) {
      overlay.classList.remove("open");
      overlay.setAttribute("aria-hidden", "true");
    }
  }

  function richToolbarHtml() {
    return `<div class="rich-toolbar" aria-label="Formatting">
      <button type="button" class="tool" data-fmt="bold" title="Bold">B</button>
      <button type="button" class="tool" data-fmt="italic" title="Italic">I</button>
      <button type="button" class="tool" data-fmt="ul" title="Bullet list">•</button>
      <button type="button" class="tool" data-fmt="ol" title="Numbered list">1.</button>
    </div>`;
  }

  function richFieldHtml({ id, label, helpTitle, helpBody, expandTitle, value, rows = 3 }) {
    const tip = helpTitle
      ? `<span class="help-tip"><button type="button" class="help-btn" aria-label="About ${esc(helpTitle)}">?</button><span class="help-pop" role="tooltip"><strong>${esc(helpTitle)}</strong>${esc(helpBody || "")}</span></span>`
      : "";
    return `<div class="field field-rich" data-rich>
      <div class="field-label-row">
        <div class="lbl"><label for="${id}">${label}</label>${tip}</div>
        <div class="field-actions">
          ${richToolbarHtml()}
          <button type="button" class="expand-chip" data-expand="${esc(expandTitle || label)}">Expand</button>
        </div>
      </div>
      <div class="rich-wrap">
        <textarea id="${id}" class="field-input rich" rows="${rows}" data-expand-src data-autogrow spellcheck="true">${esc(value || "")}</textarea>
      </div>
    </div>`;
  }

  function helpLabel(forId, label, helpTitle, helpBody) {
    const forAttr = forId ? ` for="${forId}"` : "";
    return `<div class="lbl"><label${forAttr}>${label}</label>
      <span class="help-tip"><button type="button" class="help-btn" aria-label="About ${esc(helpTitle)}">?</button><span class="help-pop" role="tooltip"><strong>${esc(helpTitle)}</strong>${esc(helpBody || "")}</span></span>
    </div>`;
  }

  /** Safe-ish chat markdown → HTML (escape first, then light formatting). */
  function mdToHtml(src) {
    let s = esc(src == null ? "" : src);
    // fenced code blocks
    s = s.replace(/```([\w-]*)\n?([\s\S]*?)```/g, (_, lang, code) =>
      `<pre class="md-code"><code${lang ? ` data-lang="${esc(lang)}"` : ""}>${code.replace(/^\n|\n$/g, "")}</code></pre>`);
    // inline code
    s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    // headings
    s = s.replace(/^######\s+(.+)$/gm, "<h6>$1</h6>");
    s = s.replace(/^#####\s+(.+)$/gm, "<h5>$1</h5>");
    s = s.replace(/^####\s+(.+)$/gm, "<h4>$1</h4>");
    s = s.replace(/^###\s+(.+)$/gm, "<h3>$1</h3>");
    s = s.replace(/^##\s+(.+)$/gm, "<h2>$1</h2>");
    s = s.replace(/^#\s+(.+)$/gm, "<h1>$1</h1>");
    // bold / italic (order matters)
    s = s.replace(/\*\*\*(.+?)\*\*\*/g, "<strong><em>$1</em></strong>");
    s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)/g, "<em>$1</em>");
    s = s.replace(/__(.+?)__/g, "<strong>$1</strong>");
    s = s.replace(/(?<!_)_(?!_)(.+?)(?<!_)_(?!_)/g, "<em>$1</em>");
    // links [text](url) — only http(s)
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    // Lists: line scan so blank lines / continuations stay one <ul>/<ol>.
    // (Models often emit "1. …\n\n1. …" or wrap lines under an item.)
    s = (() => {
      const lines = s.split("\n");
      const out = [];
      let i = 0;
      const isUl = (ln) => /^[ \t]*[-*+][ \t]+/.test(ln);
      const isOl = (ln) => /^[ \t]*\d+[.)][ \t]+/.test(ln);
      const ulText = (ln) => ln.replace(/^[ \t]*[-*+][ \t]+/, "").trim();
      const olText = (ln) => ln.replace(/^[ \t]*\d+[.)][ \t]+/, "").trim();
      // Indented wrap line belonging to the current item (not a new marker).
      const isCont = (ln) => /^[ \t]+\S/.test(ln) && !isUl(ln) && !isOl(ln);
      while (i < lines.length) {
        if (isUl(lines[i]) || isOl(lines[i])) {
          const ordered = isOl(lines[i]);
          const items = [];
          while (i < lines.length) {
            const ln = lines[i];
            if (ordered ? isOl(ln) : isUl(ln)) {
              items.push(ordered ? olText(ln) : ulText(ln));
              i += 1;
              continue;
            }
            // Continuation / nested bullets under the current item
            if (items.length && (isCont(ln) || (ordered && isUl(ln)))) {
              const extra = isUl(ln) ? `• ${ulText(ln)}` : ln.trim();
              items[items.length - 1] += `<br>${extra}`;
              i += 1;
              continue;
            }
            // Allow blank lines inside a list; stop on other content.
            if (/^[ \t]*$/.test(ln)) {
              let j = i + 1;
              while (j < lines.length && /^[ \t]*$/.test(lines[j])) j += 1;
              if (j < lines.length && (ordered ? isOl(lines[j]) : isUl(lines[j]))) {
                i = j;
                continue;
              }
              // Blank + continuation still belongs to current item
              if (j < lines.length && items.length && (isCont(lines[j]) || (ordered && isUl(lines[j])))) {
                i = j;
                continue;
              }
            }
            break;
          }
          const tag = ordered ? "ol" : "ul";
          out.push(
            `<${tag}>${items.filter(Boolean).map((t) => `<li>${t}</li>`).join("")}</${tag}>`,
          );
          continue;
        }
        out.push(lines[i]);
        i += 1;
      }
      return out.join("\n");
    })();
    // Merge adjacent lists (models restart at 1. after blank lines / soft breaks)
    s = s.replace(/<\/ol>(?:\s|<br\s*\/?>)*<ol>/g, "");
    s = s.replace(/<\/ul>(?:\s|<br\s*\/?>)*<ul>/g, "");
    // GFM tables: | a | b |\n| --- | --- |\n| 1 | 2 |
    s = s.replace(
      /(^|\n)(\|[^\n]+\|\r?\n\|[ \t:|\-]+\|\r?\n(?:\|[^\n]+\|\r?\n?)*)/g,
      (full, lead, table) => {
        const lines = table.trim().split(/\r?\n/).filter((ln) => ln.trim());
        if (lines.length < 2) return full;
        const splitRow = (line) => line
          .replace(/^\||\|$/g, "")
          .split("|")
          .map((c) => c.trim());
        const headers = splitRow(lines[0]);
        const rows = lines.slice(2).map(splitRow);
        const thead = `<tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr>`;
        const tbody = rows
          .map((r) => `<tr>${headers.map((_, i) => `<td>${r[i] || ""}</td>`).join("")}</tr>`)
          .join("");
        return `${lead}<div class="md-table-wrap"><table class="md-table"><thead>${thead}</thead><tbody>${tbody}</tbody></table></div>\n`;
      },
    );
    // paragraphs / line breaks (skip if already block-level)
    s = s.split(/\n{2,}/).map((para) => {
      const t = para.trim();
      if (!t) return "";
      if (/^<(?:h[1-6]|ul|ol|pre|blockquote|div|table)/.test(t)) return t;
      return `<p>${t.replace(/\n/g, "<br>")}</p>`;
    }).join("");
    return s || "";
  }

  function fmtElapsed(ms) {
    const s = Math.floor(ms / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }

  function startElapsed(baseText) {
    stopElapsed();
    state.aiStartedAt = Date.now();
    state.elapsedTimer = setInterval(() => {
      setAiStatus(`${baseText} · Elapsed ${fmtElapsed(Date.now() - state.aiStartedAt)}`);
    }, 500);
  }

  function stopElapsed() {
    if (state.elapsedTimer) clearInterval(state.elapsedTimer);
    state.elapsedTimer = null;
  }

  function setMeter(meter) {
    const wrap = $("ctxMeter");
    const fill = $("meterFill");
    const label = $("meterLabel");
    if (!meter) {
      fill.style.width = "0%";
      label.textContent = "Pack —";
      wrap.className = "meter empty";
      return;
    }
    const pct = Math.min(100, Math.round((meter.ratio || 0) * 100));
    const level = meter.level || "ok";
    const icon = level === "critical" ? "■" : (level === "warn" ? "▲" : "●");
    fill.style.width = pct + "%";
    label.textContent = `${icon} Pack ${meter.used_tokens} / ${meter.num_ctx} · ${pct}%`;
    wrap.className = "meter " + level;
    if (meter.headroom_warning) label.textContent += " · low reply room";
  }

  function currentChatJobType() {
    if (state.tab === "chapter") return chapterChatJob();
    return CHAT_JOB[state.tab] || null;
  }

  async function refreshMeter() {
    const jobType = currentChatJobType();
    if (!jobType || !state.storyId || !state.token) {
      setMeter(null);
      return;
    }
    try {
      const q = new URLSearchParams({ job_type: jobType });
      if (state.chapterId) q.set("chapter_id", state.chapterId);
      if (state.tab === "cast" && state.selectedChar) {
        q.set("character_id", state.selectedChar);
      }
      const data = await api(`/api/stories/${state.storyId}/ai/meter?${q}`);
      if (data && data.meter) setMeter(data.meter);
    } catch {
      /* keep prior reading if preview fails */
    }
  }

  function setTtsBar({
    text,
    warn = false,
    showRetry = false,
    showStop = true,
    showTransport = false,
  } = {}) {
    const bar = $("ttsBar");
    if (!bar) return;
    if (!text) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.toggle("warn", !!warn);
    bar.classList.remove("hidden");
    $("ttsStatus").textContent = text;
    if ($("btnTtsStop")) $("btnTtsStop").hidden = !showStop;
    if ($("btnTtsRetry")) $("btnTtsRetry").hidden = !showRetry;
    const transport = !!showTransport && !warn;
    if ($("btnTtsPause")) {
      $("btnTtsPause").hidden = !transport;
      $("btnTtsPause").textContent = state.tts.paused ? "Resume" : "Pause";
    }
    if ($("btnTtsBack")) $("btnTtsBack").hidden = !transport;
    if ($("btnTtsRestart")) $("btnTtsRestart").hidden = !transport;
    const q = state.tts.queue;
    const multi = transport && q && q.length > 1;
    const qi = state.tts.queueIndex || 0;
    if ($("btnTtsPrevPart")) {
      $("btnTtsPrevPart").hidden = !multi;
      $("btnTtsPrevPart").disabled = !multi || qi <= 0;
    }
    if ($("btnTtsNextPart")) {
      $("btnTtsNextPart").hidden = !multi;
      $("btnTtsNextPart").disabled = !multi || qi >= q.length - 1;
    }
  }

  function stopTts({ clearStatus = true, keepQueue = false } = {}) {
    const t = state.tts;
    t.playId += 1;
    if (t.skipTimer) {
      clearTimeout(t.skipTimer);
      t.skipTimer = null;
    }
    if (t.abort) {
      try { t.abort.abort(); } catch {}
      t.abort = null;
    }
    if (t.audio) {
      try {
        t.audio.onended = null;
        t.audio.onerror = null;
        t.audio.pause();
        t.audio.removeAttribute("src");
        t.audio.load();
      } catch {}
      t.audio = null;
    }
    if (t.mediaSource && t.mediaSource.readyState === "open") {
      try { t.mediaSource.endOfStream(); } catch {}
    }
    t.mediaSource = null;
    if (t.objectUrl) {
      try { URL.revokeObjectURL(t.objectUrl); } catch {}
      t.objectUrl = null;
    }
    if (t.timer) {
      clearInterval(t.timer);
      t.timer = null;
    }
    t.startedAt = null;
    t.pausedAt = null;
    t.pausedTotal = 0;
    t.label = "";
    t.playbackStarted = false;
    t.paused = false;
    if (!keepQueue) {
      t.queue = null;
      t.queueIndex = 0;
    }
    if (clearStatus) setTtsBar({ text: "" });
  }

  function ttsElapsedMs() {
    if (!state.tts.startedAt) return 0;
    const pausedTotal = state.tts.pausedTotal || 0;
    if (state.tts.paused && state.tts.pausedAt) {
      return Math.max(0, state.tts.pausedAt - state.tts.startedAt - pausedTotal);
    }
    return Math.max(0, Date.now() - state.tts.startedAt - pausedTotal);
  }

  function refreshTtsStatusBar() {
      if (!state.tts.startedAt) return;
    const q = state.tts.queue;
    const qi = state.tts.queueIndex;
    const part = (q && q.length > 1) ? ` (${qi + 1}/${q.length})` : "";
    const pauseNote = state.tts.paused ? " · paused" : "";
      setTtsBar({
      text: `Speaking ${state.tts.label || "passage"}${part}… ${fmtElapsed(ttsElapsedMs())}${pauseNote}`,
        showStop: true,
        showRetry: false,
      showTransport: true,
    });
  }

  function startTtsElapsed(label) {
    state.tts.label = label || "passage";
    // Only reset the clock when starting fresh playback for this item.
    state.tts.startedAt = Date.now();
    state.tts.pausedAt = null;
    state.tts.pausedTotal = 0;
    state.tts.paused = false;
    refreshTtsStatusBar();
    if (state.tts.timer) clearInterval(state.tts.timer);
    state.tts.timer = setInterval(() => {
      if (state.tts.paused) return; // freeze display while paused
      refreshTtsStatusBar();
    }, 500);
  }

  function canStreamMp3() {
    try {
      return typeof MediaSource !== "undefined"
        && MediaSource.isTypeSupported("audio/mpeg");
    } catch {
      return false;
    }
  }

  function bindAudioTransport(audio, playId, onEnded) {
    state.tts.audio = audio;
    audio.onended = () => {
      if (playId !== state.tts.playId) return;
      if (typeof onEnded === "function") onEnded();
    };
    audio.onerror = () => {
      if (playId !== state.tts.playId) return;
      stopTts({ clearStatus: false });
      setTtsBar({
        text: "Playback failed.",
        warn: true,
        showStop: false,
        showRetry: true,
      });
    };
  }

  async function playStreamingMp3(res, ctrl, playId, onEnded) {
    const mediaSource = new MediaSource();
    const url = URL.createObjectURL(mediaSource);
    state.tts.mediaSource = mediaSource;
    state.tts.objectUrl = url;
    const audio = new Audio();
    bindAudioTransport(audio, playId, onEnded);
    audio.src = url;

    await new Promise((resolve, reject) => {
      mediaSource.addEventListener("sourceopen", () => resolve(), { once: true });
      mediaSource.addEventListener("error", () => reject(new Error("MediaSource error")), { once: true });
    });
    if (ctrl.signal.aborted || playId !== state.tts.playId) return;

    const sb = mediaSource.addSourceBuffer("audio/mpeg");
    const reader = res.body.getReader();
    const queue = [];
    let pumping = false;
    let streamDone = false;
    let evicting = false;

    const tryEvictPlayed = () => {
      if (evicting || sb.updating || !audio) return false;
      try {
        const ct = audio.currentTime || 0;
        if (ct < 2 || !sb.buffered.length) return false;
        const end = Math.max(0, ct - 1);
        if (end <= 0.5) return false;
        evicting = true;
        sb.remove(0, end);
        return true;
      } catch {
        evicting = false;
        return false;
      }
    };

    const pump = () => {
      if (pumping || sb.updating || ctrl.signal.aborted || playId !== state.tts.playId) return;
      if (!queue.length) {
        if (streamDone && mediaSource.readyState === "open") {
          try { mediaSource.endOfStream(); } catch {}
        }
        return;
      }
      pumping = true;
      const chunk = queue.shift();
      try {
        sb.appendBuffer(chunk);
      } catch (e) {
        pumping = false;
        queue.unshift(chunk);
        if (e && (e.name === "QuotaExceededError" || /quota/i.test(String(e.message || "")))) {
          if (tryEvictPlayed()) return;
        }
        throw e;
      }
    };

    sb.addEventListener("updateend", () => {
      pumping = false;
      evicting = false;
      if (playId !== state.tts.playId) return;
      if (!state.tts.playbackStarted && audio.paused && !state.tts.paused) {
        state.tts.playbackStarted = true;
        startTtsElapsed(state.tts.label || "passage");
        audio.play().catch(() => {});
      }
      try { pump(); } catch (e) {
        if (playId !== state.tts.playId) return;
        if (state.tts.playbackStarted) {
          setTtsBar({
            text: "Stream interrupted. Pause/Restart, or Retry this chapter.",
            warn: true,
            showStop: true,
            showRetry: true,
            showTransport: true,
          });
        }
      }
    });

    while (true) {
      if (ctrl.signal.aborted || playId !== state.tts.playId) return;
      const { done, value } = await reader.read();
      if (done) {
        streamDone = true;
        pump();
        break;
      }
      if (value && value.byteLength) {
        queue.push(value.buffer.slice(value.byteOffset, value.byteOffset + value.byteLength));
        pump();
      }
    }
  }

  async function playBufferedMp3(res, ctrl, playId, onEnded) {
    const blob = await res.blob();
    if (ctrl.signal.aborted || playId !== state.tts.playId) return;
    const url = URL.createObjectURL(blob);
    state.tts.objectUrl = url;
    const audio = new Audio(url);
    bindAudioTransport(audio, playId, onEnded);
    state.tts.playbackStarted = true;
    startTtsElapsed(state.tts.label || "passage");
    await audio.play();
  }

  async function fetchTtsSpeech(speechBody, ctrl) {
      const res = await fetch(`/api/stories/${state.storyId}/tts/speech`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Session-Token": state.token,
        },
      body: JSON.stringify(speechBody),
        signal: ctrl.signal,
      });
      if (!res.ok) {
        let detail = "";
        try {
          const body = await res.json();
          detail = body.detail || "";
        } catch {}
        throw new Error(detail || `HTTP ${res.status}`);
      }
    return res;
  }

  function advanceTtsQueue(playId) {
    if (playId !== state.tts.playId) return;
    const q = state.tts.queue;
    if (!q || !q.length) {
      stopTts();
      return;
    }
    const next = state.tts.queueIndex + 1;
    if (next >= q.length) {
      stopTts(); // hide the bar when reading completes
      return;
    }
    state.tts.queueIndex = next;
    playTtsQueueItem(playId);
  }

  async function playTtsQueueItem(playId) {
    if (playId !== state.tts.playId) return;
    const q = state.tts.queue;
    const item = q && q[state.tts.queueIndex];
    if (!item) {
      stopTts();
      return;
    }
    // Bump so superseded part-skips exit cleanly without calling stopTts().
    const itemGen = (state.tts.itemGen = (state.tts.itemGen || 0) + 1);
    const stillCurrent = () =>
      playId === state.tts.playId && itemGen === state.tts.itemGen;
    const multi = !!(q && q.length > 1);
    // Tear down prior audio without clearing the queue / bumping playId.
    if (state.tts.abort) {
      try { state.tts.abort.abort(); } catch {}
      state.tts.abort = null;
    }
    if (state.tts.audio) {
      try {
        state.tts.audio.onended = null;
        state.tts.audio.onerror = null;
        state.tts.audio.pause();
        state.tts.audio.removeAttribute("src");
        state.tts.audio.load();
      } catch {}
      state.tts.audio = null;
    }
    if (state.tts.mediaSource && state.tts.mediaSource.readyState === "open") {
      try { state.tts.mediaSource.endOfStream(); } catch {}
    }
    state.tts.mediaSource = null;
    if (state.tts.objectUrl) {
      try { URL.revokeObjectURL(state.tts.objectUrl); } catch {}
      state.tts.objectUrl = null;
    }
    state.tts.playbackStarted = false;
    state.tts.paused = false;
    state.tts.label = item.label || "passage";
    setTtsBar({
      text: `Connecting… ${item.label || ""} (${(state.tts.queueIndex || 0) + 1}/${q.length})`,
      showStop: true,
      showRetry: false,
      // Keep part skip buttons visible while fetching the next chunk.
      showTransport: multi,
    });
    const ctrl = new AbortController();
    state.tts.abort = ctrl;
    const speechBody = {
      source: item.source || "official",
      chapter_id: item.chapterId,
      beat_id: item.beatId || null,
      from_here: false,
    };
    if (item.text) speechBody.text = item.text;
    const onEnded = () => advanceTtsQueue(playId);
    try {
      const res = await fetchTtsSpeech(speechBody, ctrl);
      if (!stillCurrent() || ctrl.signal.aborted) return;
      setTtsBar({
        text: `Starting playback… (${(state.tts.queueIndex || 0) + 1}/${q.length})`,
        showStop: true,
        showRetry: false,
        showTransport: multi,
      });
      if (canStreamMp3() && res.body) {
        try {
          await playStreamingMp3(res, ctrl, playId, onEnded);
          return;
        } catch (streamErr) {
          if (!stillCurrent() || ctrl.signal.aborted) return;
          // Never start a second concurrent reader after audio already began.
          if (state.tts.playbackStarted) {
            setTtsBar({
              text: "Stream interrupted. Pause/Restart, or Retry this chapter.",
              warn: true,
              showStop: true,
              showRetry: true,
              showTransport: true,
            });
            return;
          }
          const res2 = await fetchTtsSpeech(speechBody, ctrl);
          if (!stillCurrent() || ctrl.signal.aborted) return;
          await playBufferedMp3(res2, ctrl, playId, onEnded);
          return;
        }
      }
      await playBufferedMp3(res, ctrl, playId, onEnded);
    } catch (e) {
      if (!stillCurrent()) return;
      // Part-skip / Stop abort — do NOT clear the bar or queue here.
      // Stop already bumped playId; part-skip starts a newer itemGen.
      if (e && e.name === "AbortError") return;
      stopTts({ clearStatus: false, keepQueue: multi });
      setTtsBar({
        text: e.message || "Can't reach Kokoro. Is the PC TTS container running?",
        warn: true,
        showStop: false,
        showRetry: true,
        showTransport: false,
      });
    } finally {
      // Only clear if this invocation still owns the controller (not a newer part).
      if (stillCurrent() && state.tts.abort === ctrl) state.tts.abort = null;
    }
  }

  function splitProseForTts(text, maxChars = TTS_CHUNK_CHARS) {
    const t = String(text || "").replace(/\r\n/g, "\n").trim();
    if (!t) return [];
    if (t.length <= maxChars) return [t];
    const paras = t.split(/\n\n+/);
    const chunks = [];
    let buf = "";
    const flush = () => {
      if (buf) {
        chunks.push(buf);
        buf = "";
      }
    };
    const pushHard = (s) => {
      for (let i = 0; i < s.length; i += maxChars) {
        chunks.push(s.slice(i, i + maxChars));
      }
    };
    for (const p of paras) {
      if (!p) continue;
      if (!buf) {
        if (p.length <= maxChars) buf = p;
        else pushHard(p);
        continue;
      }
      if (buf.length + 2 + p.length <= maxChars) {
        buf += `\n\n${p}`;
      } else {
        flush();
        if (p.length <= maxChars) buf = p;
        else pushHard(p);
      }
    }
    flush();
    return chunks;
  }

  function expandTextToQueueItems({
    text,
    source,
    chapterId,
    beatId,
    baseLabel,
  }) {
    const parts = splitProseForTts(text);
    if (!parts.length) return [];
    return parts.map((part, i) => ({
      source: source || "official",
      chapterId,
      beatId: beatId || null,
      text: part,
      label: parts.length > 1
        ? `${baseLabel || "passage"} · part ${i + 1}/${parts.length}`
        : (baseLabel || "passage"),
    }));
  }

  /** Selection in Manuscript / Full Story prose, or cursor in draft segment. */
  function getReadAloudSelection() {
    const ta = $("f_segment");
    if (ta && document.activeElement === ta && state.chapterId && state.selectedBeatId) {
      const start = ta.selectionStart ?? 0;
      const fromHere = ta.value.slice(start).trim();
      if (!fromHere) return null;
      const beat = selectedBeat();
      return {
        kind: "draft",
        chapterId: state.chapterId,
        beatId: state.selectedBeatId,
        text: fromHere,
        continueAfter: false,
        label: beat && beat.label
          ? `segment from selection: ${beat.label}`
          : "segment from selection",
      };
    }

    const sel = window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) return null;
    const range = sel.getRangeAt(0);
    const node = range.startContainer;
    const el = node.nodeType === 1 ? node : node.parentElement;
    const prose = el && el.closest ? el.closest(".ms-prose, .full-story-prose") : null;
    if (!prose) return null;

    const section = prose.closest(".full-story-chapter, .ms-chapter");
    let chapterId = section && section.dataset ? section.dataset.chapter : null;
    if (!chapterId && section) {
      const readBtn = section.querySelector("[data-read]");
      chapterId = readBtn && readBtn.dataset.read;
    }
    if (!chapterId) return null;

    const fromSel = range.cloneRange();
    try {
      fromSel.setEndAfter(prose.lastChild || prose);
    } catch {
      fromSel.setEnd(prose, prose.childNodes.length);
    }
    // Prefer: selection start → end of this chapter's visible prose
    const textFromHere = fromSel.toString().replace(/\u00a0/g, " ").trim();
    if (!textFromHere) return null;

    const continueAfter = !!prose.closest("#fullStoryBody");
    const labelBtn = section && section.querySelector("[data-label]");
    const chLabel = (labelBtn && labelBtn.dataset.label) || "chapter";
    return {
      kind: "official",
      chapterId,
      beatId: null,
      text: textFromHere,
      continueAfter,
      label: `from selection (${chLabel})`,
    };
  }

  async function speakChapter({
    source,
    chapterId,
    beatId,
    label,
    fromHere,
    textOverride,
    continueAfter,
  }) {
    if (!state.storyId || !state.token || !chapterId) return;
    stopTts({ clearStatus: false });
    const req = {
      source,
      chapterId,
      beatId,
      label,
      fromHere: !!fromHere,
      textOverride: textOverride || null,
      continueAfter: !!continueAfter,
    };
    state.tts.lastRequest = req;

    setTtsBar({ text: "Preparing read-aloud…", showStop: true, showRetry: false });
    let queue = [];

    try {
      if (textOverride) {
        queue = expandTextToQueueItems({
          text: textOverride,
          source: source || "official",
          chapterId,
          beatId,
          baseLabel: label || "passage",
        });
        if (continueAfter && source === "official") {
          const data = await api(`/api/stories/${state.storyId}/manuscript`);
          const chapters = data.chapters || [];
          const start = chapters.find((c) => c.id === chapterId);
          const startOrder = start ? Number(start.sort_order) || 0 : 0;
          for (const c of chapters) {
            if (c.gap || !c.prose) continue;
            if ((Number(c.sort_order) || 0) <= startOrder) continue;
            const base = `chapter ${c.sort_order}${c.title ? `: ${c.title}` : ""}`;
            queue.push(...expandTextToQueueItems({
              text: c.prose,
              source: "official",
              chapterId: c.id,
              baseLabel: base,
            }));
          }
        }
      } else if (source === "official") {
        const data = await api(`/api/stories/${state.storyId}/manuscript`);
        const chapters = data.chapters || [];
        const start = chapters.find((c) => c.id === chapterId);
        if (!start || start.gap || !start.prose) {
          setTtsBar({
            text: "No saved prose to read.",
            warn: true,
            showStop: false,
            showRetry: false,
          });
          return;
        }
        const startOrder = Number(start.sort_order) || 0;
        const list = fromHere
          ? chapters.filter((c) => !c.gap && c.prose && (Number(c.sort_order) || 0) >= startOrder)
          : [start];
        for (const c of list) {
          const base = `chapter ${c.sort_order}${c.title ? `: ${c.title}` : ""}`;
          queue.push(...expandTextToQueueItems({
            text: c.prose,
            source: "official",
            chapterId: c.id,
            baseLabel: fromHere && c.id === chapterId
              ? (label || base)
              : base,
          }));
        }
      } else {
        // Draft / segment: load text from the editor when possible, else server beat.
        let draftText = "";
        if (beatId && $("f_segment") && state.selectedBeatId === beatId) {
          draftText = ($("f_segment").value || "").trim();
        }
        if (!draftText) {
          // Fall back to server-side beat load via empty text → API without text field.
          queue = [{
            source: "draft",
            chapterId,
            beatId: beatId || null,
            label: label || "passage",
          }];
        } else {
          queue = expandTextToQueueItems({
            text: draftText,
            source: "draft",
            chapterId,
            beatId,
            baseLabel: label || "passage",
          });
        }
      }
    } catch (e) {
      setTtsBar({
        text: e.message || "Could not load manuscript for read-aloud.",
        warn: true,
        showStop: false,
        showRetry: true,
      });
      return;
    }

    if (!queue.length) {
      setTtsBar({
        text: "Nothing to read aloud.",
        warn: true,
        showStop: false,
        showRetry: false,
      });
      return;
    }

    state.tts.queue = queue;
    state.tts.queueIndex = 0;
    const playId = state.tts.playId;
    await playTtsQueueItem(playId);
  }

  function rememberReadAloudSelection() {
    const hit = getReadAloudSelection();
    if (hit) state.tts.savedSelection = hit;
  }

  async function speakFromSelection() {
    const hit = getReadAloudSelection() || state.tts.savedSelection;
    if (!hit) {
      setTtsBar({
        text: "Select a place in the manuscript (or place the cursor in a segment), then try again.",
        warn: true,
        showStop: false,
        showRetry: false,
      });
      return;
    }
    state.tts.savedSelection = null;
    await speakChapter({
      source: hit.kind === "draft" ? "draft" : "official",
      chapterId: hit.chapterId,
      beatId: hit.beatId,
      label: hit.label,
      fromHere: false,
      textOverride: hit.text,
      continueAfter: hit.continueAfter,
    });
  }

  function toggleTtsPause() {
    const audio = state.tts.audio;
    if (!audio || !state.tts.playbackStarted) return;
    if (audio.paused || state.tts.paused) {
      if (state.tts.pausedAt) {
        state.tts.pausedTotal = (state.tts.pausedTotal || 0) + (Date.now() - state.tts.pausedAt);
        state.tts.pausedAt = null;
      }
      state.tts.paused = false;
      audio.play().catch(() => {});
    } else {
      state.tts.paused = true;
      state.tts.pausedAt = Date.now();
      audio.pause();
    }
    refreshTtsStatusBar();
  }

  function ttsSkipBack(seconds = 15) {
    const audio = state.tts.audio;
    if (!audio || !state.tts.playbackStarted) return;
    try {
      const t = Math.max(0, (audio.currentTime || 0) - seconds);
      audio.currentTime = t;
    } catch {}
  }

  function ttsSkipPart(delta) {
    const q = state.tts.queue;
    if (!q || q.length <= 1) return;
    const next = (state.tts.queueIndex || 0) + delta;
    if (next < 0 || next >= q.length) return;
    // Update index immediately so rapid clicks walk 1→13 without fetching each part.
    state.tts.queueIndex = next;
    state.tts.paused = false;
    state.tts.pausedAt = null;
    // Pause current audio while choosing a target part.
    if (state.tts.audio && !state.tts.audio.paused) {
      try { state.tts.audio.pause(); } catch {}
      state.tts.paused = true;
      state.tts.pausedAt = Date.now();
    }
    setTtsBar({
      text: `Part ${next + 1}/${q.length} — starting in 1s…`,
      showStop: true,
      showRetry: false,
      showTransport: true,
    });
    if (state.tts.skipTimer) clearTimeout(state.tts.skipTimer);
    const playId = state.tts.playId;
    const targetIndex = next;
    state.tts.skipTimer = setTimeout(() => {
      state.tts.skipTimer = null;
      if (playId !== state.tts.playId) return;
      if (!state.tts.queue || state.tts.queueIndex !== targetIndex) return;
      state.tts.paused = false;
      state.tts.pausedAt = null;
      playTtsQueueItem(playId);
    }, 1000);
  }

  function ttsRestart() {
    const last = state.tts.lastRequest;
    if (last) speakChapter(last);
  }

  function setBusy(busy) {
    state.aiBusy = busy;
    $("btnSend").disabled = busy;
    $("btnStop").disabled = !busy;
    $("chatInput").disabled = busy;
    $("btnClearChat").disabled = busy;
    if ($("btnWriteSegment")) $("btnWriteSegment").disabled = busy;
    if ($("btnContinueSegment")) $("btnContinueSegment").disabled = busy;
    if ($("btnWriteSegmentMobile")) $("btnWriteSegmentMobile").disabled = busy;
    if ($("btnContinueSegmentMobile")) $("btnContinueSegmentMobile").disabled = busy;
    if ($("btnSummarizeBeat")) $("btnSummarizeBeat").disabled = busy;
    $("aiStatusWrap").classList.toggle("busy", busy);
    syncApplyEnabled();
    syncRewriteSelectionBtn();
  }

  function chapterChatJob() {
    // Write: Send = chat help only; Draft / Continue / Apply revision change prose.
    return state.stage === "plan" ? "beat_plan_chat" : "write_segment_chat";
  }
  function chapterExtractJob() {
    return state.stage === "plan" ? "beat_plan_extract" : null;
  }

  async function loadStories() {
    const include = $("showInactive").checked;
    const data = await api("/api/stories" + (include ? "?include_inactive=true" : ""));
    state.stories = data.stories || [];
    const el = $("storyList");
    if (!state.stories.length) {
      el.innerHTML = `<div class="empty-state"><h3>No stories yet</h3><p class="note">Create a story with a password, or with no password for one-click unlock. Content stays encrypted on disk either way.</p></div>`;
      return;
    }
    el.innerHTML = state.stories.map((s) => `
      <article class="story-card" data-id="${s.id}" data-passwordless="${s.passwordless ? "1" : "0"}" data-list-name="${esc(s.display_label || s.list_label || "")}">
        <div class="lock-label"><span aria-hidden="true">▣</span> ${s.active ? (s.passwordless ? "No password" : "Locked") : "Inactive"}</div>
        <h3>${esc(s.display_label || "Locked story")}</h3>
        <div class="meta">${esc(s.created_at || "")}${s.active ? "" : " · inactive"}${s.passwordless && s.active ? " · one-click unlock" : ""}</div>
        <div class="actions">
          ${s.active
            ? `<button type="button" class="btn primary" data-act="unlock">${s.passwordless ? "Open" : "Unlock"}</button>
               <button type="button" class="btn" data-act="copy">Copy…</button>
               <button type="button" class="btn warn" data-act="delete">Delete…</button>`
            : `<button type="button" class="btn" data-act="reactivate">Reactivate</button>`}
        </div>
      </article>`).join("");
    el.querySelectorAll(".story-card").forEach((card) => {
      const u = card.querySelector('[data-act="unlock"]');
      const d = card.querySelector('[data-act="delete"]');
      const r = card.querySelector('[data-act="reactivate"]');
      const c = card.querySelector('[data-act="copy"]');
      if (u) {
        u.onclick = () => openUnlock(
          card.dataset.id,
          card.dataset.passwordless === "1",
          card.dataset.listName || "",
        );
      }
      if (c) c.onclick = () => openCopyModal(card.dataset.id, card.dataset.passwordless === "1");
      if (d) d.onclick = async () => {
        if (!confirm("Move this story to inactive? Nothing is erased.")) return;
        await api(`/api/stories/${card.dataset.id}`, { method: "DELETE" });
        await loadStories();
      };
      if (r) r.onclick = async () => {
        await api(`/api/stories/${card.dataset.id}/reactivate`, { method: "POST" });
        await loadStories();
      };
    });
  }

  function syncCopyPasswordMode() {
    const noPw = !!($("copyNoPassword") && $("copyNoPassword").checked);
    if ($("copyPwFields")) $("copyPwFields").classList.toggle("hidden", noPw);
    if ($("copyPw")) $("copyPw").disabled = noPw;
    if ($("copyPw2")) $("copyPw2").disabled = noPw;
  }

  function openCopyModal(storyId, passwordless) {
    state.copySourceId = storyId;
    state.copySourcePasswordless = !!passwordless;
    if ($("copySourcePw")) $("copySourcePw").value = "";
    if ($("copyPw")) $("copyPw").value = "";
    if ($("copyPw2")) $("copyPw2").value = "";
    if ($("copyNoPassword")) $("copyNoPassword").checked = !!passwordless;
    if ($("copyNotes")) $("copyNotes").checked = true;
    if ($("copyDrafts")) $("copyDrafts").checked = false;
    if ($("copyOfficial")) $("copyOfficial").checked = false;
    if ($("copyVersions")) $("copyVersions").checked = false;
    if ($("copyErr")) {
      $("copyErr").classList.add("hidden");
      $("copyErr").textContent = "";
    }
    const haveSession = !!(state.token && state.storyId === storyId);
    if ($("copySourcePwWrap")) {
      $("copySourcePwWrap").classList.toggle("hidden", !!passwordless || haveSession);
    }
    syncCopyPasswordMode();
    openModal("copyModal");
  }

  function closeCopyModal() {
    closeModal("copyModal");
    state.copySourceId = null;
  }

  async function runCopyFoundation() {
    const sourceId = state.copySourceId;
    if (!sourceId) return;
    const noPw = !!($("copyNoPassword") && $("copyNoPassword").checked);
    const haveSession = !!(state.token && state.storyId === sourceId);
    const sourcePw = (state.copySourcePasswordless || haveSession)
      ? ""
      : (($("copySourcePw") && $("copySourcePw").value) || "");
    if (!state.copySourcePasswordless && !haveSession && !sourcePw) {
      if ($("copyErr")) {
        $("copyErr").textContent = "Enter the password for the story you’re copying.";
        $("copyErr").classList.remove("hidden");
      }
      return;
    }
    const pw = noPw ? "" : (($("copyPw") && $("copyPw").value) || "");
    const pw2 = noPw ? "" : (($("copyPw2") && $("copyPw2").value) || "");
    if ($("copyErr")) {
      $("copyErr").classList.add("hidden");
      $("copyErr").textContent = "";
    }
    try {
      // Prefer active session token when this story is already unlocked.
      const headers = {};
      if (state.token && state.storyId === sourceId) {
        headers["X-Session-Token"] = state.token;
      }
      const data = await api(`/api/stories/${sourceId}/copy`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          password: noPw ? undefined : pw,
          password_confirm: noPw ? undefined : pw2,
          passwordless: noPw,
          source_password: state.copySourcePasswordless ? undefined : sourcePw,
          include_continuity_notes: !!( $("copyNotes") && $("copyNotes").checked ),
          include_drafts: !!( $("copyDrafts") && $("copyDrafts").checked ),
          include_official: !!( $("copyOfficial") && $("copyOfficial").checked ),
          include_versions: !!( $("copyVersions") && $("copyVersions").checked ),
        }),
      });
      closeCopyModal();
      await enterStory(data.id, data.session_token);
    } catch (e) {
      if ($("copyErr")) {
        $("copyErr").textContent = e.message || "Copy failed";
        $("copyErr").classList.remove("hidden");
      }
    }
  }

  async function openUnlock(id, passwordless = false, listName = "") {
    state.storyId = id;
    state.unlockPasswordless = !!passwordless;
    $("unlockPw").value = "";
    $("unlockPw").type = "password";
    $("unlockPw").classList.remove("is-invalid");
    $("unlockErr").classList.add("hidden");
    $("btnUnlockEye").setAttribute("aria-pressed", "false");
    $("btnUnlockEye").setAttribute("aria-label", "Show password");
    $("btnUnlockEye").title = "Show password";
    const nice = (listName || "").trim();
    if ($("unTitle")) {
      $("unTitle").textContent = nice && nice !== "Locked story"
        ? `Unlock · ${nice}`
        : "Unlock story";
    }
    if (passwordless) {
      // One-click unlock — no password prompt
      show("viewUnlock");
      $("unlockLabel").textContent = nice ? `Opening ${nice}…` : "Opening story…";
      $("unlockForm").classList.add("hidden");
      $("btnUnlock").disabled = true;
      try {
        await doUnlock("");
      } catch {
        $("unlockForm").classList.remove("hidden");
        $("btnUnlock").disabled = false;
        $("unlockLabel").textContent = "Could not open. Try again.";
      }
      return;
    }
    $("unlockLabel").textContent = "Password required before chat or fields appear.";
    $("unlockForm").classList.remove("hidden");
    $("btnUnlock").disabled = false;
    show("viewUnlock");
    setTimeout(() => $("unlockPw").focus(), 0);
  }

  async function doUnlock(forcedPassword) {
    $("unlockErr").classList.add("hidden");
    $("unlockPw").classList.remove("is-invalid");
    const password = forcedPassword != null ? forcedPassword : $("unlockPw").value;
    try {
      const data = await api(`/api/stories/${state.storyId}/unlock`, {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      await enterStory(state.storyId, data.session_token);
    } catch (e) {
      if (forcedPassword != null) throw e;
      $("unlockErr").textContent = "Wrong password";
      $("unlockErr").classList.remove("hidden");
      $("unlockPw").classList.add("is-invalid");
      $("unlockPw").focus();
      $("unlockPw").select();
    }
  }

  async function enterStory(storyId, token, opts = {}) {
    state.storyId = storyId;
    state.token = token;
    persistSession();
    setLockUi(true);
    show("viewStory");
    try {
      const s = await api("/api/settings");
      state.draftSelfReview = !!s.draft_self_review;
    } catch { /* keep prior */ }
    const tab = opts.tab || "intake";
    if (tab === "chapter" && opts.chapterId) {
      state.chapterId = opts.chapterId;
      state.chapterReturn = opts.chapterReturn || "outline";
      state.stage = opts.stage || "plan";
    }
    await switchTab(tab === "chapter" && !opts.chapterId ? "outline" : tab);
    startPolling();
    persistSession();
  }

  async function tryResumeSession() {
    const saved = readPersistedSession();
    if (!saved) return false;
    state.storyId = saved.storyId;
    state.token = saved.token;
    try {
      const s = await api(`/api/stories/${saved.storyId}/session`);
      if (!s.unlocked) {
        clearPersistedSession();
        state.token = null;
        return false;
      }
      try {
        await api(`/api/stories/${saved.storyId}/stay-unlocked`, { method: "POST" });
      } catch (_) { /* older servers / transient */ }
      await enterStory(saved.storyId, saved.token, {
        tab: saved.tab,
        chapterId: saved.chapterId,
        chapterReturn: saved.chapterReturn,
        stage: saved.stage,
      });
      return true;
    } catch (e) {
      if (e.status === 401) {
        clearPersistedSession();
        state.token = null;
      }
      // Network blip on boot: keep persisted token for a later retry, show list for now
      state.token = null;
      return false;
    }
  }

  async function loadListLabel() {
    if (!$("f_list_label") || !state.storyId) return;
    try {
      const data = await api("/api/stories?include_inactive=true");
      const me = (data.stories || []).find((s) => s.id === state.storyId);
      $("f_list_label").value = (me && (me.list_label || "")) || "";
    } catch {
      /* ignore */
    }
  }

  async function saveListLabel() {
    if (!$("f_list_label") || !state.storyId) return;
    try {
      await api(`/api/stories/${state.storyId}/list-label`, {
        method: "PUT",
        body: JSON.stringify({ list_label: $("f_list_label").value }),
      });
      setSave("Saved");
    } catch {
      setSave("Couldn't save");
    }
  }

  function scheduleListLabelSave() {
    setSave("Saving…");
    clearTimeout(state.listLabelTimer);
    state.listLabelTimer = setTimeout(saveListLabel, 1000);
  }

  async function loadCanon() {
    const c = await api(`/api/stories/${state.storyId}/canon`);
    const map = {
      working_title: "f_working_title",
      logline: "f_logline",
      tone: "f_tone",
      rating: "f_rating",
    };
    Object.entries(map).forEach(([k, id]) => {
      const el = $(id);
      if (el) el.value = c[k] || "";
    });
    await loadListLabel();
    if (c.working_title) $("brand").textContent = c.working_title;
    if ($("canonSavedAt")) {
      $("canonSavedAt").textContent = c.canon_saved_at
        ? `Canon saved ${c.canon_saved_at}`
        : "Autosave on edit · Save canon locks these four for AI packs.";
    }
    setSave("Saved");
    autogrowAll(document.getElementById("tabIntake"));
  }

  function scheduleCanonSave() {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveCanonFields, 1000);
  }

  async function saveCanonFields() {
    try {
      const patch = {
        working_title: $("f_working_title").value,
        logline: $("f_logline").value,
        tone: $("f_tone").value,
        rating: $("f_rating").value || null,
      };
      const c = await api(`/api/stories/${state.storyId}/canon`, {
        method: "PUT", body: JSON.stringify(patch),
      });
      if (c.working_title) $("brand").textContent = c.working_title;
      setSave("Saved");
    } catch { setSave("Couldn't save"); }
  }

  async function loadCast() {
    const data = await api(`/api/stories/${state.storyId}/characters`);
    const chars = data.characters || [];
    const list = $("charList");
    if (!chars.length) {
      list.innerHTML = `<p class="muted">No characters yet.</p>`;
      $("charSheet").innerHTML = `<p class="muted">Select or add a character.</p>`;
      return;
    }
    if (!state.selectedChar || !chars.find((c) => c.id === state.selectedChar)) {
      state.selectedChar = chars[0].id;
    }
    list.innerHTML = chars.map((c) => `
      <div class="list-item ${c.id === state.selectedChar ? "active" : ""}" data-id="${c.id}">
        ${esc(c.name || "Untitled")} · ${esc(c.role || "—")}
      </div>`).join("");
    list.querySelectorAll(".list-item").forEach((el) => {
      el.onclick = () => { state.selectedChar = el.dataset.id; loadCast(); };
    });
    const ch = chars.find((c) => c.id === state.selectedChar);
    const sheet = $("charSheet");
    sheet.innerHTML = `
      <div class="field">
        ${helpLabel("c_name", "Name", "Name", "Character identity.")}
        <input id="c_name" class="field-input" value="${esc(ch.name || "")}" />
      </div>
      <div class="field">
        ${helpLabel("c_nicknames", "Nicknames", "Nicknames", "Alternate names prose may use.")}
        <input id="c_nicknames" class="field-input" value="${esc(ch.nicknames || "")}" />
      </div>
      <div class="field">
        ${helpLabel("c_role", "Role", "Role", "Protagonist, antagonist, ally, mentor…")}
        <input id="c_role" class="field-input" value="${esc(ch.role || "")}" />
      </div>
      ${richFieldHtml({
        id: "c_personality",
        label: "Personality",
        helpTitle: "Personality",
        helpBody: "Baseline how they act and sound. “As of chapter N” evolution lives in Continuity after Save chapter.",
        expandTitle: "Personality",
        value: ch.personality,
        rows: 4,
        })}
        ${richFieldHtml({
          id: "c_relationships",
          label: "Relationships",
        helpTitle: "Relationships",
        helpBody: "How this person relates to other cast members — allies, rivalry, secrets, history.",
          expandTitle: "Relationships",
          value: ch.relationships,
        rows: 3,
        })}
      <div class="row" style="margin-top:0.5rem">
        <button type="button" class="btn warn" id="btnRemoveChar">Remove</button>
      </div>
      <p class="note"><strong>Add</strong> creates a person immediately. Fields autosave. Hand-fill or chat → Apply are equal. <strong>Remove</strong> deletes after confirm. Character evolution after chapters is on Continuity, not here.</p>`;
    const save = async () => {
      try {
        await api(`/api/stories/${state.storyId}/characters/${ch.id}`, {
          method: "PUT",
          body: JSON.stringify({
            name: $("c_name").value,
            nicknames: $("c_nicknames").value,
            role: $("c_role").value,
            personality: $("c_personality").value,
            relationships: $("c_relationships").value,
          }),
        });
        setSave("Saved");
      } catch { setSave("Couldn't save"); }
    };
    ["c_name", "c_nicknames", "c_role", "c_personality", "c_relationships"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        setSave("Saving…");
        clearTimeout(state.saveTimer);
        state.saveTimer = setTimeout(save, 1000);
        autogrow(el);
      });
      el.addEventListener("blur", save);
    });
    $("btnRemoveChar").onclick = async () => {
      if (!confirm("Remove this character?")) return;
      await api(`/api/stories/${state.storyId}/characters/${ch.id}`, { method: "DELETE" });
      state.selectedChar = null;
      await loadCast();
    };
    autogrowAll(sheet);
    await refreshMeter();
  }

  async function insertChapterAfter(afterSort) {
    const q = afterSort == null ? "" : `?after_sort=${encodeURIComponent(afterSort)}`;
    await api(`/api/stories/${state.storyId}/chapters${q}`, {
      method: "POST",
      body: "{}",
    });
    setSave("Saved");
    await loadOutline();
  }

  async function reorderChapter(chapterId, delta) {
    const data = await api(`/api/stories/${state.storyId}/chapters`);
    const chapters = data.chapters || [];
    const ids = chapters.map((c) => c.id);
    const i = ids.indexOf(chapterId);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= ids.length) return;
    const swapped = ids.slice();
    [swapped[i], swapped[j]] = [swapped[j], swapped[i]];
    await api(`/api/stories/${state.storyId}/chapters/reorder`, {
      method: "POST",
      body: JSON.stringify({ ordered_ids: swapped }),
    });
    setSave("Saved");
    await loadOutline();
  }

  async function loadOutline(opts = {}) {
    const data = await api(`/api/stories/${state.storyId}/chapters`);
    const chapters = data.chapters || [];
    const el = $("chapterList");
    if (!chapters.length) {
      el.innerHTML = `
        <p class="muted">No chapters yet.</p>
        <div class="insert-slot">
          <button type="button" class="btn" data-act="insert-start">+ Insert first chapter</button>
        </div>`;
      const start = el.querySelector('[data-act="insert-start"]');
      if (start) start.onclick = () => insertChapterAfter(null);
      return;
    }
    el.innerHTML = chapters.map((ch, idx) => {
      const statusBadge = ch.has_official
        ? `<span class="badge unlocked">Saved</span>`
        : `<span class="badge gap">Working</span>`;
      const hasWriting = !!(ch.has_writing || ch.has_official);
      const delBtn = hasWriting
        ? `<button type="button" class="btn warn" data-act="del" disabled title="Protected — this chapter has writing begun">Locked</button>`
        : `<button type="button" class="btn warn" data-act="del">Delete…</button>`;
      return `
      <div class="list-row" data-id="${ch.id}" data-has-writing="${hasWriting ? "1" : "0"}" data-saved="${ch.has_official ? "1" : "0"}">
        <div class="ch-collapsed-head">
          <button type="button" class="ch-title-btn" data-act="toggle">
            <span class="ch-chevron" aria-hidden="true">▸</span>
            <span>#${ch.sort_order} · ${esc(ch.title || "Untitled")}</span>
            ${statusBadge}
          </button>
          <div class="ch-collapsed-actions">
            <button type="button" class="btn" data-act="up" title="Move up" ${idx === 0 ? "disabled" : ""}>↑</button>
            <button type="button" class="btn" data-act="down" title="Move down" ${idx === chapters.length - 1 ? "disabled" : ""}>↓</button>
            <button type="button" class="btn primary" data-act="open">Open</button>
          </div>
        </div>
        <div class="body">
            <div class="field" style="margin:0">
            <label>#${ch.sort_order} Title</label>
              <input class="field-input" data-f="title" value="${esc(ch.title || "")}" />
          </div>
          <div class="field">
            ${helpLabel(null, "Purpose", "Purpose", "What this chapter is for — not scene-by-scene yet.")}
            <textarea class="field-input" rows="2" data-f="purpose" data-autogrow spellcheck="true" style="min-height:3.2rem;resize:vertical">${esc(ch.purpose || "")}</textarea>
          </div>
          <div class="field" style="margin:0">
            ${helpLabel(null, "Chapter summary (plan)", "Chapter summary", "Planned up front. Primary fuel when AI proposes beats. Refresh from prose later if the draft diverges.")}
            <textarea class="field-input" rows="3" data-f="summary" data-autogrow spellcheck="true" style="min-height:4rem;resize:vertical">${esc(ch.summary || "")}</textarea>
          </div>
          <div style="display:flex;gap:0.35rem;flex-wrap:wrap;margin-top:0.35rem;align-items:center">
            <button type="button" class="btn" data-act="refresh-summary" title="AI: rewrite this chapter’s Summary field from assembled segment prose (does not change Purpose)">Refresh summary from prose…</button>
            ${statusBadge}
          </div>
        </div>
        <div class="list-actions">
          <button type="button" class="btn" data-act="up" title="Move up" ${idx === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn" data-act="down" title="Move down" ${idx === chapters.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn primary" data-act="open">Open</button>
          ${delBtn}
        </div>
      </div>
      <div class="insert-slot">
        <button type="button" class="btn" data-act="insert" data-after="${ch.sort_order}">+ Insert chapter here</button>
      </div>`;
    }).join("");

    el.querySelectorAll(".list-row[data-id]").forEach((card) => {
      const id = card.dataset.id;
      card.querySelectorAll("[data-f]").forEach((input) => {
        const save = async () => {
          const patch = {};
          card.querySelectorAll("[data-f]").forEach((el2) => { patch[el2.dataset.f] = el2.value; });
          try {
            await api(`/api/stories/${state.storyId}/chapters/${id}`, {
              method: "PUT", body: JSON.stringify(patch),
            });
            setSave("Saved");
          } catch { setSave("Couldn't save"); }
        };
        input.addEventListener("input", () => {
          setSave("Saving…");
          clearTimeout(state.saveTimer);
          state.saveTimer = setTimeout(save, 1000);
          autogrow(input);
        });
        input.addEventListener("blur", save);
      });
      card.querySelectorAll('[data-act="up"]').forEach((up) => {
        up.onclick = () => reorderChapter(id, -1);
      });
      card.querySelectorAll('[data-act="down"]').forEach((down) => {
        down.onclick = () => reorderChapter(id, 1);
      });
      card.querySelectorAll('[data-act="open"]').forEach((btn) => {
        btn.onclick = () => openChapter(id, "outline");
      });
      const refresh = card.querySelector('[data-act="refresh-summary"]');
      if (refresh) {
        refresh.onclick = () => refreshChapterSummary(id, card);
      }
      const del = card.querySelector('[data-act="del"]');
      if (del && !del.disabled) {
        del.onclick = async () => {
          if (card.dataset.hasWriting === "1") {
            alert("This chapter has writing begun — it can’t be deleted. Clear or move the prose first if you truly need to remove it.");
            return;
          }
          if (!confirm("Delete this empty chapter (outline + beats only)?")) return;
          try {
          await api(`/api/stories/${state.storyId}/chapters/${id}`, { method: "DELETE" });
          await loadOutline();
          } catch (e) {
            alert(e.message || "Could not delete chapter");
          }
        };
      }
      const toggle = card.querySelector('[data-act="toggle"]');
      if (toggle) {
        toggle.onclick = () => card.classList.toggle("open");
      }
    });
    el.querySelectorAll('[data-act="insert"]').forEach((btn) => {
      btn.onclick = () => insertChapterAfter(Number(btn.dataset.after));
    });
    autogrowAll(el);
    // Only when opening the Outline tab — not after every reorder/save reload.
    if (opts.focusTodo) scrollOutlineToNextTodo(chapters);
  }

  /** Jump Outline to the first chapter not yet Saved; stay at top if all are done. */
  function scrollOutlineToNextTodo(chapters) {
    const work = document.querySelector(".work");
    const list = chapters || [];
    const next = list.find((ch) => !ch.has_official);
    document.querySelectorAll("#chapterList .list-row.next-todo").forEach((r) => {
      r.classList.remove("next-todo", "open");
    });
    if (!next) {
      if (work) work.scrollTop = 0;
      return;
    }
    const row = document.querySelector(`#chapterList .list-row[data-id="${CSS.escape(next.id)}"]`);
    if (!row) {
      if (work) work.scrollTop = 0;
      return;
    }
    row.classList.add("next-todo", "open");
    requestAnimationFrame(() => {
      row.scrollIntoView({ behavior: "smooth", block: "start", inline: "nearest" });
    });
  }

  async function refreshChapterSummary(chapterId) {
    setAiStatus("Refreshing chapter summary from prose…");
    try {
      await runJob(
        "refresh_chapter_summary",
        "Refresh this chapter’s outline summary from assembled segment prose. Return JSON with summary only — do not change purpose or title.",
        { silentUser: true, chapterIdOverride: chapterId },
      );
      // Re-open this chapter card so the updated Summary field is visible.
      await loadOutline();
      const card = document.querySelector(`.list-row[data-id="${chapterId}"]`);
      if (card) card.classList.add("open");
      setAiStatus("Chapter summary updated from prose (Purpose unchanged)");
    } catch (e) {
      setAiStatus(e.message || "Refresh summary failed");
    }
  }

  async function loadManuscript() {
    const data = await api(`/api/stories/${state.storyId}/manuscript`);
    const el = $("manuscriptList");
    const chapters = data.chapters || [];
    if (!chapters.length) {
      el.innerHTML = `<p class="muted">No chapters yet. Add from Outline or import.</p>`;
      return;
    }
    el.innerHTML = chapters.map((ch) => `
      <details class="ms-chapter">
        <summary>
          <strong>Ch ${ch.sort_order}</strong> ${esc(ch.title || "Untitled")}
          <span class="muted"> — ${ch.gap ? "Working" : esc(ch.preview || "")}</span>
        </summary>
        <div class="ms-body">
          ${ch.gap
            ? `<div class="ms-actions">
                 <button type="button" class="btn primary" data-open="${ch.id}">Open chapter</button>
               </div>
               <p class="ms-gap">Working — not saved yet (or no segments).</p>`
            : `<div class="ms-actions">
                 <button type="button" class="btn primary" data-edit="${ch.id}">Edit</button>
                 <button type="button" class="btn ms-action-secondary" data-read="${ch.id}" data-label="chapter ${ch.sort_order}">Read aloud</button>
                 <div class="ms-more-wrap">
                   <button type="button" class="btn ms-more-btn" aria-label="Chapter actions" aria-haspopup="true" aria-expanded="false">···</button>
                   <div class="ms-more-menu" role="menu">
                     <button type="button" role="menuitem" data-read="${ch.id}" data-label="chapter ${ch.sort_order}">Read aloud</button>
                   </div>
                 </div>
               </div>
               <div class="ms-prose md prose">${mdToHtml(ch.prose || "")}</div>`}
        </div>
      </details>`).join("");
    wireManuscriptChapterActions(el, "manuscript");
  }

  function wireManuscriptChapterActions(root, returnTab) {
    root.querySelectorAll("[data-open]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.open, returnTab);
    });
    root.querySelectorAll("[data-edit]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.edit, returnTab, "write");
    });
    root.querySelectorAll("[data-read]").forEach((b) => {
      b.onclick = () => {
        b.closest(".ms-more-menu")?.classList.remove("open");
        const fromHere = returnTab === "fullstory";
        const chapterId = b.dataset.read;
        const hit = getReadAloudSelection() || state.tts.savedSelection;
        if (hit && hit.kind === "official" && hit.chapterId === chapterId) {
          state.tts.savedSelection = null;
        speakChapter({
          source: "official",
            chapterId,
            label: fromHere
              ? `from selection (${b.dataset.label || "chapter"}) onward`
              : `from selection (${b.dataset.label || "chapter"})`,
            fromHere: false,
            textOverride: hit.text,
            continueAfter: fromHere,
          });
          return;
        }
        speakChapter({
          source: "official",
          chapterId,
          label: fromHere
            ? `from ${b.dataset.label || "chapter"} onward`
            : (b.dataset.label || "chapter"),
          fromHere,
        });
      };
    });
    root.querySelectorAll(".ms-more-btn").forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const menu = btn.nextElementSibling;
        const open = menu?.classList.toggle("open");
        btn.setAttribute("aria-expanded", open ? "true" : "false");
        root.querySelectorAll(".ms-more-menu.open").forEach((m) => {
          if (m !== menu) m.classList.remove("open");
        });
      };
    });
  }

  async function loadFullStory() {
    const data = await api(`/api/stories/${state.storyId}/manuscript`);
    const el = $("fullStoryBody");
    const chapters = data.chapters || [];
    const title = ($("brand") && $("brand").textContent) || "Story";
    if (!chapters.length) {
      el.innerHTML = `<p class="muted">No chapters yet. Add from Outline or import.</p>`;
      return;
    }
    const drafted = chapters.filter((ch) => !ch.gap && ch.prose).length;
    const parts = [
      `<h2 class="full-story-title">${esc(title)}</h2>`,
      `<p class="note" style="margin:0 0 1.25rem">${drafted} of ${chapters.length} chapter${chapters.length === 1 ? "" : "s"} saved</p>`,
    ];
    chapters.forEach((ch) => {
      const heading = `Chapter ${ch.sort_order}${ch.title ? `: ${ch.title}` : ""}`;
      if (ch.gap || !ch.prose) {
        parts.push(`
          <section class="full-story-chapter" data-chapter="${esc(ch.id)}">
            <h3>${esc(heading)}</h3>
            <div class="full-story-actions ms-actions">
              <button type="button" class="btn primary" data-open="${ch.id}">Open chapter</button>
            </div>
            <p class="full-story-gap">Working — not saved yet.</p>
          </section>`);
      } else {
        parts.push(`
          <section class="full-story-chapter" data-chapter="${esc(ch.id)}">
            <h3>${esc(heading)}</h3>
            <div class="full-story-actions ms-actions">
              <button type="button" class="btn primary" data-edit="${ch.id}">Edit</button>
              <button type="button" class="btn ms-action-secondary" data-read="${ch.id}" data-label="chapter ${ch.sort_order}" title="This chapter and all later saved chapters">Read aloud from here</button>
              <div class="ms-more-wrap">
                <button type="button" class="btn ms-more-btn" aria-label="Chapter actions" aria-haspopup="true" aria-expanded="false">···</button>
                <div class="ms-more-menu" role="menu">
                  <button type="button" role="menuitem" data-read="${ch.id}" data-label="chapter ${ch.sort_order}">Read aloud from here</button>
                </div>
              </div>
            </div>
            <div class="full-story-prose md prose">${mdToHtml(ch.prose || "")}</div>
          </section>`);
      }
    });
    el.innerHTML = parts.join("");
    wireManuscriptChapterActions(el, "fullstory");
  }

  function openExportModal() {
    const modal = $("exportModal");
    if (!modal) return;
    modal.classList.remove("hidden");
    modal.classList.add("open");
  }

  function closeExportModal() {
    const modal = $("exportModal");
    if (!modal) return;
    modal.classList.add("hidden");
    modal.classList.remove("open");
  }

  async function exportManuscript(format) {
    const fmt = format === "txt" || format === "pdf" || format === "md" ? format : "md";
    const labels = { txt: "Text", pdf: "PDF", md: "Markdown" };
    if (!confirm(
      `Export downloads your official manuscript as ${labels[fmt]} (plaintext leaves this device). Continue?`,
    )) return;
    try {
      const res = await fetch(`/api/stories/${state.storyId}/export.${fmt}`, {
        headers: { "X-Session-Token": state.token },
      });
      if (!res.ok) {
        let detail = "";
        try {
          const body = await res.json();
          detail = body.detail || "";
        } catch {}
        throw new Error(detail || `Export failed (${res.status})`);
      }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const m = /filename="([^"]+)"/.exec(cd);
      const name = (m && m[1]) || `story.${fmt}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      closeExportModal();
      setAiStatus(`Exported ${labels[fmt]}`);
    } catch (e) {
      alert(e.message || "Export failed");
    }
  }

  async function openChapter(chapterId, from, stage) {
    state.chapterId = chapterId;
    state.chapterReturn = from || "outline";
    state.stage = stage || "plan";
    await switchTab("chapter");
  }

  function chapterReturnTab() {
    const ret = state.chapterReturn;
    return ret === "manuscript" || ret === "fullstory" ? ret : "outline";
  }

  function chapterReturnLabel() {
    const tab = chapterReturnTab();
    if (tab === "manuscript") return "← Manuscript";
    if (tab === "fullstory") return "← Full Story";
    return "← Outline";
  }

  function leaveChapter() {
    return switchTab(chapterReturnTab());
  }

  function renderChapterCrumb(ch) {
    const crumb = $("crumb");
    if (!crumb) return;
    const meta = ch
      ? `Ch ${ch.sort_order}${ch.title ? ` · ${esc(ch.title)}` : ""}`
      : "Chapter";
    crumb.innerHTML =
      `<button type="button" class="crumb-back" id="btnCrumbBack">${chapterReturnLabel()}</button>` +
      `<span class="crumb-sep" aria-hidden="true"> · </span>` +
      `<span class="crumb-meta">${meta}</span>`;
    crumb.classList.remove("hidden");
    const btn = $("btnCrumbBack");
    if (btn) btn.onclick = () => { leaveChapter(); };
  }

  function setMdFieldMode(_key, _mode) {
    // Segment prose is always an edit surface (no Preview/Edit toggle in beat-first UI).
    renderDraftBackdrop();
    syncRewriteSelectionBtn();
  }

  function wireSegmentEditor() {
    const input = $("f_segment");
    if (!input || input.dataset.wired === "1") return;
    input.dataset.wired = "1";
    input.addEventListener("select", syncRewriteSelectionBtn);
    input.addEventListener("keyup", syncRewriteSelectionBtn);
    input.addEventListener("mouseup", syncRewriteSelectionBtn);
    input.addEventListener("focus", syncRewriteSelectionBtn);
    input.addEventListener("scroll", syncDraftBackdropScroll);
    input.addEventListener("input", () => {
      if (state.rewriteHighlight) clearRewriteHighlight();
      else renderDraftBackdrop();
      syncRewriteSelectionBtn();
      scheduleSegmentSave();
    });
    input.addEventListener("blur", saveSegmentProse);
    renderDraftBackdrop();
  }

  async function loadBeats() {
    if (!state.chapterId) return [];
    const data = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats`);
    state.beats = data.beats || data || [];
    if (!Array.isArray(state.beats)) state.beats = [];
    if (state.selectedBeatId && !state.beats.find((b) => b.id === state.selectedBeatId)) {
      state.selectedBeatId = null;
    }
    if (!state.selectedBeatId && state.beats.length) {
      state.selectedBeatId = state.beats[0].id;
    }
    return state.beats;
  }

  function selectedBeat() {
    return (state.beats || []).find((b) => b.id === state.selectedBeatId) || null;
  }

  /** First beat with empty prose; if all have prose, the last beat. */
  function pickDefaultWriteBeatId(beats) {
    const list = beats || [];
    if (!list.length) return null;
    const empty = list.find((b) => !(b.prose || "").trim());
    return (empty || list[list.length - 1]).id;
  }

  function renderBeatList() {
    const el = $("beatList");
    if (!el) return;
    const beats = state.beats || [];
    if (!beats.length) {
      el.innerHTML = `<p class="note" style="margin:0">No beats yet — chat → Apply, or + Add beat.</p>`;
      return;
    }
    el.innerHTML = beats.map((b, idx) => {
      const st = beatWritingStatus(b);
      const on = b.id === state.selectedBeatId ? " on" : "";
      return `
      <div class="beat-row${on}" data-beat-id="${b.id}">
        <div class="beat-ord">${idx + 1}</div>
        <div class="beat-body">
          <div class="field" style="margin:0">
            <div class="beat-label-row">
              <label>Label</label>
              <button type="button" class="badge ${st.cls} beat-status-badge" data-bact="goto-write" title="${esc(st.title)} — open Write segments">${esc(st.text)}</button>
            </div>
            <input class="field-input" data-bf="label" value="${esc(b.label || "")}" />
          </div>
          <div class="field" style="margin:0.35rem 0 0"><label>Brief</label>
            <textarea class="field-input" rows="2" data-bf="brief" data-autogrow spellcheck="true" style="min-height:3rem;resize:vertical">${esc(b.brief || "")}</textarea>
          </div>
          <div class="field" style="margin:0.35rem 0 0"><label>Notes <span class="note">(fine points — not used for Draft)</span></label>
            <textarea class="field-input" rows="2" data-bf="notes" data-autogrow spellcheck="true" style="min-height:2.5rem;resize:vertical" placeholder="Reminders to weave in later when you Keep going…">${esc(b.notes || "")}</textarea>
          </div>
        </div>
        <div class="list-actions">
          <button type="button" class="btn" data-bact="up" ${idx === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn" data-bact="down" ${idx === beats.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn warn" data-bact="del">Delete…</button>
        </div>
      </div>`;
    }).join("");

    el.querySelectorAll(".beat-row").forEach((row) => {
      const id = row.dataset.beatId;
      row.querySelectorAll("[data-bf]").forEach((input) => {
        const save = async () => {
          const patch = {};
          row.querySelectorAll("[data-bf]").forEach((el2) => { patch[el2.dataset.bf] = el2.value; });
          try {
            await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/${id}`, {
              method: "PUT", body: JSON.stringify(patch),
            });
            const beat = state.beats.find((x) => x.id === id);
            if (beat) Object.assign(beat, patch);
            setSave("Saved");
            renderBeatStrip();
            if (state.selectedBeatId === id) fillBeatWritePane();
          } catch { setSave("Couldn't save"); }
        };
        input.addEventListener("input", () => {
          setSave("Saving…");
          clearTimeout(state.saveTimer);
          state.saveTimer = setTimeout(save, 1000);
          autogrow(input);
        });
        input.addEventListener("blur", save);
      });
      const up = row.querySelector('[data-bact="up"]');
      const down = row.querySelector('[data-bact="down"]');
      const del = row.querySelector('[data-bact="del"]');
      const gotoWrite = row.querySelector('[data-bact="goto-write"]');
      if (up) up.onclick = () => reorderBeat(id, -1);
      if (down) down.onclick = () => reorderBeat(id, 1);
      if (gotoWrite) {
        gotoWrite.onclick = () => setStage("write", { beatId: id });
      }
      if (del) {
        del.onclick = async () => {
          const beat = state.beats.find((x) => x.id === id);
          const hasWriting = !!(
            ((beat && beat.prose) || "").trim() || ((beat && beat.summary) || "").trim()
          );
          if (hasWriting) {
            if (!confirm(
              "This beat has segment writing. Delete it anyway? This cannot be undone from Plan Apply.",
            )) return;
          } else if (!confirm("Delete this beat?")) {
      return;
    }
          await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/${id}`, {
            method: "DELETE",
          });
          if (state.selectedBeatId === id) state.selectedBeatId = null;
          await loadBeats();
          renderBeatList();
          renderBeatStrip();
          fillBeatWritePane();
          setSave("Saved");
        };
      }
    });
    autogrowAll(el);
    syncChapterSetupFold();
  }

  function fillChapterSetupField(ch) {
    const ta = $("planChapterSetup");
    if (!ta) return;
    const next = (ch && ch.setup) || "";
    if (document.activeElement === ta) return; // don't clobber mid-edit
    ta.value = next;
    autogrow(ta);
    syncChapterSetupFold();
  }

  /** Open Chapter setup when no beats yet; collapse once beats exist (user can still expand). */
  function syncChapterSetupFold() {
    const fold = $("chapterSetupFold");
    const status = $("chapterSetupStatus");
    const ta = $("planChapterSetup");
    if (!fold) return;
    const hasBeats = (state.beats || []).length > 0;
    const hasSetup = !!(ta && ta.value.trim());
    // Don't fight the user while they're typing inside the fold.
    const editingSetup = ta && document.activeElement === ta;
    if (!editingSetup) {
      fold.open = !hasBeats;
    }
    if (status) {
      status.textContent = hasSetup ? "Filled" : "Empty";
      status.className = `summary-fold-status badge ${hasSetup ? "unlocked" : "gap"}`;
    }
  }

  let chapterSetupTimer = null;
  function wireChapterSetupField() {
    const ta = $("planChapterSetup");
    if (!ta || ta.dataset.wired === "1") return;
    ta.dataset.wired = "1";
    const save = async () => {
      if (!state.storyId || !state.chapterId || !state.token) return;
      const setup = ta.value || "";
      try {
        const updated = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}`, {
          method: "PUT",
          body: JSON.stringify({ setup }),
        });
        if (state.chapterMeta && updated) {
          state.chapterMeta.setup = updated.setup != null ? updated.setup : setup;
        } else if (state.chapterMeta) {
          state.chapterMeta.setup = setup;
        }
        setSave("Saved");
      } catch {
        setSave("Couldn't save");
      }
    };
    ta.addEventListener("input", () => {
      setSave("Saving…");
      clearTimeout(chapterSetupTimer);
      chapterSetupTimer = setTimeout(save, 1000);
      autogrow(ta);
      const status = $("chapterSetupStatus");
      if (status) {
        const hasSetup = !!ta.value.trim();
        status.textContent = hasSetup ? "Filled" : "Empty";
        status.className = `summary-fold-status badge ${hasSetup ? "unlocked" : "gap"}`;
      }
    });
    ta.addEventListener("blur", () => {
      clearTimeout(chapterSetupTimer);
      save();
      syncChapterSetupFold();
    });
  }

  function scrollPlanBeatIntoView(beatId) {
    const id = beatId || state.selectedBeatId;
    if (!id) return;
    const row = document.querySelector(`#beatList .beat-row[data-beat-id="${CSS.escape(id)}"]`);
    if (!row) return;
    document.querySelectorAll("#beatList .beat-row.on").forEach((r) => {
      if (r !== row) r.classList.remove("on");
    });
    row.classList.add("on");
    // After plan pane is shown / layout settles.
    requestAnimationFrame(() => {
      row.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    });
  }

  /** Plan/Write beat progress: Finished = beat summary filled; Started = segment prose; else Not started. */
  function beatWritingStatus(b) {
    if ((b.summary || "").trim()) {
      return { cls: "unlocked", text: "Finished", title: "Beat summary filled" };
    }
    if ((b.prose || "").trim()) {
      return { cls: "gap", text: "Started", title: "Segment prose started; summary still empty" };
    }
    return { cls: "locked", text: "Not started", title: "No segment prose yet" };
  }

  function beatChipStatus(b) {
    const st = beatWritingStatus(b);
    if (st.text === "Finished") return { cls: "done", text: "done" };
    if (st.text === "Started") return { cls: "started", text: "started" };
    return { cls: "", text: "empty" };
  }

  function shortBeatLabel(label) {
    const t = String(label || "Beat").trim();
    return t.length > 18 ? `${t.slice(0, 16)}…` : t || "Beat";
  }

  function renderBeatStrip() {
    const el = $("beatStrip");
    if (!el) return;
    const beats = state.beats || [];
    if (!beats.length) {
      el.innerHTML = `<p class="note" style="margin:0">Add beats in Plan first.</p>`;
      return;
    }
    el.innerHTML = beats.map((b, idx) => {
      const st = beatChipStatus(b);
      const on = b.id === state.selectedBeatId;
      const statusText = on && !(b.prose || "").trim() ? "now" : st.text;
      const statusCls = on && !(b.prose || "").trim() ? "" : st.cls;
      return `<button type="button" class="beat-chip ${on ? "on" : ""}" data-beat-pick="${b.id}">
        <span class="n">${idx + 1}</span> ${esc(shortBeatLabel(b.label))}
        <span class="st ${statusCls}">${esc(statusText)}</span>
      </button>`;
    }).join("");
    el.querySelectorAll("[data-beat-pick]").forEach((btn) => {
      btn.onclick = () => selectBeat(btn.dataset.beatPick);
    });
  }

  async function selectBeat(beatId) {
    if (state.selectedBeatId && state.selectedBeatId !== beatId) {
      await saveSegmentProse();
    }
    state.selectedBeatId = beatId;
    renderBeatStrip();
    fillBeatWritePane();
    await refreshWorkingPreview();
  }

  function fillBeatWritePane() {
    const beat = selectedBeat();
    const labelEl = $("beatContextLabel");
    const briefEl = $("beatContextBrief");
    const notesWrap = $("beatContextNotesWrap");
    const notesEl = $("beatContextNotes");
    const proseEl = $("f_segment");
    const summaryEl = $("beatSummaryText");
    const statusEl = $("beatSummaryStatus");
    const fold = $("beatSummaryFold");
    if (!beat) {
      if (labelEl) labelEl.textContent = "—";
      if (briefEl) briefEl.textContent = "Select a beat to write.";
      if (notesWrap) notesWrap.classList.add("hidden");
      if (notesEl) notesEl.textContent = "";
      if (proseEl) proseEl.value = "";
      if (summaryEl) summaryEl.value = "";
      if (statusEl) {
        statusEl.textContent = "Not done";
        statusEl.className = "summary-fold-status badge gap";
      }
      if (fold) fold.classList.remove("is-done");
      return;
    }
    const idx = state.beats.findIndex((b) => b.id === beat.id);
    if (labelEl) labelEl.textContent = `${idx + 1}. ${beat.label || "Untitled beat"}`;
    if (briefEl) briefEl.textContent = beat.brief || "—";
    const notes = (beat.notes || "").trim();
    if (notesWrap && notesEl) {
      if (notes) {
        notesEl.textContent = notes;
        notesWrap.classList.remove("hidden");
      } else {
        notesEl.textContent = "";
        notesWrap.classList.add("hidden");
      }
    }
    if (proseEl) {
      proseEl.value = beat.prose || "";
      proseEl.style.height = "";
    }
    if (summaryEl) summaryEl.value = beat.summary || "";
    const done = !!(beat.summary || "").trim();
    if (statusEl) {
      statusEl.textContent = done ? "Done" : "Not done";
      statusEl.className = `summary-fold-status badge ${done ? "unlocked" : "gap"}`;
    }
    if (fold) fold.classList.toggle("is-done", done);
      renderDraftBackdrop();
    syncRewriteSelectionBtn();
  }

  function scheduleSegmentSave() {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveSegmentProse, 1000);
  }

  async function saveSegmentProse() {
    if (!state.chapterId || !state.selectedBeatId) return;
    const prose = ($("f_segment") && $("f_segment").value) || "";
    try {
      await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/${state.selectedBeatId}`, {
        method: "PUT",
        body: JSON.stringify({ prose }),
      });
      const beat = selectedBeat();
      if (beat) beat.prose = prose;
      setSave("Saved");
      renderBeatStrip();
      await refreshWorkingPreview();
    } catch { setSave("Couldn't save"); }
  }

  function scheduleBeatSummarySave() {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveBeatSummary, 1000);
  }

  async function saveBeatSummary() {
    if (!state.chapterId || !state.selectedBeatId) return;
    const summary = ($("beatSummaryText") && $("beatSummaryText").value) || "";
    try {
      await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/${state.selectedBeatId}`, {
        method: "PUT",
        body: JSON.stringify({ summary }),
      });
      const beat = selectedBeat();
      if (beat) beat.summary = summary;
      setSave("Saved");
      fillBeatWritePane();
    } catch { setSave("Couldn't save"); }
  }

  async function reorderBeat(beatId, delta) {
    const ids = state.beats.map((b) => b.id);
    const i = ids.indexOf(beatId);
    const j = i + delta;
    if (i < 0 || j < 0 || j >= ids.length) return;
    const swapped = ids.slice();
    [swapped[i], swapped[j]] = [swapped[j], swapped[i]];
    await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/reorder`, {
      method: "POST",
      body: JSON.stringify({ ordered_ids: swapped }),
    });
    await loadBeats();
    renderBeatList();
    renderBeatStrip();
    fillBeatWritePane();
    setSave("Saved");
  }

  async function addBeat() {
    if (!state.chapterId) return;
    const created = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats`, {
      method: "POST",
      body: JSON.stringify({ label: "", brief: "" }),
    });
    await loadBeats();
    if (created && created.id) state.selectedBeatId = created.id;
    renderBeatList();
    renderBeatStrip();
    fillBeatWritePane();
    setSave("Saved");
  }

  async function refreshWorkingPreview() {
    const el = $("workingChapterPreview");
    if (!el || !state.chapterId) return;
    let beats = state.beats || [];
    // Prefer server assembly when available
    try {
      const working = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/working`);
      if (working && (working.prose || working.segments)) {
        if (working.segments && working.segments.length) {
          el.innerHTML = working.segments.map((s, i) => {
            const prose = (s.prose || "").trim();
            if (!prose) {
              return `<p class="note"><strong>${i + 1} · ${esc(s.label || "Beat")}</strong> — not drafted yet</p>`;
            }
            return `<p class="note" style="margin-top:${i ? "0.65rem" : "0"}"><strong>${i + 1} · ${esc(s.label || "Beat")}</strong></p>
              <div class="md prose">${mdToHtml(prose)}</div>`;
          }).join("");
          return;
        }
        if (working.prose) {
          el.innerHTML = `<div class="md prose">${mdToHtml(working.prose)}</div>`;
          return;
        }
      }
    } catch {
      // assemble client-side
    }
    if (!beats.length) {
      el.innerHTML = `<p class="note" style="margin:0">No beats yet.</p>`;
      return;
    }
    el.innerHTML = beats.map((b, i) => {
      const prose = (b.prose || "").trim();
      if (!prose) {
        return `<p class="note"><strong>${i + 1} · ${esc(b.label || "Beat")}</strong> — not drafted yet</p>`;
      }
      return `<p class="note" style="margin-top:${i ? "0.65rem" : "0"}"><strong>${i + 1} · ${esc(b.label || "Beat")}</strong></p>
        <div class="md prose">${mdToHtml(prose)}</div>`;
    }).join("");
  }

  async function loadChapterWorkspace() {
    const chapterId = state.chapterId;
    if (!chapterId) return;
    const stillHere = () => state.tab === "chapter" && state.chapterId === chapterId;
    state.rewriteUndo = [];
    state.rewriteRedo = [];
    clearRewriteHighlight();
    syncRewriteUndoUi();
    wireSegmentEditor();
    wireChapterSetupField();
    const chapters = (await api(`/api/stories/${state.storyId}/chapters`)).chapters || [];
    if (!stillHere()) return;
    const ch = chapters.find((c) => c.id === chapterId);
    state.chapterMeta = ch || null;
    renderChapterCrumb(ch);
    const ret = chapterReturnTab();
    if ($("btnBackOutline")) $("btnBackOutline").classList.toggle("hidden", ret !== "outline");
    if ($("btnBackManuscript")) $("btnBackManuscript").classList.toggle("hidden", ret !== "manuscript");
    if ($("btnBackFullStory")) $("btnBackFullStory").classList.toggle("hidden", ret !== "fullstory");
    if ($("planChapterSummary")) {
      $("planChapterSummary").textContent = (ch && (ch.summary || "").trim())
        || "No chapter summary yet — add one on Outline (short intent). Use Chapter setup below for the full brief.";
    }
    fillChapterSetupField(ch);

    await loadBeats();
    if (!stillHere()) return;
    renderBeatList();
    renderBeatStrip();
    fillBeatWritePane();
    await refreshWorkingPreview();
    setStage(state.stage);
    const segEl = $("f_segment");
    if (segEl) segEl.style.height = "";
    autogrowAll($("tabChapter"));
  }

  function setStage(stage, opts = {}) {
    state.stage = stage;
    document.querySelectorAll("#stageTabs button").forEach((b) => {
      b.classList.toggle("on", b.dataset.stage === stage);
      b.setAttribute("aria-selected", b.dataset.stage === stage ? "true" : "false");
    });
    document.querySelectorAll(".chapter-path .step").forEach((s) => {
      s.classList.toggle("on", s.dataset.path === stage);
    });
    if ($("stagePlan")) {
    $("stagePlan").classList.toggle("hidden", stage !== "plan");
      $("stagePlan").classList.toggle("on", stage === "plan");
    }
    if ($("stageWrite")) {
    $("stageWrite").classList.toggle("hidden", stage !== "write");
      $("stageWrite").classList.toggle("on", stage === "write");
    }
    if (stage === "write") {
      const beats = state.beats || [];
      // Prefer explicit beatId, else keep the current selection (e.g. after Summarize
      // Apply reloads the workspace — do not jump to the next empty beat).
      const prefer =
        (opts.beatId && beats.some((b) => b.id === opts.beatId) && opts.beatId)
        || (state.selectedBeatId && beats.some((b) => b.id === state.selectedBeatId) && state.selectedBeatId)
        || null;
      const id = prefer || pickDefaultWriteBeatId(beats);
      if (id) {
        state.selectedBeatId = id;
        renderBeatStrip();
        fillBeatWritePane();
        refreshWorkingPreview().catch(() => {});
      }
    }
    if (stage === "plan") {
      // Keep the beat you were writing selected and scroll it into view on the list.
      if (opts.beatId && (state.beats || []).some((b) => b.id === opts.beatId)) {
        state.selectedBeatId = opts.beatId;
      }
      renderBeatList();
      scrollPlanBeatIntoView(state.selectedBeatId);
    }
    updateFieldsLabel();
    loadChat();
  }

  function setNotesDeltaBar(delta, { title, hint, buttonLabel } = {}) {
    const bar = $("notesDeltaBar");
    const preview = $("notesDeltaPreview");
    if (!bar || !preview) return;
    const text = (delta || "").trim();
    if (!text) {
      bar.classList.add("hidden");
      preview.textContent = "";
      return;
    }
    if ($("notesDeltaTitle")) {
      $("notesDeltaTitle").textContent = title || "Suggested Continuity update";
    }
    if ($("notesDeltaHint")) {
      $("notesDeltaHint").textContent = hint
        || "Review, then Apply — this writes rolling notes and character evolution.";
    }
    if ($("btnApplyNotesDelta")) {
      $("btnApplyNotesDelta").textContent = buttonLabel || "Apply Continuity update";
    }
    preview.textContent = text;
    bar.classList.remove("hidden");
  }

  function continuityProposalPreview(parsed) {
    if (!parsed || typeof parsed !== "object") return "";
    const notes = (parsed.rolling_notes || "").trim();
    const evo = Array.isArray(parsed.character_evolution) ? parsed.character_evolution : [];
    const evoLines = evo.map((item) => {
      const who = (item && (item.name || item.character_id)) || "Character";
      const text = (item && item.evolution) || "";
      return `• ${who}: ${text}`;
    }).join("\n");
    const newcomers = Array.isArray(parsed.new_characters) ? parsed.new_characters : [];
    const newLines = newcomers.map((item) => {
      const who = (item && item.name) || "Someone";
      const bits = [item.role, item.first_met].filter(Boolean).join(" — ");
      return bits ? `• ${who}: ${bits}` : `• ${who}`;
    }).join("\n");
    const parts = [];
    if (notes) parts.push(`Rolling notes:\n${notes}`);
    if (newLines) parts.push(`New cast to add:\n${newLines}`);
    if (evoLines) parts.push(`Character evolution:\n${evoLines}`);
    if (!parts.length) parts.push("(Empty Continuity update — Apply still clears the pending proposal.)");
    return parts.join("\n\n");
  }

  function offerContinuityProposal(parsed) {
    if (!parsed) return;
    state.pendingParsed = parsed;
    state.pendingJobType = "continuity_update";
    state.pendingNotesDelta = null;
    setNotesDeltaBar(continuityProposalPreview(parsed), {
      title: "Continuity update ready (from Save Chapter)",
      hint: "Apply writes rolling notes, character evolution, and any new cast members. Until then, Continuity stays as-is even though the chapter is in Manuscript.",
      buttonLabel: "Apply Continuity update",
    });
    setAiStatus("Saved to Manuscript — Apply Continuity update on this page");
  }

  function offerPendingNotesDelta(delta, { goContinuity = false } = {}) {
    const text = (delta || "").trim();
    state.pendingNotesDelta = text || null;
    if (state.pendingJobType === "continuity_update" && state.pendingParsed) {
      // Full Continuity proposal takes precedence over notes-only delta.
      return;
    }
    setNotesDeltaBar(state.pendingNotesDelta, {
      title: "Suggested rolling-notes update",
      hint: "Appends to rolling notes only (not character evolution).",
      buttonLabel: "Apply notes",
    });
    if (text && goContinuity) {
      setAiStatus("Summary saved — review suggested rolling-notes update on Continuity");
    }
  }

  async function applyPendingNotesDelta() {
    // Save Chapter Continuity proposal (notes + evolution)
    if (state.pendingJobType === "continuity_update" && state.pendingParsed) {
      try {
        const result = await applyPending();
        setNotesDeltaBar(null);
        const n = Array.isArray(result && result.created_ids) ? result.created_ids.length : 0;
        setAiStatus(
          n
            ? `Continuity applied — notes, evolution, and ${n} new cast member${n === 1 ? "" : "s"}`
            : "Continuity applied — rolling notes and character evolution saved",
        );
      } catch (e) {
        setAiStatus(e.message || "Continuity Apply failed");
      }
      return;
    }
    const delta = (state.pendingNotesDelta || "").trim();
    if (!delta) return;
    const current = $("f_rolling_notes").value || "";
    const next = current.trim()
      ? `${current.replace(/\s+$/, "")}\n\n${delta}`
      : delta;
    $("f_rolling_notes").value = next;
    autogrow($("f_rolling_notes"));
    try {
      await api(`/api/stories/${state.storyId}/continuity/notes`, {
        method: "PUT",
        body: JSON.stringify({ rolling_notes: next }),
      });
      state.pendingNotesDelta = null;
      setNotesDeltaBar(null);
      setSave("Saved");
      setAiStatus("Rolling notes updated");
    } catch {
      setSave("Couldn't save");
    }
  }

  async function loadContinuity() {
    const data = await api(`/api/stories/${state.storyId}/continuity`);
    $("f_rolling_notes").value = data.rolling_notes || "";
    autogrow($("f_rolling_notes"));
    // Restore the visible Apply banner. Do NOT wipe a pending Continuity proposal
    // with null pendingNotesDelta (that was hiding the bar right after Save Chapter).
    if (state.pendingJobType === "continuity_update" && state.pendingParsed) {
      setNotesDeltaBar(continuityProposalPreview(state.pendingParsed), {
        title: "Continuity update ready (from Save Chapter)",
        hint: "Apply writes rolling notes, character evolution, and any new cast members. Until then, Continuity stays as-is even though the chapter is in Manuscript.",
        buttonLabel: "Apply Continuity update",
      });
    } else {
      setNotesDeltaBar(state.pendingNotesDelta, {
        title: "Suggested rolling-notes update",
        hint: "Appends to rolling notes only (not character evolution).",
        buttonLabel: "Apply notes",
      });
    }

    const evo = data.character_evolution || {};
    const asOf = evo.as_of_label || evo.as_of_title || (
      evo.as_of_chapter_id
        ? `Chapter ${evo.as_of_sort_order || ""}`.trim()
        : null
    );
    if ($("evoAsOf")) {
      if (asOf) {
        $("evoAsOf").textContent = `As of end of ${asOf}`;
      } else if (state.pendingJobType === "continuity_update" && state.pendingParsed) {
        $("evoAsOf").textContent =
          "Chapter is saved — Apply the Continuity update above to write evolution here.";
      } else {
        $("evoAsOf").textContent =
          "No character evolution yet. After Save Chapter, Apply the Continuity update (or edit by hand).";
      }
    }
    const charsMap = evo.characters || {};
    const evoList = $("evoList");
    if (evoList) {
      let nameById = {};
      let castOrder = [];
      try {
        const cast = await api(`/api/stories/${state.storyId}/characters`);
        (cast.characters || []).forEach((c) => {
          nameById[c.id] = c.name;
          castOrder.push(c.id);
        });
      } catch { /* ignore */ }
      // Only current cast — hide orphan evolution keys (stale / hallucinated ids).
      const knownMap = {};
      castOrder.forEach((id) => {
        if (id in charsMap) knownMap[id] = charsMap[id];
      });
      const orphanCount = Object.keys(charsMap).filter((id) => !nameById[id]).length;
      if (orphanCount && (evo.as_of_chapter_id || Object.keys(knownMap).length)) {
        // Drop orphans from storage so they stay gone after refresh.
        api(`/api/stories/${state.storyId}/continuity/evolution`, {
          method: "PUT",
          body: JSON.stringify({
            as_of_chapter_id: evo.as_of_chapter_id || null,
            as_of_sort_order: evo.as_of_sort_order || null,
            as_of_title: evo.as_of_title || null,
            characters: knownMap,
          }),
        }).catch(() => {});
      }
      if (!castOrder.length) {
        evoList.innerHTML = `<p class="note" style="margin:0">No cast yet — add people on Cast first.</p>`;
      } else {
        evoList.innerHTML = castOrder.map((id) => {
          const text = knownMap[id] || "";
          const emptyNote = text
            ? ""
            : `<p class="note" style="margin:0.35rem 0 0">No evolution snapshot yet — will fill on next Continuity Apply, or edit here.</p>`;
          return `
          <div class="evo-card" data-evo-id="${esc(id)}">
            <strong>${esc(nameById[id] || "Character")}</strong>
            ${emptyNote}
            <textarea class="field-input" rows="3" data-evo="${esc(id)}" data-autogrow spellcheck="true" style="margin-top:0.35rem;min-height:4rem;resize:vertical">${esc(typeof text === "string" ? text : (text && text.text) || "")}</textarea>
          </div>`;
        }).join("");
        evoList.querySelectorAll("[data-evo]").forEach((ta) => {
          const charId = ta.dataset.evo;
      const save = async () => {
        try {
              const nextChars = { ...knownMap };
              nextChars[charId] = ta.value;
              await api(`/api/stories/${state.storyId}/continuity/evolution`, {
            method: "PUT",
                body: JSON.stringify({
                  as_of_chapter_id: evo.as_of_chapter_id || null,
                  as_of_sort_order: evo.as_of_sort_order || null,
                  as_of_title: evo.as_of_title || null,
                  characters: nextChars,
                }),
              });
              knownMap[charId] = ta.value;
          setSave("Saved");
            } catch {
              setSave("Couldn't save");
            }
      };
      ta.addEventListener("input", () => {
        setSave("Saving…");
        clearTimeout(state.saveTimer);
        state.saveTimer = setTimeout(save, 1000);
        autogrow(ta);
      });
      ta.addEventListener("blur", save);
    });
        autogrowAll(evoList);
      }
    }
  }

  async function loadAiLog() {
    const filter = $("aiLogFilter").value.trim();
    const q = filter ? `?thread_id=${encodeURIComponent(filter)}` : "";
    const data = await api(`/api/stories/${state.storyId}/ai-log${q}`);
    const items = data.interactions || [];
    $("aiLogList").innerHTML = items.length
      ? items.map((it) => `
        <details class="panel" style="padding:0.7rem;margin-bottom:0.5rem">
          <summary>${esc(it.job_type)} · ${it.ok ? "ok" : "fail"} · ${esc(it.created_at || "")}
            · ${it.latency_ms || "?"}ms · ttft ${it.ttft_ms || "—"}</summary>
          <p class="muted">thread ${esc(it.thread_id || "—")} · chapter ${esc(it.chapter_id || "—")}</p>
          <pre style="white-space:pre-wrap;font-size:0.8rem">${esc((it.response || "").slice(0, 6000))}</pre>
        </details>`).join("")
      : `<p class="muted">No AI interactions yet.</p>`;
  }

  function syncIdleSettingsUi() {
    const on = !!( $("s_idle_enabled") && $("s_idle_enabled").checked );
    if ($("s_idle_minutes")) $("s_idle_minutes").disabled = !on;
  }

  function fillModelSelect(models, selected) {
    const sel = $("s_ollama_model");
    if (!sel) return;
    const want = String(selected || "").trim();
    const list = Array.isArray(models) ? models.slice() : [];
    if (want && !list.includes(want)) list.unshift(want);
    sel.innerHTML = "";
    if (!list.length) {
      const opt = document.createElement("option");
      opt.value = want;
      opt.textContent = want || "(no models found — check URL / Refresh)";
      sel.appendChild(opt);
      return;
    }
    list.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (name === want) opt.selected = true;
      sel.appendChild(opt);
    });
    if (want) sel.value = want;
  }

  async function refreshOllamaModels({ quiet = false } = {}) {
    const sel = $("s_ollama_model");
    const hint = $("s_ollama_model_hint");
    const current = sel ? sel.value : "";
    const base = ($("s_ollama_url") && $("s_ollama_url").value || "").trim();
    const q = base ? `?base_url=${encodeURIComponent(base)}` : "";
    if (!quiet && $("settingsMsg")) $("settingsMsg").textContent = "Loading models…";
    try {
      const r = await api(`/api/ollama/models${q}`);
      fillModelSelect(r.models || [], current || r.ollama_model || "");
      if (hint) {
        hint.textContent = r.ok
          ? `${(r.models || []).length} model(s) from ${r.ollama_base_url}. Save after switching.`
          : `Couldn't list models (${r.error || "unreachable"}). Check the base URL.`;
      }
      if (!quiet && $("settingsMsg")) {
        $("settingsMsg").textContent = r.ok
          ? `Loaded ${(r.models || []).length} model(s)`
          : `Ollama unreachable (${r.error || "?"})`;
      }
      return r;
    } catch (e) {
      fillModelSelect([], current);
      if (hint) hint.textContent = "Couldn't list models — check the base URL / network.";
      if (!quiet && $("settingsMsg")) $("settingsMsg").textContent = e.message || "Failed to list models";
      return null;
    }
  }

  async function loadSettings() {
    const s = await api("/api/settings");
    $("s_ollama_url").value = s.ollama_base_url || "";
    fillModelSelect([], s.ollama_model || "");
    if ($("s_tts_url")) $("s_tts_url").value = s.tts_base_url || "";
    $("s_ollama_think").checked = !!s.ollama_think;
    state.draftSelfReview = !!s.draft_self_review;
    if ($("s_draft_self_review")) $("s_draft_self_review").checked = state.draftSelfReview;
    if ($("s_idle_enabled")) {
      $("s_idle_enabled").checked = s.idle_lock_enabled !== false;
    }
    if ($("s_idle_minutes")) {
      $("s_idle_minutes").value = String(s.idle_lock_minutes || 30);
    }
    syncThemeControls();
    syncIdleSettingsUi();
    const listed = await refreshOllamaModels({ quiet: true });
    fillModelSelect((listed && listed.models) || [], s.ollama_model || "");
  }

  function neighborParagraphContext(full, start, end, neighborParas = 3) {
    const beforeAll = full.slice(0, start);
    const afterAll = full.slice(end);
    const beforeParts = beforeAll.split(/\n\n+/);
    const afterParts = afterAll.split(/\n\n+/);
    const before = beforeParts.slice(-neighborParas).join("\n\n").trim();
    const after = afterParts.slice(0, neighborParas).join("\n\n").trim();
    return { before, after, selected: full.slice(start, end) };
  }

  function stripModelFences(text) {
    let t = String(text || "").trim();
    if (t.startsWith("```")) {
      t = t.replace(/^```(?:\w+)?\n?/, "").replace(/\n?```$/, "").trim();
    }
    return t;
  }

  function syncRewriteSelectionBtn() {
    const btn = $("btnRewriteSelection");
    const ta = $("f_segment");
    if (!btn || !ta) return;
    const hasSel = ta.selectionStart !== ta.selectionEnd
      && !!(ta.value.slice(ta.selectionStart, ta.selectionEnd).trim());
    btn.disabled = !!state.aiBusy;
    btn.classList.toggle("is-ready", hasSel && !state.aiBusy);
    btn.title = hasSel
        ? "Rewrite the selected passage"
      : "Select a passage in the segment, then click Rewrite selection…";
    syncRewriteUndoUi();
  }

  function syncRewriteUndoUi() {
    const canUndo = state.rewriteUndo.length > 0;
    const canRedo = state.rewriteRedo.length > 0;
    const bar = $("rewriteHighlightBar");
    if (bar) bar.classList.toggle("hidden", !canUndo && !canRedo);
    [
      ["btnUndoRewrite", canUndo],
      ["btnUndoRewrite2", canUndo],
      ["btnRedoRewrite", canRedo],
      ["btnRedoRewrite2", canRedo],
    ].forEach(([id, on]) => {
      const el = $(id);
      if (!el) return;
      el.disabled = !on;
      el.classList.toggle("hidden", id.endsWith("2") && !on && !canUndo && !canRedo);
      if (id.endsWith("2")) el.classList.toggle("hidden", !on && !(id.includes("Undo") ? canUndo : canRedo));
    });
    if ($("btnUndoRewrite2")) $("btnUndoRewrite2").classList.toggle("hidden", !canUndo);
    if ($("btnRedoRewrite2")) $("btnRedoRewrite2").classList.toggle("hidden", !canRedo);
  }

  function scrollDraftToOffset(ta, offset) {
    if (!ta) return;
    const style = window.getComputedStyle(ta);
    let lineHeight = parseFloat(style.lineHeight);
    if (!Number.isFinite(lineHeight) || lineHeight < 8) {
      const fs = parseFloat(style.fontSize) || 16;
      lineHeight = fs * 1.65;
    }
    const linesBefore = ta.value.slice(0, offset).split("\n").length - 1;
    const target = Math.max(0, linesBefore * lineHeight - ta.clientHeight * 0.28);
    ta.scrollTop = target;
    syncDraftBackdropScroll();
  }

  function renderDraftBackdrop() {
    const ta = $("f_segment");
    const backdrop = $("f_draft_backdrop");
    if (!ta || !backdrop) return;
    const text = ta.value || "";
    const hl = state.rewriteHighlight;
    const escHtml = (s) => String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
    if (!hl || hl.start == null || hl.end == null || hl.start >= hl.end) {
      backdrop.innerHTML = escHtml(text) + "\n";
      return;
    }
    const lo = Math.max(0, Math.min(hl.start, text.length));
    const hi = Math.max(lo, Math.min(hl.end, text.length));
    backdrop.innerHTML =
      escHtml(text.slice(0, lo)) +
      `<mark class="rewrite-mark">` + escHtml(text.slice(lo, hi)) + `</mark>` +
      escHtml(text.slice(hi)) +
      "\n";
  }

  function syncDraftBackdropScroll() {
    const ta = $("f_segment");
    const backdrop = $("f_draft_backdrop");
    if (!ta || !backdrop) return;
    backdrop.scrollTop = ta.scrollTop;
    backdrop.scrollLeft = ta.scrollLeft;
  }

  function clearRewriteHighlight() {
    state.rewriteHighlight = null;
    renderDraftBackdrop();
  }

  function markRewrittenRange(ta, start, end, message) {
    if (!ta) return;
    setMdFieldMode("draft", "edit");
    const lo = Math.max(0, Math.min(start, end));
    const hi = Math.max(lo, Math.min(ta.value.length, Math.max(start, end)));
    state.rewriteHighlight = { start: lo, end: hi };
    renderDraftBackdrop();
    try {
      ta.focus({ preventScroll: true });
    } catch { ta.focus(); }
    // Keep native selection too, but yellow mark stays even after blur.
    ta.setSelectionRange(lo, hi);
    scrollDraftToOffset(ta, lo);
    const wrap = $("draftEditorWrap");
    if (wrap) {
      wrap.classList.add("rewrite-flash");
      if (state.rewriteFlashTimer) clearTimeout(state.rewriteFlashTimer);
      state.rewriteFlashTimer = setTimeout(() => wrap.classList.remove("rewrite-flash"), 2200);
    }
    const msg = $("rewriteHighlightMsg");
    if (msg) msg.textContent = message || "Rewritten passage stays highlighted in yellow (even if you click away).";
    const bar = $("rewriteHighlightBar");
    if (bar) bar.classList.remove("hidden");
    syncRewriteUndoUi();
  }

  async function applyDraftProse(prose, { highlight, status, mode = "replace" } = {}) {
    await api(`/api/stories/${state.storyId}/ai/apply-prose`, {
      method: "POST",
      body: JSON.stringify({
        chapter_id: state.chapterId,
        beat_id: state.selectedBeatId,
        prose,
        mode,
      }),
    });
    const ta = $("f_segment");
    const beat = selectedBeat();
    let next = prose;
    if (mode === "append" && beat) {
      const prev = (beat.prose || "").replace(/\n+$/, "");
      const more = (prose || "").replace(/^\n+/, "");
      next = prev ? `${prev}\n\n${more}` : more;
    }
    if (ta) ta.value = next;
    if (beat) beat.prose = next;
    setSave("Saved");
    if (highlight) markRewrittenRange(ta, highlight.start, highlight.end, status);
    else renderDraftBackdrop();
    syncRewriteSelectionBtn();
  }

  async function undoRewrite() {
    if (!state.rewriteUndo.length || state.aiBusy) return;
    const ta = $("f_segment");
    const current = ta ? ta.value : "";
    const snap = state.rewriteUndo.pop();
    state.rewriteRedo.push({
      prose: current,
      highlight: snap.afterHighlight || snap.highlight,
    });
    await applyDraftProse(snap.prose, {
      highlight: snap.highlight,
      status: "Undo — original passage selected below.",
    });
    setAiStatus("Rewrite undone");
  }

  async function redoRewrite() {
    if (!state.rewriteRedo.length || state.aiBusy) return;
    const ta = $("f_segment");
    const current = ta ? ta.value : "";
    const snap = state.rewriteRedo.pop();
    state.rewriteUndo.push({
      prose: current,
      highlight: snap.highlight,
      afterHighlight: snap.highlight,
    });
    await applyDraftProse(snap.prose, {
      highlight: snap.highlight,
      status: "Redo — rewritten passage selected below.",
    });
    setAiStatus("Rewrite redone");
  }

  function openRewriteSelectionModal() {
    const ta = $("f_segment");
    if (!ta || ta.selectionStart === ta.selectionEnd || !ta.value.slice(ta.selectionStart, ta.selectionEnd).trim()) {
      setAiStatus("Select the passage to rewrite first (click-drag in the segment).");
      syncRewriteSelectionBtn();
      return;
    }
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    const selected = ta.value.slice(start, end);
    state.selectionRewrite = { start, end, selected };
    const quote = $("rewriteSelQuote");
    if (quote) {
      quote.textContent = selected.length > 1200
        ? `${selected.slice(0, 1200)}\n…`
        : selected;
    }
    if ($("rewriteSelFeedback")) $("rewriteSelFeedback").value = "";
    const modal = $("rewriteSelectionModal");
    if (modal) {
      modal.classList.remove("hidden");
      modal.classList.add("open");
    }
    setTimeout(() => $("rewriteSelFeedback") && $("rewriteSelFeedback").focus(), 0);
  }

  function closeRewriteSelectionModal() {
    const modal = $("rewriteSelectionModal");
    if (modal) {
      modal.classList.add("hidden");
      modal.classList.remove("open");
    }
  }

  async function runSelectionRewrite() {
    const fb = ($("rewriteSelFeedback") && $("rewriteSelFeedback").value || "").trim();
    if (!fb) {
      alert("Describe what should change in the selection.");
      return;
    }
    const sel = state.selectionRewrite;
    const ta = $("f_segment");
    if (!sel || !ta) return;
    // Re-read range in case draft changed; prefer saved range if text still matches
    let start = sel.start;
    let end = sel.end;
    if (ta.value.slice(start, end) !== sel.selected) {
      const idx = ta.value.indexOf(sel.selected);
      if (idx < 0) {
        alert("Selected text changed — select it again.");
        closeRewriteSelectionModal();
        return;
      }
      start = idx;
      end = idx + sel.selected.length;
    }
    const ctx = neighborParagraphContext(ta.value, start, end, 3);
    const message = [
      "Rewrite ONLY the SELECTED passage per FEEDBACK.",
      "Do not rewrite or echo BEFORE/AFTER. Return only the replacement text.",
      "",
      "=== BEFORE ===",
      ctx.before || "(start of draft)",
      "",
      "=== SELECTED ===",
      ctx.selected,
      "",
      "=== AFTER ===",
      ctx.after || "(end of draft)",
      "",
      "=== FEEDBACK ===",
      fb,
    ].join("\n");
    closeRewriteSelectionModal();
    state.selectionRewrite = { start, end, selected: ctx.selected, feedback: fb };
    await runJob("write_selection_rewrite", message, {
      silentUser: true,
      selectionRewrite: true,
    });
  }

  function looksLikeJsonBlob(text) {
    const t = String(text || "").trim();
    if (!t.startsWith("{") && !t.startsWith("[")) return false;
    if (t.length < 40) return false;
    try {
      JSON.parse(t);
      return true;
    } catch {
      // truncated / pretty-printed with trailing chatter
      return t.includes('":') && (t.match(/[{[]/g) || []).length > 2;
    }
  }

  function prettyJson(text) {
    const raw = String(text == null ? "" : text).trim();
    if (!raw) return "";
    try {
      return JSON.stringify(JSON.parse(raw), null, 2);
    } catch {
      // Try outermost object/array if model wrapped JSON in prose
      const startObj = raw.indexOf("{");
      const startArr = raw.indexOf("[");
      let start = -1;
      if (startObj >= 0 && startArr >= 0) start = Math.min(startObj, startArr);
      else start = Math.max(startObj, startArr);
      if (start >= 0) {
        const opener = raw[start];
        const closer = opener === "{" ? "}" : "]";
        const end = raw.lastIndexOf(closer);
        if (end > start) {
          try {
            return JSON.stringify(JSON.parse(raw.slice(start, end + 1)), null, 2);
          } catch { /* fall through */ }
        }
      }
      return raw;
    }
  }

  function parseExtractMessage(text) {
    const raw = String(text || "");
    const start = raw.indexOf("<<<EXTRACT_JSON>>>");
    const end = raw.indexOf("<<<END_EXTRACT_JSON>>>");
    if (start >= 0 && end > start) {
      const confirmation = raw.slice(0, start).trim() || "Updated the fields.";
      const json = prettyJson(raw.slice(start + "<<<EXTRACT_JSON>>>".length, end).trim());
      return { confirmation, json };
    }
    if (looksLikeJsonBlob(raw)) {
      return { confirmation: "Field update (raw response)", json: prettyJson(raw) };
    }
    return null;
  }

  function extractCardHtml(confirmation, jsonText) {
    return `<div class="bubble extract ai"><span class="who">AI</span>
      <div class="extract-summary">${esc(confirmation || "Updated the fields.")}</div>
      <details class="extract-payload">
        <summary>
          <span class="extract-chevron" aria-hidden="true">▼</span>
          <span>Extracted JSON</span>
        </summary>
        <pre class="extract-body">${esc(jsonText || "")}</pre>
      </details></div>`;
  }

  function bubbleHtml(role, text) {
    const who = role === "user" || role === "you" ? "You" : "AI";
    const cls = role === "user" || role === "you" ? "you" : "ai";
    const raw = text || "";
    if (role === "assistant" || role === "ai") {
      const extracted = parseExtractMessage(raw);
      if (extracted) return extractCardHtml(extracted.confirmation, extracted.json);
    }
    return `<div class="bubble ${cls}"><span class="who">${who}</span><div class="md">${mdToHtml(raw)}</div></div>`;
  }

  function isExtractJob(jobType) {
    return !!jobType && (
      jobType.endsWith("_extract")
      || jobType === "continuity_update"
      || jobType === "segment_summary"
      || jobType === "refresh_chapter_summary"
    );
  }

  function extractConfirmCopy(jobType) {
    if (jobType === "intake_extract") return "Updated the intake fields from our conversation.";
    if (jobType === "cast_extract") return "Updated the cast from our conversation.";
    if (jobType === "outline_extract") return "Updated chapter suggestions from our conversation.";
    if (jobType === "beat_plan_extract") return "Applied beats to the list.";
    if (jobType === "continuity_update") return "Updated rolling notes and character evolution.";
    if (jobType === "refresh_chapter_summary") return "Refreshed the chapter summary from prose.";
    return "Updated the fields from our conversation.";
  }

  async function maybeHandoff(toScope) {
    const sources = HANDOFF_CHAIN[toScope];
    if (!sources) return null;
    for (const from of sources) {
      const result = await api(`/api/stories/${state.storyId}/chat/handoff`, {
        method: "POST",
        body: JSON.stringify({ from_scope: from, to_scope: toScope }),
      });
      if (result.seeded) return result;
      if (result.reason === "target_not_empty") return result;
    }
    return null;
  }

  async function loadChat() {
    const scope = TAB_SCOPE[state.tab];
    const chatOn = !!scope;
    $("split").classList.toggle("chat-off", !chatOn);
    if (!chatOn) {
      setChatDrawer(false);
      return;
    }
    const label = scope === "chapter"
      ? `Chapter · ${state.stage === "plan" ? "beats" : "segment"}`
      : scope[0].toUpperCase() + scope.slice(1);
    $("chatScope").textContent = label;
    if ($("chatScopeMobile")) $("chatScopeMobile").textContent = label;
    if ($("mChipScope")) $("mChipScope").textContent = label;
    if ($("composeHint")) {
      $("composeHint").textContent = scope === "chapter"
        ? (state.stage === "plan"
          ? "Plan: write Chapter setup, then ask chat to draft beats from it → Apply beats to list."
          : "Write: chat helps with rewording/advice without changing the editor. Draft / Continue / Apply revision / Rewrite selection change prose.")
        : "Need more room? Expand chat pulls this panel over the form.";
    }
    updateFieldsLabel();
    syncMobileChrome();

    // Optional one-time seed from prior scopes — never after user cleared this scope.
    if (HANDOFF_CHAIN[scope] && !state.skipHandoffScopes[scope]) {
      await maybeHandoff(scope);
    }

    const q = scope === "chapter" && state.chapterId
      ? `?chapter_id=${encodeURIComponent(state.chapterId)}`
      : "";
    const data = await api(`/api/stories/${state.storyId}/chat/${scope}${q}`);
    const log = $("chatLog");
    log.innerHTML = (data.messages || []).length
      ? (data.messages || []).map((m) => bubbleHtml(m.role, m.content)).join("")
      : `<p class="note">No messages yet. Describe what you want — then use Apply below.</p>`;
    log.scrollTop = log.scrollHeight;
    state.lastChatScope = scope;
    syncApplyEnabled();
    await refreshMeter();
  }

  function appendBubble(role, text, { markdown = true } = {}) {
    const log = $("chatLog");
    if (log.querySelector(".note")) log.innerHTML = "";
    const who = role === "user" || role === "you" ? "You" : "AI";
    const cls = role === "user" || role === "you" ? "you" : "ai";
    const div = document.createElement("div");
    div.className = `bubble ${cls}`;
    const whoEl = document.createElement("span");
    whoEl.className = "who";
    whoEl.textContent = who;
    const body = document.createElement("div");
    body.className = "md";
    let raw = text || "";
    let quietStream = false; // accumulate text without dumping into the bubble
    if (markdown && raw) {
      body.innerHTML = mdToHtml(raw);
    } else {
      body.textContent = raw;
    }
    div.appendChild(whoEl);
    div.appendChild(body);
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    syncApplyEnabled();
    return {
      el: div,
      get textContent() { return raw; },
      set textContent(v) {
        raw = v == null ? "" : String(v);
        if (!quietStream) {
          // Plain while streaming so half-finished ** don't flicker
          body.textContent = raw;
          log.scrollTop = log.scrollHeight;
        }
      },
      finalize() {
        quietStream = false;
        if (looksLikeJsonBlob(raw)) {
          this.showExtract({
            confirmation: "Field update (raw response)",
            raw,
          });
          return;
        }
        body.className = "md";
        body.innerHTML = mdToHtml(raw);
        log.scrollTop = log.scrollHeight;
      },
      showProgress(label) {
        quietStream = true;
        div.className = "bubble extract ai";
        body.className = "extract-summary";
        body.textContent = label || "Working…";
        div.querySelectorAll("details").forEach((d) => d.remove());
        log.scrollTop = log.scrollHeight;
      },
      showExtract({ confirmation, raw: rawText, parsed, jsonText }) {
        quietStream = true;
        raw = rawText != null ? String(rawText) : raw;
        let pretty = "";
        if (jsonText) pretty = prettyJson(jsonText);
        else if (parsed && typeof parsed === "object") {
          try { pretty = JSON.stringify(parsed, null, 2); } catch { pretty = prettyJson(raw); }
        } else {
          pretty = prettyJson(raw);
        }
        // Rebuild the bubble so the expand control is unmistakable
        div.className = "bubble extract ai";
        div.innerHTML = "";
        const who2 = document.createElement("span");
        who2.className = "who";
        who2.textContent = "AI";
        const sum = document.createElement("div");
        sum.className = "extract-summary";
        sum.textContent = confirmation || "Updated the fields.";
        const details = document.createElement("details");
        details.className = "extract-payload";
        details.open = false;
        const summary = document.createElement("summary");
        summary.innerHTML = `<span class="extract-chevron" aria-hidden="true">▼</span><span>Extracted JSON</span>`;
        const pre = document.createElement("pre");
        pre.className = "extract-body";
        pre.textContent = pretty;
        details.appendChild(summary);
        details.appendChild(pre);
        div.appendChild(who2);
        div.appendChild(sum);
        div.appendChild(details);
        log.scrollTop = log.scrollHeight;
      },
    };
  }

  async function applyPending() {
    if (!state.pendingParsed || !state.pendingJobType) return;
    const appliedJob = state.pendingJobType;
    const applyChapterId = state.pendingChapterId || state.chapterId || null;
    let result;
    try {
      result = await api(`/api/stories/${state.storyId}/ai/apply`, {
      method: "POST",
      body: JSON.stringify({
        job_type: state.pendingJobType,
        parsed: state.pendingParsed,
        character_id: state.selectedChar || null,
          chapter_id: applyChapterId,
          beat_id: state.selectedBeatId || null,
      }),
    });
    } catch (e) {
      setAiStatus(e.message || "Apply failed");
      throw e;
    }
    state.pendingParsed = null;
    state.pendingJobType = null;
    state.pendingChapterId = null;
    $("applyBar").classList.add("hidden");
    if ($("btnApply")) $("btnApply").textContent = "Apply";
    const n = Array.isArray(result && result.result) ? result.result.length : null;
    if (appliedJob === "outline_extract" && n === 0) {
      setAiStatus("Apply ran but added no chapters — try Apply again or add by hand");
    } else if (appliedJob === "outline_extract" && n != null) {
      setAiStatus(`Outline updated (${n} chapter${n === 1 ? "" : "s"}) — Undo available`);
    } else if (appliedJob === "refresh_chapter_summary") {
      setAiStatus("Chapter summary updated from prose — Undo available");
    } else {
    setAiStatus("Fields updated — Undo available");
    }
    if (state.tab === "intake") await loadCanon();
    if (state.tab === "cast") {
      if (result && result.selected_id) state.selectedChar = result.selected_id;
      else if (result && result.created_ids && result.created_ids[0]) {
        state.selectedChar = result.created_ids[0];
      }
      await loadCast();
      const n = Array.isArray(result && result.created_ids) ? result.created_ids.length
        : (Array.isArray(result && result.result) ? result.result.length : 0);
      if (appliedJob === "cast_extract" && n > 1) {
        setAiStatus(`Cast updated — ${n} people on the list (tap a name to open each sheet)`);
      }
    }
    if (state.tab === "outline" || appliedJob === "refresh_chapter_summary" || appliedJob === "outline_extract") {
      await loadOutline();
    }
    if (state.tab === "continuity" || appliedJob === "continuity_update") await loadContinuity();
    if (state.tab === "chapter") await loadChapterWorkspace();
    await refreshMeter();
    return result;
  }

  async function runJob(jobType, message, opts = {}) {
    if (state.aiBusy) return;
    setBusy(true);
    state.pendingParsed = null;
    state.pendingProse = null;
    state.pendingJobType = jobType;
    state.pendingChapterId = opts.chapterIdOverride || state.chapterId || null;
    state.lastDoneWasCutoff = false;
    $("applyBar").classList.add("hidden");
    $("continueBar").classList.add("hidden");
    const extractMode = isExtractJob(jobType);
    // Extract prompts stay out of the visible chat — pack still gets them via the API
    if (!opts.silentUser && !extractMode) {
      appendBubble("user", message, { markdown: true });
    }
    const assistantEl = appendBubble("assistant", "", { markdown: false });
    if (extractMode) {
      assistantEl.showProgress("Extracting field updates…");
    }
    setAiStatus("Connecting to Ollama on your PC…");
    startElapsed("Connecting to Ollama on your PC…");

    const body = {
      message,
      job_type: jobType,
      character_id: state.selectedChar || null,
      chapter_id: opts.chapterIdOverride || state.chapterId || null,
      beat_id: opts.beatIdOverride || state.selectedBeatId || null,
    };
    const ctrl = new AbortController();
    state.abort = ctrl;

    try {
      const res = await fetch(`/api/stories/${state.storyId}/ai/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Session-Token": state.token,
        },
        body: JSON.stringify(body),
        signal: ctrl.signal,
      });
      if (!res.ok) {
        if (res.status === 401) {
          await sessionLostLocally(
            "Session ended during AI — unlock again. Often a server restart or idle lock.",
          );
          return;
        }
        throw new Error("AI request failed");
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop() || "";
        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data:")) continue;
          let ev;
          try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
          if (ev.event === "job") state.jobId = ev.job_id;
          if (ev.event === "meter") setMeter(ev.meter);
          if (ev.event === "status") {
            const phase = ev.phase;
            if (ev.detail) setAiStatus(ev.detail);
            if (phase === "connecting") startElapsed(ev.detail || "Connecting to Ollama on your PC…");
            else if (phase === "loading_model") {
              startElapsed("Loading model on PC… often 20–40s the first time after idle");
            } else if (phase === "generating") {
              const draftish = [
                "write_segment", "write_segment_continue", "write_segment_revise",
                "segment_summary",
              ].includes(jobType);
              if (jobType === "chapter_draft_review" || jobType === "write_segment_review") {
                startElapsed("Reviewing segment…");
              } else if (jobType === "write_selection_rewrite") startElapsed("Rewriting selection…");
              else startElapsed(draftish ? "Drafting…" : "Replying…");
              if (extractMode) assistantEl.showProgress("Extracting field updates…");
              if (opts.reviewMode) assistantEl.showProgress("Reviewing draft for continuity and sense…");
              if (opts.selectionRewrite) assistantEl.showProgress("Rewriting selection…");
            } else if (phase === "applying") {
              stopElapsed();
              setAiStatus("Checking response…");
              if (extractMode) assistantEl.showProgress("Checking extracted fields…");
            }
          }
          if (ev.event === "token") {
            if (opts.reviewMode || opts.selectionRewrite) {
              assistantEl.textContent += ev.text; // buffer; progress UI stays visible
            } else if (!extractMode) {
              assistantEl.textContent += ev.text;
              $("chatLog").scrollTop = $("chatLog").scrollHeight;
              if (opts.fillDraft && $("f_segment")) {
                $("f_segment").value = (opts.appendDraft ? ($("f_segment").value || "") : "") + assistantEl.textContent;
              }
            } else {
              assistantEl.textContent += ev.text; // keep raw for collapsed payload; UI stays on progress
            }
          }
          if (ev.event === "done") {
            stopElapsed();
            const finalText = ev.text || assistantEl.textContent;
            assistantEl.textContent = finalText;
            if (ev.eval_tps != null) {
              setAiStatus(`Done · ${ev.eval_tps} tok/s (eval)`);
            }
            if (ev.parsed) {
              state.pendingParsed = ev.parsed;
              state.pendingJobType = jobType;
              setAiStatus("Updating fields…");
              await applyPending();
              if (extractMode) {
                const card = ev.extract_card || {};
                assistantEl.showExtract({
                  confirmation: card.confirmation || extractConfirmCopy(jobType),
                  raw: finalText,
                  parsed: ev.parsed,
                  jsonText: card.json || "",
                });
                setAiStatus("Fields updated — Undo available");
              } else {
                assistantEl.finalize();
              }
            } else if (extractMode) {
              assistantEl.showExtract({
                confirmation: "Couldn't update fields — open to inspect the response.",
                raw: finalText,
              });
            } else if (jobType === "write_selection_rewrite") {
              const raw = stripModelFences(ev.text || assistantEl.textContent || "");
              const meta = state.selectionRewrite;
              const ta = $("f_segment");
              if (!meta || !ta || !raw) {
                assistantEl.showExtract({
                  confirmation: "Selection rewrite failed — nothing applied.",
                  raw: ev.text || "",
                });
                setAiStatus("Rewrite failed");
              } else if (raw.length > meta.selected.length * 8 + 800) {
                assistantEl.showExtract({
                  confirmation: "Rewrite looked like a full chapter — kept your original selection.",
                  raw,
                });
                setAiStatus("Rewrite rejected (too long)");
              } else {
                const beforeProse = ta.value;
                const next = beforeProse.slice(0, meta.start) + raw + beforeProse.slice(meta.end);
                const afterHighlight = { start: meta.start, end: meta.start + raw.length };
                state.rewriteUndo.push({
                  prose: beforeProse,
                  highlight: { start: meta.start, end: meta.end },
                  afterHighlight,
                });
                state.rewriteRedo = [];
                await applyDraftProse(next, {
                  highlight: afterHighlight,
                  status: "Rewritten passage stays yellow in the editor (even if you click away). Undo rewrite available.",
                });
                assistantEl.showExtract({
                  confirmation: "Selection rewritten — yellow mark stays on that passage. Undo rewrite is available.",
                  raw,
                });
                setAiStatus("Selection rewritten — yellow mark in editor");
              }
              state.selectionRewrite = null;
              syncRewriteSelectionBtn();
            } else if (jobType === "chapter_draft_review" || jobType === "write_segment_review") {
              state.pendingProse = stripModelFences(ev.text || "");
              await applyDraftProse(state.pendingProse, { mode: "replace" });
              await refreshWorkingPreview();
              renderBeatStrip();
              assistantEl.showExtract({
                confirmation: "Self-review complete — segment updated for continuity and sense.",
                raw: state.pendingProse,
              });
              setAiStatus("Self-review complete");
            } else if (jobType === "segment_summary") {
              const summary = stripModelFences(ev.text || "").trim();
              assistantEl.finalize();
              if (summary && state.selectedBeatId) {
                if ($("beatSummaryText")) $("beatSummaryText").value = summary;
                await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/beats/${state.selectedBeatId}`, {
                  method: "PUT",
                  body: JSON.stringify({ summary }),
                });
                const beat = selectedBeat();
                if (beat) beat.summary = summary;
                fillBeatWritePane();
                setSave("Saved");
                setAiStatus("Beat summary saved");
              } else {
                setAiStatus("Summary empty");
              }
            } else if (jobType === "refresh_chapter_summary") {
              assistantEl.finalize();
              if (ev.parsed && ev.parsed.summary != null) {
                // applied via applyPending when parsed present — already handled above
              } else {
                await loadOutline();
              }
              setAiStatus("Chapter summary refreshed");
            } else if (jobType === "continuity_update") {
              assistantEl.finalize();
              if (ev.parsed) {
                // applyPending already ran when parsed present
              } else if (ev.rolling_notes_delta || (ev.parsed && ev.parsed.rolling_notes)) {
                offerPendingNotesDelta(ev.rolling_notes_delta || ev.parsed.rolling_notes);
              }
              await loadContinuity();
              setAiStatus("Continuity update ready");
            } else if ([
              "write_segment", "write_segment_continue", "write_segment_revise",
            ].includes(jobType)) {
              state.pendingProse = ev.text || "";
              state.pendingJobType = jobType;
              assistantEl.finalize();
              const mode = jobType === "write_segment_continue" ? "append" : "replace";
              const ta = $("f_segment");
              const beforeProse = ta ? ta.value : ((selectedBeat() && selectedBeat().prose) || "");
              if (beforeProse && beforeProse !== (state.pendingProse || "")) {
                state.rewriteUndo.push({ prose: beforeProse, highlight: null });
                state.rewriteRedo = [];
                syncRewriteUndoUi();
              }
              await applyDraftProse(state.pendingProse, {
                  mode,
                status: mode === "append"
                  ? "Continuation applied — Undo rewrite restores the prior segment."
                  : "Segment replaced — Undo rewrite restores the prior segment.",
              });
              if ($("rewriteHighlightBar") && beforeProse) {
                $("rewriteHighlightBar").classList.remove("hidden");
                if ($("rewriteHighlightMsg")) {
                  $("rewriteHighlightMsg").textContent = mode === "append"
                    ? "Continuation applied. Undo rewrite restores the prior segment."
                    : "Segment replaced. Undo rewrite restores the prior segment.";
                }
              }
              await refreshWorkingPreview();
              renderBeatStrip();
              setAiStatus("Segment updated — Undo rewrite available");
              if (ev.meter && ev.meter.headroom_warning) {
                state.lastDoneWasCutoff = true;
                $("continueBar").classList.remove("hidden");
              }
              if (state.draftSelfReview && !opts.skipSelfReview && jobType !== "write_segment_revise") {
                state.pendingSelfReview = true;
              }
            } else {
              assistantEl.finalize();
              setAiStatus("Done");
            }
            if (ev.meter) setMeter(ev.meter);
          }
          if (ev.event === "error") {
            stopElapsed();
            const code = ev.error_code || "error";
            const detail = ev.detail || ev.text || "";
            if (code === "unreachable") {
              setAiStatus("Can't reach Ollama. Is it running on the PC?");
            } else if (code === "stopped") setAiStatus("Stopped.");
            else if (code === "no_think") {
              setAiStatus("This model doesn't support thinking — turn off Model thinking in Settings, then Save.");
            } else if (detail && detail !== code) {
              setAiStatus(`Error: ${code} — ${detail}`);
            } else setAiStatus(`Error: ${code}`);
          }
          if (ev.event === "status" && ev.phase === "connecting" && ev.detail) {
            setAiStatus(ev.detail);
          }
        }
      }
    } catch (e) {
      stopElapsed();
      if (typeof assistantEl.finalize === "function") assistantEl.finalize();
      if (e.name === "AbortError") setAiStatus("Stopped.");
      else setAiStatus(e.message || "Error");
    } finally {
      setBusy(false);
      state.abort = null;
      state.jobId = null;
      syncRewriteSelectionBtn();
      if (state.pendingSelfReview) {
        state.pendingSelfReview = false;
        setTimeout(() => {
          runJob(
            "write_segment_review",
            "Review the current segment for prop/wardrobe continuity, physically coherent action, natural dialogue, and fidelity to this beat’s plan. Return the full corrected segment prose only.",
            { silentUser: true, reviewMode: true, skipSelfReview: true },
          );
        }, 0);
      }
    }
  }

  async function switchTab(tab) {
    state.tab = tab;
    if (tab !== "chapter") {
      state.chapterId = null;
      $("crumb").classList.add("hidden");
    }
    document.querySelectorAll("#navTabs .nav-link[data-tab]").forEach((b) => {
      b.classList.toggle("on", b.dataset.tab === tab);
    });
    document.querySelectorAll("#moreMenu button[data-tab]").forEach((b) => {
      b.classList.toggle("on", b.dataset.tab === tab);
    });
    setMoreMenuOpen(false);
    const map = {
      intake: "tabIntake", cast: "tabCast", outline: "tabOutline",
      manuscript: "tabManuscript", fullstory: "tabFullStory", chapter: "tabChapter",
      continuity: "tabContinuity", ailog: "tabAilog", settings: "tabSettings",
    };
    Object.entries(map).forEach(([k, id]) => {
      $(id).classList.toggle("hidden", k !== tab);
    });
    if (tab === "intake") await loadCanon();
    if (tab === "cast") await loadCast();
    if (tab === "outline") await loadOutline({ focusTodo: true });
    if (tab === "manuscript") await loadManuscript();
    if (tab === "fullstory") await loadFullStory();
    if (tab === "chapter") await loadChapterWorkspace();
    if (tab === "continuity") await loadContinuity();
    if (tab === "ailog") await loadAiLog();
    if (tab === "settings") await loadSettings();
    updateFieldsLabel();
    if (TAB_SCOPE[tab]) await loadChat();
    else {
      $("split").classList.add("chat-off");
      setChatDrawer(false);
    }
    syncMobileChrome();
    persistSession();
  }

  async function returnToList({ notifyServer = false, reason = "" } = {}) {
    const storyId = state.storyId;
    const token = state.token;
    if (state.abort) {
      try { state.abort.abort(); } catch (_) { /* ignore */ }
    }
    state.token = null;
    clearPersistedSession();
    stopPolling();
    stopSessionHeartbeat();
    stopElapsed();
    $("idleModal").classList.add("hidden");
    $("idleModal").classList.remove("open");
    setLockUi(false);
    setSave("—");
    setMeter(null);
    state.pendingNotesDelta = null;
    setNotesDeltaBar(null);
    stopTts();
    setBusy(false);
    if (notifyServer && storyId) {
      try {
        await api(`/api/stories/${storyId}/lock`, {
          method: "POST",
          headers: token ? { "X-Session-Token": token } : {},
        });
      } catch (_) { /* already locked / stale */ }
    }
    show("viewList");
    await loadStories();
    if (reason) {
      const el = $("storyList");
      if (el) {
        const note = document.createElement("p");
        note.className = "note";
        note.style.marginTop = "0.75rem";
        note.textContent = reason;
        el.prepend(note);
      }
    }
  }

  /** Explicit Lock from the user — tell the server. */
  async function lockNow() {
    if (!state.storyId) return;
    await returnToList({ notifyServer: true });
  }

  /**
   * Session is gone on the server (restart, idle lock, or Lock on this token).
   * Clear local UI only — do not POST /lock (would not affect other devices anyway).
   */
  async function sessionLostLocally(reason) {
    await returnToList({
      notifyServer: false,
      reason: reason || "Session ended — unlock again to continue. (Server restart, Lock, or idle timeout.)",
    });
  }

  function stopSessionHeartbeat() {
    if (state.heartbeatTimer) clearInterval(state.heartbeatTimer);
    state.heartbeatTimer = null;
  }

  function startSessionHeartbeat() {
    stopSessionHeartbeat();
    state.heartbeatTimer = setInterval(() => {
      if (!state.token || !state.storyId) return;
      // Keep last_activity fresh during long AI streams / quiet reading.
      api(`/api/stories/${state.storyId}/stay-unlocked`, { method: "POST" }).catch(() => {});
    }, 60000);
  }

  function startPolling() {
    stopPolling();
    startSessionHeartbeat();
    state.pollTimer = setInterval(async () => {
      adoptPersistedToken();
      if (!state.token || !state.storyId) return;
      try {
        const s = await api(`/api/stories/${state.storyId}/session`);
        if (!s.unlocked) {
          // Another tab may have unlocked a newer token — adopt it before giving up.
          adoptPersistedToken();
          try {
            const again = await api(`/api/stories/${state.storyId}/session`);
            if (again.unlocked) return;
          } catch (_) { /* fall through */ }
          await sessionLostLocally();
          return;
        }
        if (s.needs_warning) {
          $("idleModal").classList.remove("hidden");
          $("idleModal").classList.add("open");
        }
      } catch (e) {
        // Only treat real auth failure as lock. Network blips while switching
        // apps must not bounce the writer to the list.
        if (e.status === 401) {
          adoptPersistedToken();
          try {
            const again = await api(`/api/stories/${state.storyId}/session`);
            if (again.unlocked) return;
          } catch (_) { /* fall through */ }
          await sessionLostLocally();
        }
      }
    }, 15000);
  }

  function stopPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = null;
  }

  function syncCreatePasswordMode() {
    const noPw = !!($("createNoPassword") && $("createNoPassword").checked);
    if ($("createPwFields")) $("createPwFields").classList.toggle("hidden", noPw);
    if ($("createNoPwWarn")) $("createNoPwWarn").classList.toggle("hidden", !noPw);
    if ($("createPw")) $("createPw").disabled = noPw;
    if ($("createPw2")) $("createPw2").disabled = noPw;
  }

  // Wire
  $("btnNew").onclick = () => {
    $("createPw").value = ""; $("createPw2").value = "";
    if ($("createNoPassword")) $("createNoPassword").checked = false;
    $("createErr").classList.add("hidden");
    syncCreatePasswordMode();
    show("viewCreate");
  };
  if ($("createNoPassword")) {
    $("createNoPassword").onchange = syncCreatePasswordMode;
  }
  $("btnCreateCancel").onclick = () => show("viewList");
  if ($("copyNoPassword")) $("copyNoPassword").onchange = syncCopyPasswordMode;
  if ($("btnCopyCancel")) $("btnCopyCancel").onclick = () => closeCopyModal();
  if ($("btnCopyGo")) $("btnCopyGo").onclick = () => runCopyFoundation();
  if ($("copyModal")) {
    $("copyModal").addEventListener("click", (e) => {
      if (e.target === $("copyModal")) closeCopyModal();
    });
  }
  $("btnUnlockCancel").onclick = () => show("viewList");
  $("showInactive").onchange = () => loadStories();

  $("btnCreate").onclick = async () => {
    try {
      const passwordless = !!($("createNoPassword") && $("createNoPassword").checked);
      const label = ($("createLabel") && $("createLabel").value || "").trim();
      const data = await api("/api/stories", {
        method: "POST",
        body: JSON.stringify(
          passwordless
            ? { passwordless: true, list_label: label || null }
            : {
                password: $("createPw").value,
                password_confirm: $("createPw2").value,
                passwordless: false,
                list_label: label || null,
              },
        ),
      });
      await enterStory(data.id, data.session_token);
      if (label) {
        if ($("f_list_label")) $("f_list_label").value = label;
        if ($("f_working_title") && !$("f_working_title").value) {
          $("f_working_title").value = label;
        }
        if (label) $("brand").textContent = label;
      }
    } catch (e) {
      $("createErr").textContent = e.message || "Could not create";
      $("createErr").classList.remove("hidden");
    }
  };

  $("unlockForm").onsubmit = (e) => {
    e.preventDefault();
    doUnlock();
  };
  $("btnUnlockEye").onclick = () => {
    const input = $("unlockPw");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    $("btnUnlockEye").setAttribute("aria-pressed", show ? "true" : "false");
    $("btnUnlockEye").setAttribute("aria-label", show ? "Hide password" : "Show password");
    $("btnUnlockEye").title = show ? "Hide password" : "Show password";
    input.focus();
  };

  $("btnLock").onclick = lockNow;
  $("btnIdleLock").onclick = lockNow;
  $("btnStay").onclick = async () => {
    await api(`/api/stories/${state.storyId}/stay-unlocked`, { method: "POST" });
    $("idleModal").classList.add("hidden");
    $("idleModal").classList.remove("open");
  };

  function openModal(id) {
    $(id).classList.remove("hidden");
    $(id).classList.add("open");
  }
  function closeModal(id) {
    $(id).classList.add("hidden");
    $(id).classList.remove("open");
  }

  $("btnSaveCanon").onclick = async () => {
    await saveCanonFields();
    const c = await api(`/api/stories/${state.storyId}/canon/save`, { method: "POST" });
    $("canonSavedAt").textContent = c.canon_saved_at ? `Canon saved ${c.canon_saved_at}` : "";
  };

  $("btnAddChar").onclick = async () => {
    const ch = await api(`/api/stories/${state.storyId}/characters`, { method: "POST", body: "{}" });
    state.selectedChar = ch.id;
    await loadCast();
  };

  $("btnAddChapter").onclick = async () => {
    await api(`/api/stories/${state.storyId}/chapters`, { method: "POST", body: "{}" });
    await loadOutline();
  };

  $("f_rolling_notes").addEventListener("input", () => {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(async () => {
      try {
        await api(`/api/stories/${state.storyId}/continuity/notes`, {
          method: "PUT",
          body: JSON.stringify({ rolling_notes: $("f_rolling_notes").value }),
        });
        setSave("Saved");
      } catch { setSave("Couldn't save"); }
    }, 1000);
  });

  async function draftSelectedSegment() {
    if (!state.selectedBeatId) {
      setAiStatus("Select a beat first");
      return;
    }
    const existing = ($("f_segment") && $("f_segment").value || "").trim();
    if (existing && !confirm("Replace this beat’s current prose with a fresh AI draft?")) return;
    await runJob("write_segment", "Write this beat’s segment from its plan. Fresh draft for this beat only.");
  }

  function openContinueDirectionModal() {
    if (!state.selectedBeatId) {
      setAiStatus("Select a beat first");
      return;
    }
    if ($("continueDirFeedback")) $("continueDirFeedback").value = "";
    const beat = selectedBeat();
    const notes = ((beat && beat.notes) || "").trim();
    const notesWrap = $("continueDirNotesWrap");
    const notesEl = $("continueDirNotes");
    if (notesWrap && notesEl) {
      if (notes) {
        notesEl.textContent = notes;
        notesWrap.classList.remove("hidden");
      } else {
        notesEl.textContent = "";
        notesWrap.classList.add("hidden");
      }
    }
    const modal = $("continueDirectionModal");
    if (modal) {
      modal.classList.remove("hidden");
      modal.classList.add("open");
    }
    setTimeout(() => $("continueDirFeedback") && $("continueDirFeedback").focus(), 0);
  }

  function closeContinueDirectionModal() {
    const modal = $("continueDirectionModal");
    if (modal) {
      modal.classList.add("hidden");
      modal.classList.remove("open");
    }
  }

  async function continueSelectedSegment() {
    openContinueDirectionModal();
  }

  async function runContinueWithDirection() {
    if (!state.selectedBeatId) {
      setAiStatus("Select a beat first");
      return;
    }
    const direction = ($("continueDirFeedback") && $("continueDirFeedback").value || "").trim();
    closeContinueDirectionModal();
    let message = "Continue this segment from where it left off. Do not restart.";
    if (direction) {
      message =
        "Continue this segment from where it left off. Do not restart.\n\n" +
        "Direction for this continuation:\n" + direction;
    }
    await runJob("write_segment_continue", message);
  }

  if ($("btnAddBeat")) $("btnAddBeat").onclick = () => addBeat();
  if ($("btnBackPlan")) $("btnBackPlan").onclick = () => setStage("plan");
  if ($("btnNextWrite")) $("btnNextWrite").onclick = () => setStage("write");
  document.querySelectorAll("#stageTabs button").forEach((b) => {
    b.onclick = () => setStage(b.dataset.stage);
  });
  if ($("btnBackOutline")) $("btnBackOutline").onclick = () => leaveChapter();
  if ($("btnBackManuscript")) $("btnBackManuscript").onclick = () => leaveChapter();
  if ($("btnBackFullStory")) $("btnBackFullStory").onclick = () => leaveChapter();
  if ($("btnCancelChapter")) $("btnCancelChapter").onclick = () => leaveChapter();

  if ($("btnWriteSegment")) $("btnWriteSegment").onclick = () => draftSelectedSegment();
  if ($("btnWriteSegmentMobile")) $("btnWriteSegmentMobile").onclick = () => draftSelectedSegment();
  if ($("btnContinueSegment")) $("btnContinueSegment").onclick = () => continueSelectedSegment();
  if ($("btnContinueSegmentMobile")) $("btnContinueSegmentMobile").onclick = () => continueSelectedSegment();
  if ($("btnContinueDirGo")) $("btnContinueDirGo").onclick = () => runContinueWithDirection();
  if ($("btnContinueDirCancel")) $("btnContinueDirCancel").onclick = () => closeContinueDirectionModal();
  if ($("continueDirectionModal")) {
    $("continueDirectionModal").addEventListener("click", (e) => {
      if (e.target === $("continueDirectionModal")) closeContinueDirectionModal();
    });
  }
  if ($("btnRewriteSelection")) {
    $("btnRewriteSelection").onclick = () => openRewriteSelectionModal();
  }
  if ($("btnRewriteSelCancel")) {
    $("btnRewriteSelCancel").onclick = () => closeRewriteSelectionModal();
  }
  if ($("btnRewriteSelGo")) {
    $("btnRewriteSelGo").onclick = () => runSelectionRewrite();
  }
  if ($("rewriteSelectionModal")) {
    $("rewriteSelectionModal").addEventListener("click", (e) => {
      if (e.target === $("rewriteSelectionModal")) closeRewriteSelectionModal();
    });
  }
  ["btnUndoRewrite", "btnUndoRewrite2"].forEach((id) => {
    if ($(id)) $(id).onclick = () => undoRewrite();
  });
  ["btnRedoRewrite", "btnRedoRewrite2"].forEach((id) => {
    if ($(id)) $(id).onclick = () => redoRewrite();
  });
  syncRewriteSelectionBtn();
  $("btnContinue").onclick = () => {
    $("continueBar").classList.add("hidden");
    continueSelectedSegment();
  };

  function openPasteSegment() {
    $("pasteProse").value = ($("f_segment") && $("f_segment").value) || "";
    openModal("pasteModal");
  }
  if ($("btnPasteSegment")) $("btnPasteSegment").onclick = openPasteSegment;
  if ($("btnPasteSegmentMobile")) $("btnPasteSegmentMobile").onclick = openPasteSegment;

  if ($("beatSummaryText")) {
    $("beatSummaryText").addEventListener("input", () => {
      scheduleBeatSummarySave();
      autogrow($("beatSummaryText"));
    });
    $("beatSummaryText").addEventListener("blur", saveBeatSummary);
  }
  if ($("btnSummarizeBeat")) {
    $("btnSummarizeBeat").onclick = () => {
      if (!state.selectedBeatId) {
        setAiStatus("Select a beat first");
        return;
      }
      const prose = ($("f_segment") && $("f_segment").value || "").trim();
      if (!prose) {
        setAiStatus("Draft the segment before summarizing");
        return;
      }
      runJob("segment_summary", "Write a short segment summary of this beat’s prose for the next beat’s context pack.");
    };
  }

  /* Mobile Write ··· menu */
  if ($("btnWriteMore") && $("writeMoreMenu")) {
    $("btnWriteMore").onclick = (e) => {
      e.stopPropagation();
      const open = $("writeMoreMenu").classList.toggle("open");
      $("btnWriteMore").setAttribute("aria-expanded", open ? "true" : "false");
    };
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".m-write-menu-wrap")) {
        $("writeMoreMenu").classList.remove("open");
      }
    });
  }
  const closeWriteMenu = () => $("writeMoreMenu")?.classList.remove("open");
  if ($("btnReadDraftMenu")) {
    $("btnReadDraftMenu").onclick = () => { closeWriteMenu(); $("btnReadDraft")?.click(); };
  }
  if ($("btnRewriteSelectionMenu")) {
    $("btnRewriteSelectionMenu").onclick = () => { closeWriteMenu(); openRewriteSelectionModal(); };
  }
  if ($("btnContinueDraftMenu")) {
    $("btnContinueDraftMenu").onclick = () => { closeWriteMenu(); continueSelectedSegment(); };
  }
  if ($("btnPreviewChapterMenu")) {
    $("btnPreviewChapterMenu").onclick = () => {
      closeWriteMenu();
      const fold = $("workingChapterFold");
      if (fold) fold.open = true;
      refreshWorkingPreview();
    };
  }
  if ($("btnVersionsMenu")) {
    $("btnVersionsMenu").onclick = () => { closeWriteMenu(); $("btnVersions")?.click(); };
  }
  if ($("btnCancelChapterMenu")) {
    $("btnCancelChapterMenu").onclick = () => { closeWriteMenu(); $("btnCancelChapter")?.click(); };
  }
  if ($("btnEditPlanMenu")) {
    $("btnEditPlanMenu").onclick = () => { closeWriteMenu(); setStage("plan"); };
  }
  if ($("btnReadFullStory")) {
    $("btnReadFullStory").onclick = async () => {
      const body = $("fullStoryBody");
      const text = (body && body.innerText || "").trim();
      if (!text) {
        setTtsBar({ text: "Nothing to read yet.", warn: true, showStop: false, showRetry: false });
        return;
      }
      const data = await api(`/api/stories/${state.storyId}/manuscript`);
      const first = (data.chapters || []).find((c) => !c.gap && c.id);
      if (!first) {
        setTtsBar({ text: "No official chapters to read.", warn: true, showStop: false, showRetry: false });
        return;
      }
      speakChapter({
        source: "official",
        chapterId: first.id,
        label: "full story (from Ch 1)",
        fromHere: true,
      });
    };
  }
  if ($("btnReadFsSelection")) {
    $("btnReadFsSelection").onclick = () => speakFromSelection();
  }
  if ($("btnReadMsSelection")) {
    $("btnReadMsSelection").onclick = () => speakFromSelection();
  }
  $("btnPasteCancel").onclick = () => closeModal("pasteModal");
  $("btnPasteSave").onclick = async () => {
    if ($("f_segment")) $("f_segment").value = $("pasteProse").value;
    await saveSegmentProse();
    closeModal("pasteModal");
  };

  async function saveChapterOfficial() {
    await saveSegmentProse();
    await saveBeatSummary();
    const msg = (t) => {
      if ($("saveChapterMsg")) $("saveChapterMsg").textContent = t;
      if ($("saveChapterMsgMobile")) $("saveChapterMsgMobile").textContent = t;
    };
    msg("Saving chapter…");
    try {
      const res = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/save`, {
        method: "POST",
      });
      msg("Saved to Manuscript");
        await switchTab("continuity");
      if (res.continuity_proposal) {
        // Continuity has no chat column — surface Apply on this page (not the hidden chat applyBar).
        offerContinuityProposal(res.continuity_proposal);
        await loadContinuity();
      } else if (res.continuity_error) {
        setAiStatus(
          `Saved to Manuscript — Continuity AI failed (${res.continuity_error}). Edit notes by hand, or retry from AI log.`,
        );
        setNotesDeltaBar(
          `Continuity AI error: ${res.continuity_error}\n\nChapter prose is saved in Manuscript. You can fill rolling notes / evolution by hand.`,
          {
            title: "Continuity update failed",
            hint: "Dismiss and edit Continuity by hand, or Save Chapter again to retry.",
            buttonLabel: "Dismiss",
          },
        );
        // Reuse Apply button as dismiss when there is no pending proposal
        state.pendingNotesDelta = null;
        state.pendingParsed = null;
        state.pendingJobType = null;
      } else if (res.offer_continuity) {
        setAiStatus("Saved to Manuscript — running Continuity update…");
        runJob(
          "continuity_update",
          "Update rolling notes and character evolution from the chapter just saved. Return JSON ContinuityUpdate.",
          { silentUser: true },
        );
      } else {
        setAiStatus(
          "Saved to Manuscript — Continuity AI returned nothing. Edit notes by hand or Save Chapter again.",
        );
      }
    } catch (e) {
      msg(e.message || "Save failed");
    }
  }
  if ($("btnSaveChapter")) $("btnSaveChapter").onclick = saveChapterOfficial;
  if ($("btnSaveChapterDesktop")) $("btnSaveChapterDesktop").onclick = saveChapterOfficial;

  $("btnVersions").onclick = async () => {
    const data = await api(
      `/api/stories/${state.storyId}/chapters/${state.chapterId}/versions`,
    );
    state.selectedVersion = null;
    $("btnRestoreVersion").disabled = true;
    $("versionPreview").textContent = "Select a version";
    $("versionList").innerHTML = (data.versions || []).map((v) => `
      <div class="list-item" data-vid="${v.id}">
        ${esc(v.kind)} · #${v.version_num}<br><span class="muted">${esc(v.created_at)}</span>
      </div>`).join("") || `<p class="muted">No versions yet.</p>`;
    $("versionList").querySelectorAll("[data-vid]").forEach((el) => {
      el.onclick = async () => {
        state.selectedVersion = el.dataset.vid;
        $("versionList").querySelectorAll(".list-item").forEach((x) => x.classList.remove("active"));
        el.classList.add("active");
        const ver = await api(
          `/api/stories/${state.storyId}/chapters/${state.chapterId}/versions/${el.dataset.vid}`,
        );
        $("versionPreview").textContent = ver.prose || "";
        $("btnRestoreVersion").disabled = false;
      };
    });
    openModal("versionsModal");
  };
  $("btnCloseVersions").onclick = () => closeModal("versionsModal");
  $("btnRestoreVersion").onclick = async () => {
    if (!state.selectedVersion) return;
    if (!confirm("Replace working chapter with this version? Current working prose will be checkpointed first.")) return;
    await api(
      `/api/stories/${state.storyId}/chapters/${state.chapterId}/versions/${state.selectedVersion}/restore`,
      { method: "POST" },
    );
    await loadBeats();
    fillBeatWritePane();
    await refreshWorkingPreview();
    setSave("Saved");
    closeModal("versionsModal");
  };

  $("btnImport").onclick = () => {
    $("importTitle").value = "";
    $("importAfter").value = "";
    if ($("importPurpose")) $("importPurpose").value = "";
    if ($("importSummary")) $("importSummary").value = "";
    $("importProse").value = "";
    openModal("importModal");
  };
  $("btnImportCancel").onclick = () => closeModal("importModal");
  $("btnImportSave").onclick = async () => {
    const after = $("importAfter").value;
    const res = await api(`/api/stories/${state.storyId}/manuscript/import`, {
      method: "POST",
      body: JSON.stringify({
        title: $("importTitle").value || "Imported chapter",
        prose: $("importProse").value,
        after_sort: after === "" ? null : Number(after),
        purpose: ($("importPurpose") && $("importPurpose").value) || null,
        summary: ($("importSummary") && $("importSummary").value) || null,
      }),
    });
    closeModal("importModal");
    const delta = res && (res.rolling_notes_delta || (res.summary && res.summary.rolling_notes_delta));
    if (delta) offerPendingNotesDelta(delta);
    await loadManuscript();
  };

  if ($("btnApplyNotesDelta")) {
    $("btnApplyNotesDelta").onclick = () => {
      // Error banner with no pending payload — treat Apply as dismiss
      if (!state.pendingParsed && !state.pendingNotesDelta) {
        setNotesDeltaBar(null);
        return;
      }
      applyPendingNotesDelta();
    };
  }
  if ($("btnDismissNotesDelta")) {
    $("btnDismissNotesDelta").onclick = () => {
      state.pendingNotesDelta = null;
      if (state.pendingJobType === "continuity_update") {
        state.pendingParsed = null;
        state.pendingJobType = null;
      }
      setNotesDeltaBar(null);
    };
  }

  $("btnSend").onclick = () => {
    const msg = $("chatInput").value.trim();
    if (!msg) return;
    let job = CHAT_JOB[state.tab];
    if (state.tab === "chapter") job = chapterChatJob();
    if (!job) return;
    $("chatInput").value = "";
    runJob(job, msg);
  };

  $("btnUpdateFields").onclick = () => {
    let job = EXTRACT_JOB[state.tab];
    if (state.tab === "chapter") job = chapterExtractJob();
    if (!job) {
      if (state.tab === "chapter" && state.stage === "write") {
        if (!state.selectedBeatId) {
          setAiStatus("Select a beat first");
          return;
        }
        runJob(
          "write_segment_revise",
          $("chatInput").value.trim() || "Apply the latest revision feedback to this segment only.",
        );
        return;
      }
      return;
    }
    let msg = $("chatInput").value.trim();
    if (!msg) {
      if (state.tab === "outline") {
        msg =
          "Extract the FULL ordered chapter list from our Outline conversation as OutlinePatch JSON. " +
          "Include EVERY chapter we settled on (all of them), each with op \"insert\", title, purpose, and summary. " +
          "Do not return only the last one or two — return the complete list.";
      } else if (state.tab === "cast") {
        msg =
          "Extract CastPatch JSON as a DELTA only. " +
          "Include ONLY new or changed people from our latest cast chat — usually one op \"insert\" for a newly introduced person. " +
          "Do NOT re-list the whole existing cast. " +
          "One characters[] object per person (name, nicknames, role, personality, relationships).";
      } else if (state.tab === "chapter" && state.stage === "plan") {
        msg =
          "Extract BeatPlan JSON for THIS chapter from chapter_setup in the pack " +
          "(primary fuel) plus our Plan beats conversation. " +
          "Include EVERY beat in the final ordered list. " +
          "For EXISTING beats from the pack, include their beat_id and keep them — " +
          "NEVER drop a beat that already has segment writing. " +
          "For NEW beats only, omit beat_id. " +
          "For each beat: short label + a RICH brief folding details from chapter_setup and chat " +
          "(who/where/doing, props, emotional turns, constraints, must-include moments). " +
          "Do NOT collapse a detailed beat into one vague sentence. " +
          "notes only for Keep-going reminders (omit if none). Draft uses only label+brief.";
      } else {
        msg = "Extract field updates as JSON from our conversation and the current pack.";
      }
    }
    $("chatInput").value = "";
    runJob(job, msg);
  };

  $("btnStop").onclick = async () => {
    if (state.jobId) {
      try {
        await api(`/api/stories/${state.storyId}/ai/stop?job_id=${encodeURIComponent(state.jobId)}`, {
          method: "POST",
        });
      } catch {}
    }
    if (state.abort) state.abort.abort();
  };

  $("btnClearChat").onclick = async () => {
    const scope = TAB_SCOPE[state.tab];
    if (!scope) return;
    if (!confirm("Clear this chat and start over? Field values are kept.")) return;
    const q = scope === "chapter" && state.chapterId
      ? `?chapter_id=${encodeURIComponent(state.chapterId)}`
      : "";
    // Prevent Cast/Outline handoff from immediately re-pasting prior threads.
    state.skipHandoffScopes[scope] = true;
    state.pendingParsed = null;
    state.pendingJobType = null;
    $("applyBar").classList.add("hidden");
    $("continueBar").classList.add("hidden");
    if ($("chatLog")) {
      $("chatLog").innerHTML =
        `<p class="note">No messages yet. Describe what you want — then use Apply below.</p>`;
    }
    setAiStatus("Clearing chat…");
    try {
      await api(`/api/stories/${state.storyId}/chat/${scope}${q}`, { method: "DELETE" });
    setAiStatus("Chat cleared");
    await loadChat();
    } catch (e) {
      setAiStatus(e.message || "Couldn’t clear chat");
    }
  };

  $("btnChatExpand").onclick = () => setChatDrawer(!state.chatDrawerOpen);
  $("chatScrim").onclick = () => setChatDrawer(false);
  if ($("btnChatDone")) $("btnChatDone").onclick = () => setChatDrawer(false);
  if ($("mChatChip")) $("mChatChip").onclick = () => setChatDrawer(true);

  if ($("btnClearChatMobile")) {
    $("btnClearChatMobile").onclick = () => {
      if ($("btnClearChat")) $("btnClearChat").click();
    };
  }

  /* Chat sheet drag (phone) */
  (function bindChatSheetDrag() {
    const grab = $("chatGrab");
    if (!grab) return;
    let dragging = false;
    let startY = 0;
    let startH = 0;
    grab.addEventListener("pointerdown", (e) => {
      if (!isMobileShell() || !state.chatDrawerOpen) return;
      if (e.target.closest("button")) return;
      dragging = true;
      startY = e.clientY;
      startH = $("chatDock").getBoundingClientRect().height;
      try { grab.setPointerCapture(e.pointerId); } catch (_) {}
      e.preventDefault();
    });
    grab.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      applyChatSheetHeight(startH + (startY - e.clientY));
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      // Persist final height so the next open uses the same sheet size.
      const h = $("chatDock") && $("chatDock").getBoundingClientRect().height;
      if (h) applyChatSheetHeight(h);
      try { if (e && e.pointerId != null) grab.releasePointerCapture(e.pointerId); } catch (_) {}
    };
    grab.addEventListener("pointerup", end);
    grab.addEventListener("pointercancel", end);
  })();

  function setMoreMenuOpen(open) {
    const menu = $("moreMenu");
    if (!menu) return;
    menu.classList.toggle("open", !!open);
    document.body.classList.toggle("m-more-open", !!open);
    if ($("mBtnMore")) $("mBtnMore").classList.toggle("on", !!open);
  }
  $("btnMore").onclick = (e) => {
    e.stopPropagation();
    setMoreMenuOpen(!$("moreMenu").classList.contains("open"));
  };
  if ($("mBtnMore")) {
    $("mBtnMore").onclick = (e) => {
      e.stopPropagation();
      setMoreMenuOpen(!$("moreMenu").classList.contains("open"));
    };
  }
  if ($("btnLockMore")) $("btnLockMore").onclick = (e) => {
    e.stopPropagation();
    setMoreMenuOpen(false);
    lockNow();
  };
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#moreMenu") && !e.target.closest("#mBtnMore") && !e.target.closest("#btnMore")) {
      setMoreMenuOpen(false);
    }
    if (!e.target.closest(".ms-more-wrap")) {
      document.querySelectorAll(".ms-more-menu.open").forEach((m) => m.classList.remove("open"));
    }
  });

  document.querySelectorAll("#mTabbar button[data-tab]").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });
  document.querySelectorAll("[data-read-mode]").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.readMode);
  });

  // Clicks on "Read from selection" clear the native selection — stash while it exists.
  document.addEventListener("selectionchange", () => {
    rememberReadAloudSelection();
  });
  document.addEventListener("mouseup", () => {
    rememberReadAloudSelection();
  });

  window.addEventListener("resize", () => {
    if (state.chatDrawerOpen) setChatDrawer(state.chatDrawerOpen);
    syncMobileChrome();
  });

  $("btnUndo").onclick = async () => {
    try {
      await api(`/api/stories/${state.storyId}/ai/undo`, { method: "POST" });
      setAiStatus("Undid last apply");
      $("applyBar").classList.add("hidden");
      if (state.tab === "intake") await loadCanon();
      if (state.tab === "cast") await loadCast();
      if (state.tab === "outline") await loadOutline();
      if (state.tab === "continuity") await loadContinuity();
      if (state.tab === "chapter") await loadChapterWorkspace();
      await refreshMeter();
    } catch (e) {
      setAiStatus(e.message || "Nothing to undo");
    }
  };

  $("btnDismissUndo").onclick = async () => {
    await api(`/api/stories/${state.storyId}/ai/dismiss-undo`, { method: "POST" });
    $("applyBar").classList.add("hidden");
  };

  if ($("s_idle_enabled")) {
    $("s_idle_enabled").onchange = syncIdleSettingsUi;
  }

  function onThemeChange(e) {
    applyTheme(e.target.value);
  }
  if ($("s_ui_theme")) $("s_ui_theme").onchange = onThemeChange;
  if ($("s_ui_theme_locked")) $("s_ui_theme_locked").onchange = onThemeChange;
  try {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (getThemePref() === "system") applyTheme("system");
    });
  } catch (_) { /* older browsers */ }
  syncThemeControls();
  applyTheme(getThemePref());

  $("btnSaveSettings").onclick = async () => {
    const minutesRaw = $("s_idle_minutes") ? Number($("s_idle_minutes").value) : 30;
    const minutes = Number.isFinite(minutesRaw) ? Math.max(1, Math.min(1440, Math.round(minutesRaw))) : 30;
    await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify({
        ollama_base_url: $("s_ollama_url").value,
        ollama_model: $("s_ollama_model").value,
        tts_base_url: $("s_tts_url") ? $("s_tts_url").value : undefined,
        ollama_think: $("s_ollama_think").checked,
        idle_lock_enabled: $("s_idle_enabled") ? $("s_idle_enabled").checked : true,
        idle_lock_minutes: minutes,
        draft_self_review: $("s_draft_self_review") ? $("s_draft_self_review").checked : false,
      }),
    });
    if ($("s_idle_minutes")) $("s_idle_minutes").value = String(minutes);
    state.draftSelfReview = $("s_draft_self_review") ? $("s_draft_self_review").checked : false;
    $("settingsMsg").textContent = "Saved";
  };
  if ($("btnRefreshModels")) {
    $("btnRefreshModels").onclick = () => refreshOllamaModels();
  }
  $("btnPingOllama").onclick = async () => {
    const r = await api("/api/health/ollama");
    $("settingsMsg").textContent = r.ok ? "Ollama reachable" : "Unreachable";
    if (r.ok) await refreshOllamaModels({ quiet: true });
  };
  if ($("btnPingTts")) {
    $("btnPingTts").onclick = async () => {
      const r = await api("/api/health/tts");
      $("settingsMsg").textContent = r.ok
        ? `Kokoro reachable (${r.tts_base_url})`
        : `Unreachable (${r.tts_base_url || "?"})`;
    };
  }
  $("btnReloadAiLog").onclick = () => loadAiLog();

  if ($("btnReadDraft")) {
    $("btnReadDraft").onclick = async () => {
      if (!state.chapterId) return;
      if (!state.selectedBeatId) {
        setTtsBar({ text: "Select a beat first.", warn: true, showStop: false, showRetry: false });
        return;
      }
      const ta = $("f_segment");
      const draft = (ta && ta.value || "").trim();
      if (!draft) {
        setTtsBar({ text: "Segment is empty.", warn: true, showStop: false, showRetry: false });
        return;
      }
      await saveSegmentProse();
      const beat = selectedBeat();
      const beatLabel = beat && beat.label
        ? `segment: ${beat.label}`
        : "this segment";
      // Cursor / selection in the segment editor → start from there.
      const start = ta && document.activeElement === ta
        ? (ta.selectionStart ?? 0)
        : 0;
      const fromCursor = start > 0 ? (ta.value.slice(start).trim()) : "";
      speakChapter({
        source: "draft",
        chapterId: state.chapterId,
        beatId: state.selectedBeatId,
        label: fromCursor
          ? `${beatLabel} (from cursor)`
          : beatLabel,
        fromHere: false,
        textOverride: fromCursor || draft,
      });
    };
  }
  if ($("btnTtsStop")) $("btnTtsStop").onclick = () => stopTts();
  if ($("btnTtsPause")) $("btnTtsPause").onclick = () => toggleTtsPause();
  if ($("btnTtsPrevPart")) $("btnTtsPrevPart").onclick = () => ttsSkipPart(-1);
  if ($("btnTtsNextPart")) $("btnTtsNextPart").onclick = () => ttsSkipPart(1);
  if ($("btnTtsBack")) $("btnTtsBack").onclick = () => ttsSkipBack(15);
  if ($("btnTtsRestart")) $("btnTtsRestart").onclick = () => ttsRestart();
  if ($("btnTtsRetry")) {
    $("btnTtsRetry").onclick = () => {
      const last = state.tts.lastRequest;
      if (last) speakChapter(last);
    };
  }
  if ($("btnExportMd")) $("btnExportMd").onclick = () => openExportModal();
  if ($("btnExportMdFull")) $("btnExportMdFull").onclick = () => openExportModal();
  if ($("btnExportCancel")) $("btnExportCancel").onclick = () => closeExportModal();
  if ($("exportModal")) {
    $("exportModal").addEventListener("click", (e) => {
      if (e.target === $("exportModal")) closeExportModal();
    });
  }
  ["btnExportTxt", "btnExportPdf", "btnExportMdChoice"].forEach((id) => {
    const btn = $(id);
    if (!btn) return;
    btn.onclick = () => exportManuscript(btn.getAttribute("data-export") || "md");
  });

  document.querySelectorAll("#navTabs .nav-link[data-tab]").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });
  document.querySelectorAll("#moreMenu button[data-tab]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      switchTab(b.dataset.tab);
    };
  });
  if ($("btnSettingsLocked")) {
    $("btnSettingsLocked").onclick = async () => {
      // Settings outside vault: show global settings without unlocking a story
      show("viewCreate"); // placeholder path — open create cancel then load settings via API on list chrome
      try {
        const s = await api("/api/settings");
        const idle = s.idle_lock_enabled === false
          ? "Idle auto-lock: off"
          : `Idle auto-lock: ${s.idle_lock_minutes} min`;
        alert(
          `Ollama: ${s.ollama_base_url || "(unset)"}\nModel: ${s.ollama_model || "(unset)"}\n` +
          `${idle}\n\nUnlock a story to edit connection settings.`,
        );
      } catch (e) {
        alert(e.message || "Could not load settings");
      }
      show("viewList");
    };
  }
  document.querySelectorAll("[data-canon]").forEach((el) => {
    el.addEventListener("input", () => {
      scheduleCanonSave();
      autogrow(el);
    });
    el.addEventListener("blur", saveCanonFields);
  });
  if ($("f_list_label")) {
    $("f_list_label").addEventListener("input", scheduleListLabelSave);
    $("f_list_label").addEventListener("blur", saveListLabel);
  }

  document.addEventListener("click", (e) => {
    const helpBtn = e.target.closest(".help-btn");
    if (helpBtn) {
      e.preventDefault();
      e.stopPropagation();
      const tip = helpBtn.closest(".help-tip");
      const wasOpen = tip && tip.classList.contains("open");
      document.querySelectorAll(".help-tip.open").forEach((t) => t.classList.remove("open"));
      if (tip && !wasOpen) tip.classList.add("open");
      return;
    }
    if (!e.target.closest(".help-tip")) {
      document.querySelectorAll(".help-tip.open").forEach((t) => t.classList.remove("open"));
    }

    const fmtBtn = e.target.closest("[data-fmt]");
    if (fmtBtn) {
      e.preventDefault();
      const inExpand = fmtBtn.closest(".expand-panel");
      const wrap = fmtBtn.closest(".field-rich");
      const target = inExpand
        ? $("expandBody")
        : (wrap && wrap.querySelector("textarea.rich, textarea[data-expand-src]"));
      if (target) applyFmt(target, fmtBtn.getAttribute("data-fmt"));
      return;
    }

    const expandBtn = e.target.closest("[data-expand]");
    if (expandBtn) {
      e.preventDefault();
      const field = expandBtn.closest(".field, .panel");
      const src = field && field.querySelector("[data-expand-src]");
      if (!src) return;
      openExpand(expandBtn.getAttribute("data-expand") || "Edit", src);
      return;
    }
    if (e.target.id === "expandDone") { closeExpand(true); return; }
    if (e.target.id === "expandCancel" || e.target === $("expandOverlay")) {
      closeExpand(false);
    }
  });

  document.addEventListener("input", (e) => {
    if (e.target && e.target.matches && e.target.matches("textarea[data-autogrow]")) {
      autogrow(e.target);
    }
  });

  autogrowAll(document);

  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState === "hidden") {
      persistSession();
      return;
    }
    adoptPersistedToken();
    if (state.token && state.storyId) {
      try {
        const s = await api(`/api/stories/${state.storyId}/session`);
        if (!s.unlocked) {
          adoptPersistedToken();
          const again = await api(`/api/stories/${state.storyId}/session`).catch(() => null);
          if (!again || !again.unlocked) {
            await sessionLostLocally();
            return;
          }
        }
        await api(`/api/stories/${state.storyId}/stay-unlocked`, { method: "POST" });
      } catch (e) {
        if (e.status === 401) await sessionLostLocally();
      }
      return;
    }
    if (!state.token && readPersistedSession()) {
      const ok = await tryResumeSession();
      if (!ok) {
        await loadStories().catch(() => {});
      }
    }
  });

  window.addEventListener("pagehide", () => persistSession());

  // Same-browser tabs share one unlock token via localStorage.
  // Clearing it (Lock / leave) ends the story UI in sibling tabs too.
  window.addEventListener("storage", (e) => {
    if (e.key !== SESSION_KEY) return;
    if (!e.newValue) {
      if (state.token) {
        sessionLostLocally("Locked in another tab on this device.");
      }
      return;
    }
    try {
      const saved = JSON.parse(e.newValue);
      if (!saved || !saved.token || !saved.storyId) return;
      const wasInStory = !!state.token;
      state.storyId = saved.storyId;
      state.token = saved.token;
      if (!wasInStory) {
        tryResumeSession().catch(() => {});
      }
    } catch (_) { /* ignore */ }
  });

  setLockUi(false);
  show("viewList");
  if (isMobileShell()) restoreChatSheetHeight();
  (async () => {
    try {
      if (await tryResumeSession()) return;
    } catch (_) { /* fall through to list */ }
    loadStories().catch((e) => {
      $("storyList").innerHTML = `<p class="error-text">Could not load stories: ${esc(e.message)}</p>`;
    });
  })();
})();
