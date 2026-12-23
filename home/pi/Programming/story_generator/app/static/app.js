(() => {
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
    jobId: null,
    abort: null,
    pendingParsed: null,
    pendingJobType: null,
    pendingProse: null,
    lastDoneWasCutoff: false,
    aiBusy: false,
    elapsedTimer: null,
    aiStartedAt: null,
    chatDrawerOpen: false,
    lastChatScope: null,
    outlineOptOpen: false,
    castOptOpen: false,
    expandSource: null,
    pendingNotesDelta: null,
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
      label: "",
      lastRequest: null,
    },
  };

  const HANDOFF_CHAIN = {
    cast: ["intake"],
    outline: ["cast", "intake"],
  };

  const UPDATE_LABELS = {
    intake: "Apply",
    cast: "Apply",
    outline: "Apply",
    continuity: "Apply",
    chapter_plan: "Apply plan to form",
    chapter_write: "Apply revision to draft",
  };

  const TAB_SCOPE = {
    intake: "intake",
    cast: "cast",
    outline: "outline",
    continuity: "continuity",
    chapter: "chapter",
  };
  const CHAT_JOB = {
    intake: "intake_chat",
    cast: "cast_chat",
    outline: "outline_chat",
    continuity: "continuity_chat",
    chapter: null, // depends on stage
  };
  const EXTRACT_JOB = {
    intake: "intake_extract",
    cast: "cast_extract",
    outline: "outline_extract",
    continuity: "continuity_notes_extract",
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

  function show(view) {
    ["viewList", "viewCreate", "viewUnlock", "viewStory"].forEach((id) => {
      $(id).classList.toggle("active", id === view);
      $(id).classList.toggle("hidden", id !== view);
    });
    const unlocked = view === "viewStory";
    $("chromeLocked").classList.toggle("hidden", unlocked);
    $("chromeUnlocked").classList.toggle("hidden", !unlocked);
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

  function setChatDrawer(open) {
    state.chatDrawerOpen = !!open;
    $("split").classList.toggle("chat-drawer-open", state.chatDrawerOpen);
    $("btnChatExpand").textContent = state.chatDrawerOpen ? "Dock chat" : "Expand chat";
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
    if (el.classList.contains("draft-editor") || el.id === "f_draft") return;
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
    // unordered lists
    s = s.replace(/(^|\n)((?:[-*+][ \t]+.+(?:\n|$))+)/g, (_, lead, block) => {
      const items = block.trim().split(/\n/).map((line) =>
        line.replace(/^[-*+][ \t]+/, "").trim()
      ).filter(Boolean);
      return `${lead}<ul>${items.map((i) => `<li>${i}</li>`).join("")}</ul>\n`;
    });
    // ordered lists
    s = s.replace(/(^|\n)((?:\d+\.[ \t]+.+(?:\n|$))+)/g, (_, lead, block) => {
      const items = block.trim().split(/\n/).map((line) =>
        line.replace(/^\d+\.[ \t]+/, "").trim()
      ).filter(Boolean);
      return `${lead}<ol>${items.map((i) => `<li>${i}</li>`).join("")}</ol>\n`;
    });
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
      wrap.className = "meter";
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

  function setTtsBar({ text, warn = false, showRetry = false, showStop = true } = {}) {
    const bar = $("ttsBar");
    if (!bar) return;
    if (!text) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.toggle("warn", !!warn);
    bar.classList.remove("hidden");
    $("ttsStatus").textContent = text;
    $("btnTtsStop").hidden = !showStop;
    $("btnTtsRetry").hidden = !showRetry;
  }

  function stopTts({ clearStatus = true } = {}) {
    const t = state.tts;
    if (t.abort) {
      try { t.abort.abort(); } catch {}
      t.abort = null;
    }
    if (t.audio) {
      try { t.audio.pause(); } catch {}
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
    t.label = "";
    if (clearStatus) setTtsBar({ text: "" });
  }

  function startTtsElapsed(label) {
    state.tts.label = label || "passage";
    state.tts.startedAt = Date.now();
    const tick = () => {
      if (!state.tts.startedAt) return;
      setTtsBar({
        text: `Speaking ${state.tts.label}… ${fmtElapsed(Date.now() - state.tts.startedAt)}`,
        showStop: true,
        showRetry: false,
      });
    };
    tick();
    if (state.tts.timer) clearInterval(state.tts.timer);
    state.tts.timer = setInterval(tick, 500);
  }

  function canStreamMp3() {
    try {
      return typeof MediaSource !== "undefined"
        && MediaSource.isTypeSupported("audio/mpeg");
    } catch {
      return false;
    }
  }

  async function playStreamingMp3(res, ctrl) {
    const mediaSource = new MediaSource();
    const url = URL.createObjectURL(mediaSource);
    state.tts.mediaSource = mediaSource;
    state.tts.objectUrl = url;
    const audio = new Audio();
    state.tts.audio = audio;
    audio.src = url;
    audio.onended = () => stopTts();
    audio.onerror = () => {
      stopTts({ clearStatus: false });
      setTtsBar({
        text: "Playback failed.",
        warn: true,
        showStop: false,
        showRetry: true,
      });
    };

    await new Promise((resolve, reject) => {
      mediaSource.addEventListener("sourceopen", () => resolve(), { once: true });
      mediaSource.addEventListener("error", () => reject(new Error("MediaSource error")), { once: true });
    });
    if (ctrl.signal.aborted) return;

    const sb = mediaSource.addSourceBuffer("audio/mpeg");
    const reader = res.body.getReader();
    const queue = [];
    let pumping = false;
    let streamDone = false;
    let started = false;

    const pump = () => {
      if (pumping || sb.updating || ctrl.signal.aborted) return;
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
        throw e;
      }
    };

    sb.addEventListener("updateend", () => {
      pumping = false;
      if (!started && audio.paused) {
        started = true;
        startTtsElapsed(state.tts.label || "passage");
        audio.play().catch(() => {});
      }
      try { pump(); } catch {}
    });

    while (true) {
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

  async function playBufferedMp3(res, ctrl) {
    const blob = await res.blob();
    if (ctrl.signal.aborted) return;
    const url = URL.createObjectURL(blob);
    state.tts.objectUrl = url;
    const audio = new Audio(url);
    state.tts.audio = audio;
    audio.onended = () => stopTts();
    audio.onerror = () => {
      stopTts({ clearStatus: false });
      setTtsBar({
        text: "Playback failed.",
        warn: true,
        showStop: false,
        showRetry: true,
      });
    };
    startTtsElapsed(state.tts.label || "passage");
    await audio.play();
  }

  async function speakChapter({ source, chapterId, label }) {
    if (!state.storyId || !state.token || !chapterId) return;
    stopTts({ clearStatus: false });
    const req = { source, chapterId, label };
    state.tts.lastRequest = req;
    state.tts.label = label || "passage";
    setTtsBar({ text: "Connecting to read-aloud on PC…", showStop: true, showRetry: false });
    const ctrl = new AbortController();
    state.tts.abort = ctrl;
    try {
      const res = await fetch(`/api/stories/${state.storyId}/tts/speech`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Session-Token": state.token,
        },
        body: JSON.stringify({ source, chapter_id: chapterId }),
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
      if (ctrl.signal.aborted) return;
      setTtsBar({ text: "Starting playback…", showStop: true, showRetry: false });
      if (canStreamMp3() && res.body) {
        try {
          await playStreamingMp3(res, ctrl);
          return;
        } catch {
          // Body may already be consumed — re-fetch for buffered fallback
          if (ctrl.signal.aborted) return;
          const res2 = await fetch(`/api/stories/${state.storyId}/tts/speech`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Session-Token": state.token,
            },
            body: JSON.stringify({ source, chapter_id: chapterId }),
            signal: ctrl.signal,
          });
          if (!res2.ok) throw new Error(`HTTP ${res2.status}`);
          await playBufferedMp3(res2, ctrl);
          return;
        }
      }
      await playBufferedMp3(res, ctrl);
    } catch (e) {
      if (e && e.name === "AbortError") {
        stopTts();
        return;
      }
      stopTts({ clearStatus: false });
      setTtsBar({
        text: e.message || "Can't reach Kokoro. Is the PC TTS container running?",
        warn: true,
        showStop: false,
        showRetry: true,
      });
    } finally {
      state.tts.abort = null;
    }
  }

  function setBusy(busy) {
    state.aiBusy = busy;
    $("btnSend").disabled = busy;
    $("btnStop").disabled = !busy;
    $("chatInput").disabled = busy;
    $("btnClearChat").disabled = busy;
    if ($("btnWriteDraft")) $("btnWriteDraft").disabled = busy;
    if ($("btnContinueDraft")) $("btnContinueDraft").disabled = busy;
    $("aiStatusWrap").classList.toggle("busy", busy);
    syncApplyEnabled();
    syncRewriteSelectionBtn();
  }

  function chapterChatJob() {
    return state.stage === "plan" ? "chapter_plan_chat" : "chapter_revise_chat";
  }
  function chapterExtractJob() {
    return state.stage === "plan" ? "chapter_plan_extract" : null;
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
      <article class="story-card" data-id="${s.id}" data-passwordless="${s.passwordless ? "1" : "0"}">
        <div class="lock-label"><span aria-hidden="true">▣</span> ${s.active ? (s.passwordless ? "No password" : "Locked") : "Inactive"}</div>
        <h3>${esc(s.display_label || "Locked story")}</h3>
        <div class="meta">${esc(s.created_at || "")}${s.active ? "" : " · inactive"}${s.passwordless && s.active ? " · one-click unlock" : ""}</div>
        <div class="actions">
          ${s.active
            ? `<button type="button" class="btn primary" data-act="unlock">${s.passwordless ? "Open" : "Unlock"}</button>
               <button type="button" class="btn warn" data-act="delete">Delete…</button>`
            : `<button type="button" class="btn" data-act="reactivate">Reactivate</button>`}
        </div>
      </article>`).join("");
    el.querySelectorAll(".story-card").forEach((card) => {
      const u = card.querySelector('[data-act="unlock"]');
      const d = card.querySelector('[data-act="delete"]');
      const r = card.querySelector('[data-act="reactivate"]');
      if (u) u.onclick = () => openUnlock(card.dataset.id, card.dataset.passwordless === "1");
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

  async function openUnlock(id, passwordless = false) {
    state.storyId = id;
    state.unlockPasswordless = !!passwordless;
    $("unlockPw").value = "";
    $("unlockPw").type = "password";
    $("unlockPw").classList.remove("is-invalid");
    $("unlockErr").classList.add("hidden");
    $("btnUnlockEye").setAttribute("aria-pressed", "false");
    $("btnUnlockEye").setAttribute("aria-label", "Show password");
    $("btnUnlockEye").title = "Show password";
    if (passwordless) {
      // One-click unlock — no password prompt
      show("viewUnlock");
      $("unlockLabel").textContent = "Opening story…";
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

  async function enterStory(storyId, token) {
    state.storyId = storyId;
    state.token = token;
    setLockUi(true);
    show("viewStory");
    try {
      const s = await api("/api/settings");
      state.draftSelfReview = !!s.draft_self_review;
    } catch { /* keep prior */ }
    await switchTab("intake");
    startPolling();
  }

  async function loadCanon() {
    const c = await api(`/api/stories/${state.storyId}/canon`);
    const map = {
      working_title: "f_working_title", logline: "f_logline", genre: "f_genre",
      tone: "f_tone", pov: "f_pov", tense: "f_tense", rating: "f_rating",
      setting: "f_setting", must_haves: "f_must_haves", hard_nos: "f_hard_nos",
      themes: "f_themes", ending_intention: "f_ending_intention", comps: "f_comps",
      style_notes: "f_style_notes",
    };
    Object.entries(map).forEach(([k, id]) => {
      const el = $(id);
      if (el) el.value = c[k] || "";
    });
    if (c.working_title) $("brand").textContent = c.working_title;
    $("canonSavedAt").textContent = c.canon_saved_at ? `Canon saved ${c.canon_saved_at}` : "Canon not saved yet";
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
        working_title: $("f_working_title").value, logline: $("f_logline").value,
        genre: $("f_genre").value, tone: $("f_tone").value, pov: $("f_pov").value,
        tense: $("f_tense").value || null, rating: $("f_rating").value || null,
        setting: $("f_setting").value, must_haves: $("f_must_haves").value,
        hard_nos: $("f_hard_nos").value,
        themes: $("f_themes").value, ending_intention: $("f_ending_intention").value,
        comps: $("f_comps").value, style_notes: $("f_style_notes").value,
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
    const povVal = ch.pov_eligible === true ? "Yes" : (ch.pov_eligible === false ? "No" : "");
    sheet.innerHTML = `
      <div class="field">
        ${helpLabel("c_name", "Name", "Name", "Character identity — how they appear in the cast and in packs.")}
        <input id="c_name" class="field-input" value="${esc(ch.name || "")}" />
      </div>
      <div class="field">
        ${helpLabel("c_role", "Role", "Role", "Protagonist, antagonist, ally, mentor… how they function in the story.")}
        <input id="c_role" class="field-input" value="${esc(ch.role || "")}" />
      </div>
      ${richFieldHtml({
        id: "c_goal",
        label: "Goal — what they want",
        helpTitle: "Goal",
        helpBody: "What they want in the story (external). Drives conflict in drafts.",
        expandTitle: "Goal",
        value: ch.goal,
        rows: 2,
      })}
      ${richFieldHtml({
        id: "c_pressure",
        label: "Pressure — fear, flaw, or what they might do wrong",
        helpTitle: "Pressure",
        helpBody: "What hurts or scares them, or what they might do wrong. Keeps them human — one short box, not a therapy file.",
        expandTitle: "Pressure",
        value: ch.pressure,
        rows: 2,
      })}
      ${richFieldHtml({
        id: "c_voice",
        label: "Voice — one line",
        helpTitle: "Voice",
        helpBody: "How they talk — one line. Huge for dialogue consistency.",
        expandTitle: "Voice",
        value: ch.voice,
        rows: 2,
      })}
      <div class="field">
        ${helpLabel("c_pov", "POV character?", "POV character?", "Can we narrate from their eyes? Mark yes only for characters you’ll write from.")}
        <input id="c_pov" class="field-input" value="${esc(povVal)}" placeholder="Yes / No" />
      </div>
      ${richFieldHtml({
        id: "c_whos_who",
        label: "Who’s-who line",
        helpTitle: "Who’s-who line",
        helpBody: "One sentence the AI sees in prompt packs so it remembers who this person is without a full sheet.",
        expandTitle: "Who’s-who line",
        value: ch.whos_who,
        rows: 3,
      })}
      <button type="button" class="btn" id="btnToggleCastOpt">${state.castOptOpen ? "Hide optional" : "Show optional"}</button>
      <div class="optional ${state.castOptOpen ? "open" : ""}" id="opt-cast">
        <div class="optional-label">Optional</div>
        ${richFieldHtml({
          id: "c_appearance",
          label: "Appearance (2–3 details)",
          expandTitle: "Appearance",
          value: ch.appearance,
          rows: 2,
        })}
        ${richFieldHtml({
          id: "c_secret",
          label: "Secret",
          expandTitle: "Secret",
          value: ch.secret,
          rows: 2,
        })}
        ${richFieldHtml({
          id: "c_arc",
          label: "Arc (starts → ends)",
          helpTitle: "Arc",
          helpBody: "How they begin and where they end up — a short starts → ends line.",
          expandTitle: "Arc",
          value: ch.arc,
          rows: 2,
        })}
        ${richFieldHtml({
          id: "c_relationships",
          label: "Relationships",
          expandTitle: "Relationships",
          value: ch.relationships,
          rows: 2,
        })}
      </div>
      <div class="row" style="margin-top:0.5rem">
        <button type="button" class="btn warn" id="btnRemoveChar">Remove</button>
      </div>
      <p class="note"><strong>Add</strong> creates a new person immediately. Fields autosave — no Save. <strong>Remove</strong> deletes them from the cast after confirm.</p>`;
    const parsePov = (raw) => {
      const t = String(raw || "").trim().toLowerCase();
      if (!t) return null;
      if (/^(y|yes|true|1)\b/.test(t)) return true;
      if (/^(n|no|false|0)\b/.test(t)) return false;
      return null;
    };
    const save = async () => {
      try {
        await api(`/api/stories/${state.storyId}/characters/${ch.id}`, {
          method: "PUT",
          body: JSON.stringify({
            name: $("c_name").value, role: $("c_role").value, goal: $("c_goal").value,
            pressure: $("c_pressure").value, voice: $("c_voice").value,
            pov_eligible: parsePov($("c_pov").value),
            whos_who: $("c_whos_who").value,
            appearance: $("c_appearance").value, secret: $("c_secret").value,
            arc: $("c_arc").value, relationships: $("c_relationships").value,
          }),
        });
        setSave("Saved");
      } catch { setSave("Couldn't save"); }
    };
    const fieldIds = [
      "c_name", "c_role", "c_goal", "c_pressure", "c_voice", "c_pov", "c_whos_who",
      "c_appearance", "c_secret", "c_arc", "c_relationships",
    ];
    fieldIds.forEach((id) => {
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
    $("btnToggleCastOpt").onclick = () => {
      state.castOptOpen = !state.castOptOpen;
      $("opt-cast").classList.toggle("open", state.castOptOpen);
      $("btnToggleCastOpt").textContent = state.castOptOpen ? "Hide optional" : "Show optional";
    };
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

  async function loadOutline() {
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
    el.innerHTML = chapters.map((ch, idx) => `
      <div class="list-row" data-id="${ch.id}">
        <div class="body">
          <div class="grid2">
            <div class="field" style="margin:0">
              <label>#${ch.sort_order} Title${ch.has_official ? "" : " · draft gap"}</label>
              <input class="field-input" data-f="title" value="${esc(ch.title || "")}" />
            </div>
            <div class="field" style="margin:0">
              <label>POV</label>
              <input class="field-input" data-f="pov_name" value="${esc(ch.pov_name || "")}" />
            </div>
          </div>
          <div class="field">
            ${helpLabel(null, "Purpose", "Purpose", "What this chapter is for (e.g. “force her to trust Kael”) — not a scene-by-scene summary yet. Multi-line is fine.")}
            <textarea class="field-input" rows="3" data-f="purpose" data-autogrow spellcheck="true" style="min-height:4rem;resize:vertical">${esc(ch.purpose || "")}</textarea>
          </div>
          <div class="field" style="margin:0">
            ${helpLabel(null, "Turn — what changed by the end", "Turn", "What has changed by the end of the chapter. Gives the draft a destination. Multi-line is fine.")}
            <textarea class="field-input" rows="3" data-f="turn" data-autogrow spellcheck="true" style="min-height:4rem;resize:vertical">${esc(ch.turn || "")}</textarea>
          </div>
          <div class="optional ${state.outlineOptOpen ? "open" : ""}" data-opt-outline>
            <div class="optional-label">Optional on each chapter</div>
            <div class="field">
              ${helpLabel(null, "Hook into next", "Hook into next", "Optional cliffhanger or lead-in to the following chapter. Multi-line is fine.")}
              <textarea class="field-input" rows="2" data-f="hook" data-autogrow spellcheck="true" style="min-height:3.2rem;resize:vertical" placeholder="How this chapter pulls into the next…">${esc(ch.hook || "")}</textarea>
            </div>
            <div class="field">
              ${helpLabel(null, "Subplot tags", "Subplot tags", "Optional labels when you’re juggling A/B plots. One tag per line or a short list.")}
              <textarea class="field-input" rows="2" data-f="subplot_tags" data-autogrow spellcheck="true" style="min-height:3.2rem;resize:vertical" placeholder="e.g. brother plot">${esc(ch.subplot_tags || "")}</textarea>
            </div>
          </div>
        </div>
        <div class="list-actions">
          <button type="button" class="btn" data-act="up" title="Move up" ${idx === 0 ? "disabled" : ""}>↑</button>
          <button type="button" class="btn" data-act="down" title="Move down" ${idx === chapters.length - 1 ? "disabled" : ""}>↓</button>
          <button type="button" class="btn primary" data-act="open">Open</button>
          <button type="button" class="btn warn" data-act="del">Delete…</button>
        </div>
      </div>
      <div class="insert-slot">
        <button type="button" class="btn" data-act="insert" data-after="${ch.sort_order}">+ Insert chapter here</button>
      </div>
    `).join("");

    const outlineOptBtn = $("btnToggleOutlineOpt");
    if (outlineOptBtn) {
      outlineOptBtn.textContent = state.outlineOptOpen
        ? "Hide optional fields on cards"
        : "Show optional fields on cards";
    }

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
      const up = card.querySelector('[data-act="up"]');
      const down = card.querySelector('[data-act="down"]');
      if (up) up.onclick = () => reorderChapter(id, -1);
      if (down) down.onclick = () => reorderChapter(id, 1);
      card.querySelector('[data-act="open"]').onclick = () => openChapter(id, "outline");
      card.querySelector('[data-act="del"]').onclick = async () => {
        if (!confirm("Delete this chapter (outline + manuscript + summary)?")) return;
        await api(`/api/stories/${state.storyId}/chapters/${id}`, { method: "DELETE" });
        await loadOutline();
      };
    });
    el.querySelectorAll('[data-act="insert"]').forEach((btn) => {
      btn.onclick = () => insertChapterAfter(Number(btn.dataset.after));
    });
    autogrowAll(el);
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
          <span class="muted"> — ${ch.gap ? "Not drafted" : esc(ch.preview || "")}</span>
        </summary>
        <div class="ms-body">
          ${ch.gap
            ? `<p class="ms-gap">Not drafted yet.</p>
               <button type="button" class="btn primary" data-open="${ch.id}">Open chapter</button>`
            : `<div class="ms-prose md prose">${mdToHtml(ch.prose || "")}</div>
               <div class="row" style="margin-top:0.75rem;gap:0.4rem;flex-wrap:wrap">
                 <button type="button" class="btn primary" data-edit="${ch.id}">Edit</button>
                 <button type="button" class="btn" data-read="${ch.id}" data-label="chapter ${ch.sort_order}">Read aloud</button>
               </div>`}
        </div>
      </details>`).join("");
    el.querySelectorAll("[data-open]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.open, "manuscript");
    });
    el.querySelectorAll("[data-edit]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.edit, "manuscript", "write");
    });
    el.querySelectorAll("[data-read]").forEach((b) => {
      b.onclick = () => speakChapter({
        source: "official",
        chapterId: b.dataset.read,
        label: b.dataset.label || "chapter",
      });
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
      `<p class="note" style="margin:0 0 1.25rem">${drafted} of ${chapters.length} chapter${chapters.length === 1 ? "" : "s"} drafted</p>`,
    ];
    chapters.forEach((ch) => {
      const heading = `Chapter ${ch.sort_order}${ch.title ? `: ${ch.title}` : ""}`;
      if (ch.gap || !ch.prose) {
        parts.push(`
          <section class="full-story-chapter" data-chapter="${esc(ch.id)}">
            <h3>${esc(heading)}</h3>
            <p class="full-story-gap">Not drafted yet.</p>
            <div class="full-story-actions">
              <button type="button" class="btn primary" data-open="${ch.id}">Open chapter</button>
            </div>
          </section>`);
      } else {
        parts.push(`
          <section class="full-story-chapter" data-chapter="${esc(ch.id)}">
            <h3>${esc(heading)}</h3>
            <div class="full-story-prose md prose">${mdToHtml(ch.prose || "")}</div>
            <div class="full-story-actions">
              <button type="button" class="btn" data-edit="${ch.id}">Edit</button>
              <button type="button" class="btn" data-read="${ch.id}" data-label="chapter ${ch.sort_order}">Read aloud</button>
            </div>
          </section>`);
      }
    });
    el.innerHTML = parts.join("");
    el.querySelectorAll("[data-open]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.open, "fullstory");
    });
    el.querySelectorAll("[data-edit]").forEach((b) => {
      b.onclick = () => openChapter(b.dataset.edit, "fullstory", "write");
    });
    el.querySelectorAll("[data-read]").forEach((b) => {
      b.onclick = () => speakChapter({
        source: "official",
        chapterId: b.dataset.read,
        label: b.dataset.label || "chapter",
      });
    });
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

  function setOutlineBriefVal(id, text) {
    const el = $(id);
    if (!el) return;
    const raw = String(text || "").trim();
    el.textContent = raw || "—";
    el.classList.toggle("is-empty", !raw);
  }

  function fillOutlineBrief(ch) {
    const summary = $("outlineBriefSummary");
    if (!ch) {
      if (summary) summary.textContent = "Outline row unavailable";
      setOutlineBriefVal("ob_title", "");
      setOutlineBriefVal("ob_purpose", "");
      setOutlineBriefVal("ob_turn", "");
      setOutlineBriefVal("ob_hook", "");
      return;
    }
    const title = ch.title || "Untitled";
    if (summary) {
      summary.textContent = `Outline · Ch ${ch.sort_order} · ${title}`;
    }
    setOutlineBriefVal("ob_title", title);
    setOutlineBriefVal("ob_purpose", ch.purpose);
    setOutlineBriefVal("ob_turn", ch.turn);
    setOutlineBriefVal("ob_hook", ch.hook);
  }

  const MD_FIELDS = {
    beats: { input: "sc_beats", preview: "sc_beats_preview" },
    draft: { input: "f_draft", preview: "f_draft_preview" },
  };

  function refreshMdPreview(key) {
    const conf = MD_FIELDS[key];
    if (!conf) return;
    const input = $(conf.input);
    const preview = $(conf.preview);
    if (!input || !preview) return;
    const raw = input.value || "";
    preview.innerHTML = raw.trim()
      ? mdToHtml(raw)
      : `<p class="note" style="margin:0">Nothing here yet.</p>`;
  }

  function setMdFieldMode(key, mode, { preferPreviewIfEmpty = false } = {}) {
    const conf = MD_FIELDS[key];
    if (!conf) return;
    const wrap = document.querySelector(`[data-md-field="${key}"]`);
    const input = $(conf.input);
    const preview = $(conf.preview);
    if (!wrap || !input || !preview) return;
    const wasPreview = wrap.classList.contains("is-preview");
    let next = mode === "edit" ? "edit" : "preview";
    if (preferPreviewIfEmpty && !(input.value || "").trim()) next = "edit";
    wrap.classList.toggle("is-preview", next === "preview");
    wrap.classList.toggle("is-edit", next === "edit");
    wrap.querySelectorAll(".md-mode").forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.mode === next);
    });
    preview.hidden = next !== "preview";
    if (next === "preview") {
      refreshMdPreview(key);
      // Preview should start at the top — no giant empty scroll region.
      requestAnimationFrame(() => { preview.scrollTop = 0; });
      return;
    }
    if (key === "draft") {
      renderDraftBackdrop();
      syncDraftBackdropScroll();
    }
    // Draft editor: keep a stable scrollable pane — never autogrow the page.
    if (key === "draft") {
      input.style.height = "";
      const previewTop = wasPreview ? preview.scrollTop : 0;
      requestAnimationFrame(() => {
        try {
          input.focus({ preventScroll: true });
        } catch {
          input.focus();
        }
        // Match reading position when switching from Preview → Edit.
        const maxScroll = Math.max(0, input.scrollHeight - input.clientHeight);
        const ratio = preview.scrollHeight > preview.clientHeight
          ? previewTop / Math.max(1, preview.scrollHeight - preview.clientHeight)
          : 0;
        input.scrollTop = Math.round(ratio * maxScroll);
        // Avoid browser dumping the caret (and view) at end of a long chapter.
        if (typeof input.selectionStart === "number") {
          const pos = Math.min(input.value.length, Math.max(0, Math.round(input.value.length * ratio)));
          input.setSelectionRange(pos, pos);
        }
      });
    }
  }

  function wireMdField(key) {
    const wrap = document.querySelector(`[data-md-field="${key}"]`);
    const conf = MD_FIELDS[key];
    if (!wrap || !conf) return;
    wrap.querySelectorAll(".md-mode").forEach((btn) => {
      btn.onclick = () => {
        setMdFieldMode(key, btn.dataset.mode);
        if (key === "draft") syncRewriteSelectionBtn();
      };
    });
    const input = $(conf.input);
    if (input) {
      input.addEventListener("input", () => {
        if (wrap.classList.contains("is-preview")) refreshMdPreview(key);
      });
      if (key === "draft") {
        input.addEventListener("select", syncRewriteSelectionBtn);
        input.addEventListener("keyup", syncRewriteSelectionBtn);
        input.addEventListener("mouseup", syncRewriteSelectionBtn);
        input.addEventListener("focus", syncRewriteSelectionBtn);
        input.addEventListener("scroll", syncDraftBackdropScroll);
        input.addEventListener("input", () => {
          // Typing invalidates a stale mark; keep blur selection-independent yellow until edit.
          if (state.rewriteHighlight) clearRewriteHighlight();
          else renderDraftBackdrop();
          syncRewriteSelectionBtn();
        });
        renderDraftBackdrop();
      }
    }
  }

  async function loadChapterWorkspace() {
    if (!state.chapterId) return;
    state.rewriteUndo = [];
    state.rewriteRedo = [];
    clearRewriteHighlight();
    syncRewriteUndoUi();
    const chapters = (await api(`/api/stories/${state.storyId}/chapters`)).chapters || [];
    const ch = chapters.find((c) => c.id === state.chapterId);
    $("crumb").textContent = ch
      ? `Outline / Ch ${ch.sort_order}${ch.title ? " · " + ch.title : ""}`
      : "Chapter";
    $("crumb").classList.remove("hidden");
    $("btnBackManuscript").classList.toggle("hidden", state.chapterReturn !== "manuscript");
    $("btnBackFullStory").classList.toggle("hidden", state.chapterReturn !== "fullstory");
    fillOutlineBrief(ch);

    const scene = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/scene`);
    $("sc_place").value = scene.place || "";
    $("sc_goal").value = scene.goal || "";
    $("sc_obstacle").value = scene.obstacle || "";
    $("sc_pov").value = scene.pov || "";
    $("sc_time").value = scene.time || "";
    $("sc_beats").value = scene.beats || "";

    const draft = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/draft`);
    $("f_draft").value = draft.prose || "";
    setMdFieldMode("beats", "preview", { preferPreviewIfEmpty: true });
    setMdFieldMode("draft", "preview", { preferPreviewIfEmpty: true });
    setStage(state.stage);
    // Don't autogrow the draft editor — fixed-height scrollable pane.
    const draftEl = $("f_draft");
    if (draftEl) draftEl.style.height = "";
    autogrowAll($("tabChapter"));
  }

  function setStage(stage) {
    state.stage = stage;
    document.querySelectorAll("#stageTabs button").forEach((b) => {
      b.classList.toggle("on", b.dataset.stage === stage);
      b.classList.toggle("active", b.dataset.stage === stage);
    });
    $("stagePlan").classList.toggle("hidden", stage !== "plan");
    $("stageWrite").classList.toggle("hidden", stage !== "write");
    updateFieldsLabel();
    loadChat();
  }

  function scheduleSceneSave() {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveScene, 1000);
  }

  async function saveScene() {
    if (!state.chapterId) return;
    try {
      await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/scene`, {
        method: "PUT",
        body: JSON.stringify({
          place: $("sc_place").value, goal: $("sc_goal").value,
          obstacle: $("sc_obstacle").value, pov: $("sc_pov").value,
          time: $("sc_time").value, beats: $("sc_beats").value,
        }),
      });
      setSave("Saved");
    } catch { setSave("Couldn't save"); }
  }

  function scheduleDraftSave() {
    setSave("Saving…");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveDraft, 1000);
  }

  async function saveDraft() {
    if (!state.chapterId) return;
    try {
      await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/draft`, {
        method: "PUT",
        body: JSON.stringify({ prose: $("f_draft").value }),
      });
      setSave("Saved");
    } catch { setSave("Couldn't save"); }
  }

  function setNotesDeltaBar(delta) {
    const bar = $("notesDeltaBar");
    const preview = $("notesDeltaPreview");
    if (!bar || !preview) return;
    const text = (delta || "").trim();
    if (!text) {
      bar.classList.add("hidden");
      preview.textContent = "";
      return;
    }
    preview.textContent = text;
    bar.classList.remove("hidden");
  }

  function offerPendingNotesDelta(delta, { goContinuity = false } = {}) {
    const text = (delta || "").trim();
    state.pendingNotesDelta = text || null;
    setNotesDeltaBar(state.pendingNotesDelta);
    if (text && goContinuity) {
      setAiStatus("Summary saved — review suggested rolling-notes update on Continuity");
    }
  }

  async function applyPendingNotesDelta() {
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
    setNotesDeltaBar(state.pendingNotesDelta);
    const sums = data.summaries || [];
    $("summaryList").innerHTML = sums.length
      ? sums.map((s) => `
          <div class="field" style="margin:0.85rem 0" data-summary-card="${s.chapter_id}">
            <div class="field-label-row">
              <strong>Ch ${s.sort_order} ${esc(s.title || "")}</strong>
              <button type="button" class="btn" data-regen="${s.chapter_id}">Regenerate</button>
            </div>
            <textarea class="field-input" rows="4" data-summary="${s.chapter_id}" data-autogrow spellcheck="true">${esc(s.summary || "")}</textarea>
          </div>`).join("")
      : `<p class="note">No chapter summaries yet — they appear after Save chapter (or import).</p>`;
    $("summaryList").querySelectorAll("[data-summary]").forEach((ta) => {
      const chapterId = ta.dataset.summary;
      const save = async () => {
        try {
          await api(`/api/stories/${state.storyId}/chapters/${chapterId}/summary`, {
            method: "PUT",
            body: JSON.stringify({ summary: ta.value }),
          });
          setSave("Saved");
        } catch { setSave("Couldn't save"); }
      };
      ta.addEventListener("input", () => {
        setSave("Saving…");
        clearTimeout(state.saveTimer);
        state.saveTimer = setTimeout(save, 1000);
        autogrow(ta);
      });
      ta.addEventListener("blur", save);
    });
    autogrowAll($("summaryList"));
    $("summaryList").querySelectorAll("[data-regen]").forEach((b) => {
      b.onclick = async () => {
        setAiStatus("Regenerating summary…");
        try {
          const res = await api(`/api/stories/${state.storyId}/chapters/${b.dataset.regen}/summary/regenerate`, {
            method: "POST",
          });
          if (res && res.rolling_notes_delta) {
            offerPendingNotesDelta(res.rolling_notes_delta);
          }
          await loadContinuity();
          setAiStatus(res && res.rolling_notes_delta
            ? "Summary updated — suggested notes delta ready to Apply"
            : "Summary updated");
        } catch (e) {
          setAiStatus(e.message || "Summary failed");
        }
      };
    });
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

  async function loadSettings() {
    const s = await api("/api/settings");
    $("s_ollama_url").value = s.ollama_base_url || "";
    $("s_ollama_model").value = s.ollama_model || "";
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
    syncIdleSettingsUi();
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
    const ta = $("f_draft");
    const hint = $("rewriteSelHint");
    if (!btn || !ta) return;
    const wrap = document.querySelector('[data-md-field="draft"]');
    const inEdit = wrap && wrap.classList.contains("is-edit");
    const hasSel = inEdit && ta.selectionStart !== ta.selectionEnd && !!(ta.value.slice(ta.selectionStart, ta.selectionEnd).trim());
    btn.disabled = !!state.aiBusy;
    btn.classList.toggle("is-ready", hasSel && !state.aiBusy);
    btn.title = !inEdit
      ? "Switch Draft prose to Edit, select a passage, then click"
      : hasSel
        ? "Rewrite the selected passage"
        : "Select a passage in the draft, then click Rewrite selection…";
    if (hint) {
      if (!inEdit) {
        hint.innerHTML = "Switch to <strong>Edit</strong>, select the passage to fix, then click <strong>Rewrite selection…</strong> (button turns green when ready).";
      } else if (hasSel) {
        hint.innerHTML = "<strong>Ready.</strong> Click <strong>Rewrite selection…</strong> to fix the highlighted passage.";
      } else {
        hint.innerHTML = "Select the passage to fix in the editor, then click <strong>Rewrite selection…</strong> — the button turns green when a selection is ready.";
      }
    }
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
    const ta = $("f_draft");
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
    const ta = $("f_draft");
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

  async function applyDraftProse(prose, { highlight, status } = {}) {
    await api(`/api/stories/${state.storyId}/ai/apply-prose`, {
      method: "POST",
      body: JSON.stringify({
        chapter_id: state.chapterId,
        prose,
        mode: "replace",
      }),
    });
    const ta = $("f_draft");
    if (ta) ta.value = prose;
    setSave("Saved");
    if (highlight) markRewrittenRange(ta, highlight.start, highlight.end, status);
    else setMdFieldMode("draft", "edit");
    syncRewriteSelectionBtn();
  }

  async function undoRewrite() {
    if (!state.rewriteUndo.length || state.aiBusy) return;
    const ta = $("f_draft");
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
    const ta = $("f_draft");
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
    const ta = $("f_draft");
    const wrap = document.querySelector('[data-md-field="draft"]');
    const inEdit = wrap && wrap.classList.contains("is-edit");
    if (!inEdit) {
      setMdFieldMode("draft", "edit");
      setAiStatus("Switched to Edit — select a passage, then click Rewrite selection…");
      syncRewriteSelectionBtn();
      return;
    }
    if (!ta || ta.selectionStart === ta.selectionEnd || !ta.value.slice(ta.selectionStart, ta.selectionEnd).trim()) {
      setAiStatus("Select the passage to rewrite first (click-drag in the draft).");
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
    const ta = $("f_draft");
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
    await runJob("chapter_selection_rewrite", message, {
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
    return !!jobType && (jobType.endsWith("_extract") || jobType === "continuity_notes_extract");
  }

  function extractConfirmCopy(jobType) {
    if (jobType === "intake_extract") return "Updated the intake fields from our conversation.";
    if (jobType === "cast_extract") return "Updated the cast from our conversation.";
    if (jobType === "outline_extract") return "Updated chapter suggestions from our conversation.";
    if (jobType === "chapter_plan_extract") return "Applied the plan to the scene card and beats.";
    if (jobType === "continuity_notes_extract") return "Updated rolling notes from our conversation.";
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
      ? `Chapter · ${state.stage === "plan" ? "Plan" : "Write"}`
      : scope[0].toUpperCase() + scope.slice(1);
    $("chatScope").textContent = label;
    updateFieldsLabel();

    if (HANDOFF_CHAIN[scope]) {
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
    const result = await api(`/api/stories/${state.storyId}/ai/apply`, {
      method: "POST",
      body: JSON.stringify({
        job_type: state.pendingJobType,
        parsed: state.pendingParsed,
        character_id: state.selectedChar || null,
        chapter_id: state.chapterId || null,
      }),
    });
    state.pendingParsed = null;
    $("applyBar").classList.remove("hidden");
    setAiStatus("Fields updated — Undo available");
    if (state.tab === "intake") await loadCanon();
    if (state.tab === "cast") {
      if (result && result.selected_id) state.selectedChar = result.selected_id;
      else if (result && result.created_ids && result.created_ids[0]) {
        state.selectedChar = result.created_ids[0];
      }
      await loadCast();
    }
    if (state.tab === "outline") await loadOutline();
    if (state.tab === "continuity") await loadContinuity();
    if (state.tab === "chapter") await loadChapterWorkspace();
    await refreshMeter();
  }

  async function runJob(jobType, message, opts = {}) {
    if (state.aiBusy) return;
    setBusy(true);
    state.pendingParsed = null;
    state.pendingProse = null;
    state.pendingJobType = jobType;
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
      chapter_id: state.chapterId || null,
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
      if (!res.ok) throw new Error("AI request failed");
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
            if (phase === "connecting") startElapsed("Connecting to Ollama on your PC…");
            else if (phase === "loading_model") {
              startElapsed("Loading model on PC… often 20–40s the first time after idle");
            } else if (phase === "generating") {
              const draftish = ["chapter_draft", "chapter_continue", "chapter_revise"].includes(jobType);
              if (jobType === "chapter_draft_review") startElapsed("Reviewing draft…");
              else if (jobType === "chapter_selection_rewrite") startElapsed("Rewriting selection…");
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
              if (opts.fillDraft) $("f_draft").value = (opts.appendDraft ? ($("f_draft").value || "") : "") + assistantEl.textContent;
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
            } else if (jobType === "chapter_selection_rewrite") {
              const raw = stripModelFences(ev.text || assistantEl.textContent || "");
              const meta = state.selectionRewrite;
              const ta = $("f_draft");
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
            } else if (jobType === "chapter_draft_review") {
              state.pendingProse = stripModelFences(ev.text || "");
              await api(`/api/stories/${state.storyId}/ai/apply-prose`, {
                method: "POST",
                body: JSON.stringify({
                  chapter_id: state.chapterId,
                  prose: state.pendingProse,
                  mode: "replace",
                }),
              });
              const draft = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/draft`);
              $("f_draft").value = draft.prose || "";
              setMdFieldMode("draft", "preview");
              setSave("Saved");
              assistantEl.showExtract({
                confirmation: "Self-review complete — draft updated for continuity and sense.",
                raw: state.pendingProse,
              });
              setAiStatus("Self-review complete");
            } else if (["chapter_draft", "chapter_continue", "chapter_revise"].includes(jobType)) {
              state.pendingProse = ev.text || "";
              state.pendingJobType = jobType;
              assistantEl.finalize();
              // Auto-apply prose to draft
              const mode = jobType === "chapter_continue" ? "append" : "replace";
              await api(`/api/stories/${state.storyId}/ai/apply-prose`, {
                method: "POST",
                body: JSON.stringify({
                  chapter_id: state.chapterId,
                  prose: state.pendingProse,
                  mode,
                }),
              });
              const draft = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/draft`);
              $("f_draft").value = draft.prose || "";
              setMdFieldMode("draft", "preview");
              setSave("Saved");
              setAiStatus("Draft updated");
              // Heuristic cutoff: very short vs headroom
              if (ev.meter && ev.meter.headroom_warning) {
                state.lastDoneWasCutoff = true;
                $("continueBar").classList.remove("hidden");
              }
              // Optional second pass (Settings → Self-review chapter drafts)
              if (state.draftSelfReview && !opts.skipSelfReview) {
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
            if (code === "unreachable") {
              setAiStatus("Can't reach Ollama. Is it running on the PC?");
            } else if (code === "stopped") setAiStatus("Stopped.");
            else setAiStatus(`Error: ${code}`);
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
            "chapter_draft_review",
            "Review the current draft for prop/wardrobe continuity, physically coherent action, natural dialogue, and fidelity to the scene beats and recent chat. Return the full corrected chapter prose only.",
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
    $("moreMenu").classList.remove("open");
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
    if (tab === "outline") await loadOutline();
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
  }

  async function lockNow() {
    if (!state.storyId) return;
    try { await api(`/api/stories/${state.storyId}/lock`, { method: "POST" }); } catch {}
    state.token = null;
    stopPolling();
    stopElapsed();
    $("idleModal").classList.add("hidden");
    $("idleModal").classList.remove("open");
    setLockUi(false);
    setSave("—");
    setMeter(null);
    state.pendingNotesDelta = null;
    setNotesDeltaBar(null);
    stopTts();
    show("viewList");
    await loadStories();
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(async () => {
      if (!state.token || !state.storyId) return;
      try {
        const s = await api(`/api/stories/${state.storyId}/session`);
        if (!s.unlocked) { await lockNow(); return; }
        if (s.needs_warning) {
          $("idleModal").classList.remove("hidden");
          $("idleModal").classList.add("open");
        }
      } catch (e) {
        if (e.status === 401) await lockNow();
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
  $("btnUnlockCancel").onclick = () => show("viewList");
  $("showInactive").onchange = () => loadStories();

  $("btnCreate").onclick = async () => {
    try {
      const passwordless = !!($("createNoPassword") && $("createNoPassword").checked);
      const data = await api("/api/stories", {
        method: "POST",
        body: JSON.stringify(
          passwordless
            ? { passwordless: true }
            : {
                password: $("createPw").value,
                password_confirm: $("createPw2").value,
                passwordless: false,
              },
        ),
      });
      // Optional list label is stored after unlock via canon if provided
      const label = ($("createLabel") && $("createLabel").value || "").trim();
      await enterStory(data.id, data.session_token);
      if (label) {
        try {
          await api(`/api/stories/${state.storyId}/canon`, {
            method: "PUT",
            body: JSON.stringify({ list_label: label, working_title: label }),
          });
          $("brand").textContent = label;
          if ($("f_working_title")) $("f_working_title").value = label;
        } catch {}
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

  document.querySelectorAll("[data-scene]").forEach((el) => {
    el.addEventListener("input", scheduleSceneSave);
    el.addEventListener("blur", saveScene);
  });
  $("f_draft").addEventListener("input", scheduleDraftSave);
  $("f_draft").addEventListener("blur", saveDraft);

  $("btnNextWrite").onclick = () => setStage("write");
  document.querySelectorAll("#stageTabs button").forEach((b) => {
    b.onclick = () => setStage(b.dataset.stage);
  });
  $("btnBackOutline").onclick = () => switchTab("outline");
  $("btnBackManuscript").onclick = () => switchTab("manuscript");
  $("btnBackFullStory").onclick = () => switchTab("fullstory");
  $("btnCancelChapter").onclick = () => {
    const ret = state.chapterReturn;
    switchTab(ret === "manuscript" || ret === "fullstory" ? ret : "outline");
  };

  $("btnWriteDraft").onclick = () => {
    runJob("chapter_draft", "Write the chapter draft from the scene card and beats.");
  };
  $("btnContinueDraft").onclick = () => {
    runJob("chapter_continue", "Continue the draft from where it left off. Do not restart.");
  };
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
    runJob("chapter_continue", "Continue the draft from where it left off. Do not restart.");
  };

  $("btnPasteDraft").onclick = () => {
    $("pasteProse").value = $("f_draft").value || "";
    openModal("pasteModal");
  };
  $("btnPasteCancel").onclick = () => closeModal("pasteModal");
  $("btnPasteSave").onclick = async () => {
    $("f_draft").value = $("pasteProse").value;
    await saveDraft();
    setMdFieldMode("draft", "preview", { preferPreviewIfEmpty: true });
    closeModal("pasteModal");
  };

  wireMdField("beats");
  wireMdField("draft");

  $("btnSaveChapter").onclick = async () => {
    await saveDraft();
    $("saveChapterMsg").textContent = "Saving chapter + summary…";
    try {
      const res = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/save`, {
        method: "POST",
      });
      $("saveChapterMsg").textContent = "Saved to Manuscript";
      if (res.rolling_notes_delta) {
        offerPendingNotesDelta(res.rolling_notes_delta);
        await switchTab("continuity");
        setAiStatus("Saved to Manuscript — review suggested rolling-notes update below");
      } else {
        await switchTab("manuscript");
      }
    } catch (e) {
      $("saveChapterMsg").textContent = e.message || "Save failed";
    }
  };

  $("btnVersions").onclick = async () => {
    const data = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/versions`);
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
        const ver = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/versions/${el.dataset.vid}`);
        $("versionPreview").textContent = ver.prose || "";
        $("btnRestoreVersion").disabled = false;
      };
    });
    openModal("versionsModal");
  };
  $("btnCloseVersions").onclick = () => closeModal("versionsModal");
  $("btnRestoreVersion").onclick = async () => {
    if (!state.selectedVersion) return;
    if (!confirm("Replace current draft with this version? Your current draft will be kept as a new version first.")) return;
    await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/versions/${state.selectedVersion}/restore`, {
      method: "POST",
    });
    const draft = await api(`/api/stories/${state.storyId}/chapters/${state.chapterId}/draft`);
    $("f_draft").value = draft.prose || "";
    setMdFieldMode("draft", "preview", { preferPreviewIfEmpty: true });
    setSave("Saved");
    closeModal("versionsModal");
  };

  $("btnImport").onclick = () => {
    $("importTitle").value = "";
    $("importAfter").value = "";
    $("importPov").value = "";
    $("importPurpose").value = "";
    $("importTurn").value = "";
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
        pov_name: $("importPov").value || null,
        purpose: $("importPurpose").value || null,
        turn: $("importTurn").value || null,
      }),
    });
    closeModal("importModal");
    const delta = res && res.summary && res.summary.rolling_notes_delta;
    if (delta) offerPendingNotesDelta(delta);
    await loadManuscript();
  };

  if ($("btnApplyNotesDelta")) {
    $("btnApplyNotesDelta").onclick = () => applyPendingNotesDelta();
  }
  if ($("btnDismissNotesDelta")) {
    $("btnDismissNotesDelta").onclick = () => {
      state.pendingNotesDelta = null;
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
        runJob(
          "chapter_revise",
          $("chatInput").value.trim() || "Apply the latest revision feedback to the full draft.",
        );
        return;
      }
      return;
    }
    const msg = $("chatInput").value.trim()
      || "Extract field updates as JSON from our conversation and the current pack.";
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
    await api(`/api/stories/${state.storyId}/chat/${scope}${q}`, { method: "DELETE" });
    state.pendingParsed = null;
    $("applyBar").classList.add("hidden");
    $("continueBar").classList.add("hidden");
    setAiStatus("Chat cleared");
    await loadChat();
  };

  $("btnChatExpand").onclick = () => setChatDrawer(!state.chatDrawerOpen);
  $("chatScrim").onclick = () => setChatDrawer(false);

  $("btnMore").onclick = (e) => {
    e.stopPropagation();
    $("moreMenu").classList.toggle("open");
  };
  document.addEventListener("click", () => $("moreMenu").classList.remove("open"));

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
  $("btnPingOllama").onclick = async () => {
    const r = await api("/api/health/ollama");
    $("settingsMsg").textContent = r.ok ? "Ollama reachable" : "Unreachable";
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
      const draft = ($("f_draft") && $("f_draft").value || "").trim();
      if (!draft) {
        setTtsBar({ text: "Draft is empty.", warn: true, showStop: false, showRetry: false });
        return;
      }
      await saveDraft();
      speakChapter({ source: "draft", chapterId: state.chapterId, label: "draft" });
    };
  }
  if ($("btnTtsStop")) $("btnTtsStop").onclick = () => stopTts();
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

  if ($("btnToggleCanonOpt")) {
    $("btnToggleCanonOpt").onclick = () => {
      const panel = $("opt-canon");
      if (!panel) return;
      const open = !panel.classList.contains("open");
      panel.classList.toggle("open", open);
      $("btnToggleCanonOpt").textContent = open ? "Hide optional" : "Show optional";
    };
  }
  if ($("btnToggleOutlineOpt")) {
    $("btnToggleOutlineOpt").onclick = () => {
      state.outlineOptOpen = !state.outlineOptOpen;
      document.querySelectorAll("[data-opt-outline]").forEach((p) => {
        p.classList.toggle("open", state.outlineOptOpen);
      });
      $("btnToggleOutlineOpt").textContent = state.outlineOptOpen
        ? "Hide optional fields on cards"
        : "Show optional fields on cards";
    };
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

  setLockUi(false);
  show("viewList");
  loadStories().catch((e) => {
    $("storyList").innerHTML = `<p class="error-text">Could not load stories: ${esc(e.message)}</p>`;
  });
})();
