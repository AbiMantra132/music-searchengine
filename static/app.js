/* ==========================================================================
   Stanza Frontend Application
   Modular vanilla JS components preserving full IR search capabilities
   ========================================================================== */

const dom = {
  page: document.getElementById("page"),
  heroCopy: document.getElementById("hero-copy"),
  suggestions: document.getElementById("prompt-chips"),
  form: document.getElementById("search-form"),
  searchBar: document.getElementById("search-bar"),
  input: document.getElementById("query-input"),
  validationMsg: document.getElementById("search-validation-msg"),
  clearBtn: document.getElementById("clear-btn"),
  kbdHint: document.getElementById("kbd-hint"),
  brandLink: document.getElementById("brand-link"),
  randomSongBtn: document.getElementById("random-song-btn"),
  corpusStat: document.getElementById("corpus-stat"),
  modelStat: document.getElementById("model-stat"),
  resultsArea: document.getElementById("results-area"),
  resultsMeta: document.getElementById("results-meta"),
  resultsList: document.getElementById("results-list"),
  filterTabs: Array.from(document.querySelectorAll(".filter-tab")),
  modeSelect: document.getElementById("mode-select"),
  topkSelect: document.getElementById("topk-select"),
  detailArea: document.getElementById("detail-area"),
  detailCard: document.getElementById("detail-card"),
  backBtn: document.getElementById("back-btn"),
  backBtnLabel: document.getElementById("back-btn-label"),
};

const VALID_SCOPES = new Set(["all", "lyrics", "title", "artist"]);
const VALID_MODES = new Set(["hybrid", "phrase", "proximity", "bm25", "fuzzy"]);
const VALID_TOPK = new Set([5, 10, 20]);
const SCOPE_LABELS = {
  all: "Semua",
  lyrics: "Lirik",
  title: "Judul",
  artist: "Artis",
};
const MODE_LABELS = {
  hybrid: "Hybrid",
  bm25: "BM25",
  phrase: "Phrase",
  proximity: "Proximity",
  fuzzy: "Fuzzy",
};
const MODE_DESCRIPTIONS = {
  hybrid: "Hybrid (BM25 + Phrase + Proximity + Fuzzy)",
  bm25: "Okapi BM25",
  phrase: "Exact & Partial Phrase",
  proximity: "Term Proximity",
  fuzzy: "Trigram + Levenshtein Fuzzy",
};

const state = {
  controller: null,
  lastSearch: null,
  scope: "all",
  mode: "hybrid",
  topK: 10,
  fuzzy: true,
};

/* ==========================================================================
   Utilities & Accessible Form Validation
   ========================================================================== */

function formatNumber(num) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return null;
  return Number(num).toLocaleString("id-ID");
}

function formatCompactStreams(num) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return null;
  const val = Number(num);
  if (val >= 1_000_000_000) {
    return `${(val / 1_000_000_000).toLocaleString("id-ID", { maximumFractionDigits: 2 })} M streams`;
  }
  if (val >= 1_000_000) {
    return `${(val / 1_000_000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} Jt streams`;
  }
  if (val >= 1_000) {
    return `${(val / 1_000).toLocaleString("id-ID", { maximumFractionDigits: 0 })} Rb streams`;
  }
  return `${val.toLocaleString("id-ID")} streams`;
}

function formatScore(score, mode) {
  const num = Number(score || 0);
  if (mode === "bm25") {
    return `BM25 ${num.toFixed(2)}`;
  }
  return `Skor ${num.toFixed(3)}`;
}

function linkValidationError(shown) {
  const errorId = dom.input.dataset.error;
  if (!errorId) return;
  const ids = (dom.input.getAttribute("aria-describedby") || "")
    .split(/\s+/)
    .filter((id) => id && id !== errorId);
  if (shown) ids.push(errorId);
  if (ids.length) {
    dom.input.setAttribute("aria-describedby", ids.join(" "));
  } else {
    dom.input.removeAttribute("aria-describedby");
  }
}

function setSearchValidationError(message) {
  if (!dom.validationMsg) return;
  if (message) {
    dom.validationMsg.textContent = message;
    dom.validationMsg.hidden = false;
    dom.searchBar.classList.add("is-invalid");
    dom.input.setAttribute("aria-invalid", "true");
    linkValidationError(true);
  } else {
    dom.validationMsg.textContent = "";
    dom.validationMsg.hidden = true;
    dom.searchBar.classList.remove("is-invalid");
    dom.input.setAttribute("aria-invalid", "false");
    linkValidationError(false);
  }
}

function buildHighlightedParagraph(text, query, className, extraTerms = []) {
  const container = document.createElement("p");
  container.className = className;

  const rawWords = (query || "")
    .toLowerCase()
    .replace(/[^a-z\s]/g, " ")
    .split(/\s+/)
    .filter((w) => w.length >= 2);

  const stemWords = (extraTerms || [])
    .map((t) => String(t).toLowerCase().trim())
    .filter((t) => t.length >= 3);

  const terms = Array.from(new Set([...rawWords, ...stemWords])).sort((a, b) => b.length - a.length);

  if (!terms.length || !text) {
    container.textContent = text || "";
    return container;
  }

  const escaped = terms.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`\\b(${escaped.join("|")})`, "gi");
  let lastIndex = 0;
  let match;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      container.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const mark = document.createElement("mark");
    mark.textContent = match[0];
    container.appendChild(mark);
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    container.appendChild(document.createTextNode(text.slice(lastIndex)));
  }
  return container;
}

/* ==========================================================================
   View Management & Control Synchronization
   ========================================================================== */

function setViewMode(view) {
  const isHome = view === "home";
  const isResults = view === "results";
  const isDetail = view === "detail";

  dom.page.classList.toggle("has-results", !isHome);
  dom.heroCopy.hidden = !isHome;
  dom.suggestions.hidden = !isHome;
  dom.resultsArea.hidden = !isResults;
  dom.detailArea.hidden = !isDetail;
}

function updateInputAffordances() {
  const hasText = dom.input.value.length > 0;
  dom.clearBtn.hidden = !hasText;
  dom.kbdHint.hidden = hasText;
  if (dom.input.value.trim().length > 0) {
    setSearchValidationError("");
  }
}

function syncFilterTabs() {
  for (const tab of dom.filterTabs) {
    const active = tab.dataset.scope === state.scope;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
  }
}

function syncSearchControls() {
  if (dom.modeSelect && dom.modeSelect.value !== state.mode) {
    dom.modeSelect.value = state.mode;
  }
  if (dom.topkSelect) {
    const topKStr = String(state.topK);
    if (!Array.from(dom.topkSelect.options).some((opt) => opt.value === topKStr)) {
      const opt = document.createElement("option");
      opt.value = topKStr;
      opt.textContent = topKStr;
      dom.topkSelect.appendChild(opt);
    }
    dom.topkSelect.value = topKStr;
  }
  if (dom.modelStat) {
    dom.modelStat.textContent = `Model: ${MODE_DESCRIPTIONS[state.mode] || state.mode}`;
  }
}

/* ==========================================================================
   LoadingSkeleton, EmptyState & ErrorState Components
   ========================================================================== */

function createSearchSkeleton(count = 4, query = "") {
  const wrap = document.createElement("div");
  wrap.className = "skeleton-list";
  wrap.setAttribute("aria-busy", "true");

  const sr = document.createElement("span");
  sr.className = "sr-only";
  sr.textContent = query ? `Mencari lagu untuk "${query}"...` : "Memuat hasil pencarian...";
  wrap.appendChild(sr);

  for (let i = 0; i < count; i += 1) {
    const row = document.createElement("div");
    row.className = "skeleton-row";
    row.setAttribute("aria-hidden", "true");

    const l1 = document.createElement("div");
    l1.className = "skeleton-line skeleton-line--title";
    const l2 = document.createElement("div");
    l2.className = "skeleton-line skeleton-line--artist";
    const l3 = document.createElement("div");
    l3.className = "skeleton-line skeleton-line--snippet";
    const l4 = document.createElement("div");
    l4.className = "skeleton-line skeleton-line--short";

    row.append(l1, l2, l3, l4);
    wrap.appendChild(row);
  }
  return wrap;
}

function createDetailSkeleton() {
  const wrap = document.createElement("div");
  wrap.className = "skeleton-list";
  wrap.setAttribute("aria-busy", "true");

  const sr = document.createElement("span");
  sr.className = "sr-only";
  sr.textContent = "Memuat detail dan lirik lagu...";
  wrap.appendChild(sr);

  const row = document.createElement("div");
  row.className = "skeleton-row";
  row.style.borderBottom = "none";
  row.setAttribute("aria-hidden", "true");

  const widths = ["52%", "28%", "92%", "85%", "78%", "90%", "66%"];
  widths.forEach((w, idx) => {
    const line = document.createElement("div");
    line.className = idx === 0 ? "skeleton-line skeleton-line--title" : "skeleton-line";
    line.style.width = w;
    row.appendChild(line);
  });

  wrap.appendChild(row);
  return wrap;
}

function createEmptyState(query, activeScope, activeMode) {
  const card = document.createElement("div");
  card.className = "state-card";

  const title = document.createElement("h2");
  title.className = "state-title";
  title.textContent = "Belum menemukan lagu yang kamu cari.";

  const desc = document.createElement("p");
  desc.className = "state-desc";
  if (activeScope !== "all") {
    desc.textContent = `Tidak ada kecocokan di filter ${SCOPE_LABELS[activeScope]} (model ${MODE_LABELS[activeMode] || activeMode}). Coba cari di semua kategori atau ganti model ke Hybrid.`;
  } else if (activeMode !== "hybrid") {
    desc.textContent = `Tidak ada hasil menggunakan model ${MODE_LABELS[activeMode] || activeMode}. Coba gunakan model Hybrid agar pencarian lebih toleran terhadap urutan kata dan typo.`;
  } else {
    desc.textContent = "Coba gunakan potongan lirik lain atau periksa kembali kata kuncinya.";
  }

  card.append(title, desc);

  if (activeScope !== "all" || activeMode !== "hybrid") {
    const actions = document.createElement("div");
    actions.className = "state-actions";

    if (activeScope !== "all") {
      const resetScopeBtn = document.createElement("button");
      resetScopeBtn.type = "button";
      resetScopeBtn.className = "secondary-btn";
      resetScopeBtn.textContent = "Cari di Semua";
      resetScopeBtn.addEventListener("click", () => {
        state.scope = "all";
        syncFilterTabs();
        runSearch(query, true);
      });
      actions.appendChild(resetScopeBtn);
    }

    if (activeMode !== "hybrid") {
      const resetModeBtn = document.createElement("button");
      resetModeBtn.type = "button";
      resetModeBtn.className = "secondary-btn";
      resetModeBtn.textContent = "Gunakan Model Hybrid";
      resetModeBtn.addEventListener("click", () => {
        state.mode = "hybrid";
        syncSearchControls();
        runSearch(query, true);
      });
      actions.appendChild(resetModeBtn);
    }

    card.appendChild(actions);
  }

  return card;
}

function createErrorState(titleText, descText, retryFn = null) {
  const card = document.createElement("div");
  card.className = "state-card state-card--error";

  const title = document.createElement("h2");
  title.className = "state-title";
  title.textContent = titleText;

  const desc = document.createElement("p");
  desc.className = "state-desc";
  desc.textContent = descText;

  card.append(title, desc);

  if (retryFn) {
    const actions = document.createElement("div");
    actions.className = "state-actions";

    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "secondary-btn";
    retryBtn.textContent = "Coba lagi";
    retryBtn.addEventListener("click", retryFn);

    actions.appendChild(retryBtn);
    card.appendChild(actions);
  }

  return card;
}

/* ==========================================================================
   ResultItem & ResultsList Components
   ========================================================================== */

function createIRDisclosure(item) {
  const scores = item.scores || {};
  const details = document.createElement("details");
  details.className = "ir-disclosure";

  const summary = document.createElement("summary");
  summary.className = "ir-summary";
  summary.textContent = "Detail relevansi";
  details.appendChild(summary);

  const panel = document.createElement("div");
  panel.className = "ir-panel";

  const bars = document.createElement("div");
  bars.className = "ir-bars";

  const metrics = [
    ["Judul", scores.title || 0, `${Math.round((scores.title || 0) * 100)}%`],
    ["Artis", scores.artist || 0, `${Math.round((scores.artist || 0) * 100)}%`],
    ["Frasa", scores.phrase || 0, Number(scores.phrase || 0).toFixed(2)],
    ["BM25", scores.bm25_norm || 0, Number(scores.bm25 || 0).toFixed(2)],
    ["Proximity", scores.proximity || 0, Number(scores.proximity || 0).toFixed(2)],
    ["Fuzzy", scores.fuzzy || 0, Number(scores.fuzzy || 0).toFixed(2)],
  ];

  for (const [label, ratio, displayVal] of metrics) {
    const metricEl = document.createElement("div");
    metricEl.className = "ir-metric";

    const head = document.createElement("div");
    head.className = "ir-metric-head";

    const labelEl = document.createElement("span");
    labelEl.textContent = label;

    const valEl = document.createElement("span");
    valEl.className = "ir-metric-val";
    valEl.textContent = displayVal;

    head.append(labelEl, valEl);

    const track = document.createElement("div");
    track.className = "ir-bar-track";

    const fill = document.createElement("div");
    fill.className = "ir-bar-fill";
    fill.style.width = `${Math.max(0, Math.min(100, Math.round(Number(ratio) * 100)))}%`;

    track.appendChild(fill);
    metricEl.append(head, track);
    bars.appendChild(metricEl);
  }

  panel.appendChild(bars);

  const matchedTerms = item.matched_terms || [];
  if (matchedTerms.length > 0) {
    const termsRow = document.createElement("div");
    termsRow.className = "ir-terms";

    const label = document.createElement("span");
    label.textContent = "Kata indeks cocok:";
    termsRow.appendChild(label);

    for (const term of matchedTerms) {
      const chip = document.createElement("span");
      chip.className = "ir-term-tag";
      chip.textContent = term;
      termsRow.appendChild(chip);
    }
    panel.appendChild(termsRow);
  }

  details.appendChild(panel);
  return details;
}

function createResultItem(item, data, index) {
  const row = document.createElement("article");
  row.className = "result-item";
  row.style.setProperty("--row-idx", String(Math.min(index, 6)));

  const top = document.createElement("div");
  top.className = "result-top";

  const titleGroup = document.createElement("div");
  titleGroup.className = "result-title-group";

  const rankBadge = document.createElement("span");
  rankBadge.className = "result-rank";
  rankBadge.textContent = `#${index + 1}`;

  const titleEl = document.createElement("h2");
  titleEl.className = "result-title";

  const link = document.createElement("a");
  link.className = "result-link";
  const detailUrl = new URL(window.location.origin + "/");
  detailUrl.searchParams.set("song", item.doc_id);
  if (data.query) {
    detailUrl.searchParams.set("q", data.query);
    if (data.scope && data.scope !== "all") detailUrl.searchParams.set("scope", data.scope);
    if (data.mode && data.mode !== "hybrid") detailUrl.searchParams.set("mode", data.mode);
    if (data.top_k && data.top_k !== 10) detailUrl.searchParams.set("top_k", String(data.top_k));
  }
  link.href = detailUrl.pathname + detailUrl.search;
  link.textContent = item.song_name || "Judul tidak diketahui";
  link.addEventListener("click", (e) => {
    e.preventDefault();
    openSongDetail(item.doc_id, data.query, true);
  });

  titleEl.appendChild(link);
  titleGroup.append(rankBadge, titleEl);

  const scoreBadge = document.createElement("span");
  scoreBadge.className = "result-score-pill";
  scoreBadge.textContent = formatScore(item.score, data.mode || state.mode);

  top.append(titleGroup, scoreBadge);

  const byline = document.createElement("div");
  byline.className = "result-byline";

  const artistEl = document.createElement("p");
  artistEl.className = "result-artist";
  artistEl.textContent = item.artist_name || "Artis tidak diketahui";
  byline.appendChild(artistEl);

  const info = item.chart_info || {};
  const metaParts = [];
  if (info.peak_position !== null && info.peak_position !== undefined) {
    metaParts.push(`Puncak #${info.peak_position}`);
  }
  const streams = formatCompactStreams(info.total_streams);
  if (streams) {
    metaParts.push(streams);
  }
  if (metaParts.length > 0) {
    const metaInline = document.createElement("span");
    metaInline.className = "result-meta-inline";
    metaInline.textContent = metaParts.join(" · ");
    byline.appendChild(metaInline);
  }

  const snippetEl = buildHighlightedParagraph(
    item.snippet,
    data.query,
    "result-snippet",
    item.matched_terms
  );

  row.append(top, byline, snippetEl, createIRDisclosure(item));
  return row;
}

function renderResults(data) {
  state.lastSearch = data;
  setViewMode("results");
  syncFilterTabs();
  syncSearchControls();
  dom.resultsList.innerHTML = "";

  const modeLabel = MODE_LABELS[data.mode || state.mode] || data.mode || state.mode;
  const topKVal = data.top_k || state.topK;

  if (!data.results || data.results.length === 0) {
    dom.resultsMeta.textContent = `0 hasil · ${data.elapsed_ms} ms · Model ${modeLabel} (Top-${topKVal})`;
    dom.resultsList.appendChild(
      createEmptyState(data.query, data.scope || state.scope, data.mode || state.mode)
    );
    return;
  }

  dom.resultsMeta.textContent = `${data.total} hasil · ${data.elapsed_ms} ms · Model ${modeLabel} (Top-${topKVal})`;

  data.results.forEach((item, index) => {
    dom.resultsList.appendChild(createResultItem(item, data, index));
  });
}

/* ==========================================================================
   SongDetail Component
   ========================================================================== */

function renderSongDetail(song, query) {
  setViewMode("detail");
  dom.detailCard.innerHTML = "";

  dom.backBtnLabel.textContent = query ? "Kembali ke hasil pencarian" : "Kembali ke beranda";

  const header = document.createElement("div");
  header.className = "detail-header";

  const titleWrap = document.createElement("div");

  const titleEl = document.createElement("h1");
  titleEl.className = "detail-title";
  titleEl.textContent = song.song_name || "Judul tidak diketahui";

  const artistEl = document.createElement("p");
  artistEl.className = "detail-artist";
  artistEl.textContent = song.artist_name || "Artis tidak diketahui";

  titleWrap.append(titleEl, artistEl);

  const actions = document.createElement("div");
  actions.className = "detail-actions";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "secondary-btn";
  copyBtn.textContent = "Salin lirik";
  copyBtn.addEventListener("click", async () => {
    const payload = `${song.song_name} - ${song.artist_name}\n\n${song.lyrics || ""}`.trim();
    try {
      await navigator.clipboard.writeText(payload);
      copyBtn.textContent = "Lirik tersalin";
    } catch {
      copyBtn.textContent = "Gagal menyalin";
    }
    window.setTimeout(() => {
      copyBtn.textContent = "Salin lirik";
    }, 2000);
  });
  actions.appendChild(copyBtn);

  header.append(titleWrap, actions);
  dom.detailCard.appendChild(header);

  const info = song.chart_info || {};
  const metaRows = [];
  if (info.peak_position !== null && info.peak_position !== undefined) {
    const peak = info.peak_note ? `#${info.peak_position} ${info.peak_note}` : `#${info.peak_position}`;
    metaRows.push(["Posisi puncak", peak]);
  }
  if (info.weeks_on_chart !== null && info.weeks_on_chart !== undefined) {
    metaRows.push(["Lama di chart", `${formatNumber(info.weeks_on_chart)} minggu`]);
  }
  if (info.top_10_weeks !== null && info.top_10_weeks !== undefined) {
    metaRows.push(["Minggu di Top 10", `${formatNumber(info.top_10_weeks)} minggu`]);
  }
  if (info.peak_streams !== null && info.peak_streams !== undefined) {
    metaRows.push(["Peak streams", formatNumber(info.peak_streams)]);
  }
  if (info.total_streams !== null && info.total_streams !== undefined) {
    metaRows.push(["Total streams", formatNumber(info.total_streams)]);
  }

  if (metaRows.length > 0) {
    const strip = document.createElement("dl");
    strip.className = "detail-meta-strip";

    for (const [label, value] of metaRows) {
      const cell = document.createElement("div");
      cell.className = "meta-cell";

      const dt = document.createElement("dt");
      dt.className = "meta-label";
      dt.textContent = label;

      const dd = document.createElement("dd");
      dd.className = "meta-value";
      dd.style.margin = "0";
      dd.textContent = value;

      cell.append(dt, dd);
      strip.appendChild(cell);
    }
    dom.detailCard.appendChild(strip);
  }

  const lyricsSection = document.createElement("div");
  lyricsSection.className = "detail-lyrics-section";

  const lyricsBar = document.createElement("div");
  lyricsBar.className = "detail-lyrics-bar";

  const lyricsLabel = document.createElement("h2");
  lyricsLabel.className = "detail-lyrics-label";
  lyricsLabel.textContent = "Lirik";
  lyricsBar.appendChild(lyricsLabel);

  if (query) {
    const pill = document.createElement("span");
    pill.className = "highlight-pill";
    pill.textContent = `Sorotan: "${query}"`;
    lyricsBar.appendChild(pill);
  }

  const lyricsEl = buildHighlightedParagraph(
    song.lyrics || "Lirik tidak tersedia.",
    query,
    "detail-lyrics"
  );

  lyricsSection.append(lyricsBar, lyricsEl);
  dom.detailCard.appendChild(lyricsSection);
}

/* ==========================================================================
   Data Fetching (Search, Detail, Corpus Info, Random Song)
   ========================================================================== */

async function loadCorpusInfo() {
  try {
    const resp = await fetch("/api/health");
    if (!resp.ok) {
      dom.corpusStat.textContent = "Katalog tidak terjangkau";
      return;
    }
    const data = await resp.json();
    const parts = [];
    if (data.dataset_label) {
      parts.push(data.dataset_label);
    }
    if (typeof data.num_docs === "number") {
      parts.push(`${formatNumber(data.num_docs)} lagu`);
    }
    if (typeof data.vocab_size === "number" && data.vocab_size > 0) {
      parts.push(`${formatNumber(data.vocab_size)} term`);
    }
    dom.corpusStat.textContent = parts.join(" · ") || "Katalog siap";
  } catch {
    dom.corpusStat.textContent = "Katalog tidak terjangkau";
  }
}

async function runSearch(query, syncHistory = true) {
  const trimmed = query.trim();
  if (!trimmed) {
    setSearchValidationError("Masukkan potongan lirik, judul lagu, atau nama artis terlebih dahulu.");
    dom.input.focus();
    return;
  }

  setSearchValidationError("");

  if (state.controller) {
    state.controller.abort();
  }
  state.controller = new AbortController();

  if (syncHistory) {
    const url = new URL(window.location.href);
    url.search = "";
    url.searchParams.set("q", trimmed);
    if (state.scope !== "all") url.searchParams.set("scope", state.scope);
    if (state.mode !== "hybrid") url.searchParams.set("mode", state.mode);
    if (state.topK !== 10) url.searchParams.set("top_k", String(state.topK));
    window.history.pushState(
      { q: trimmed, scope: state.scope, mode: state.mode, topK: state.topK },
      "",
      url
    );
  }

  setViewMode("results");
  syncFilterTabs();
  syncSearchControls();
  dom.resultsMeta.textContent = "Mencari...";
  dom.resultsList.innerHTML = "";
  dom.resultsList.appendChild(createSearchSkeleton(4, trimmed));

  try {
    const params = new URLSearchParams({
      q: trimmed,
      mode: state.mode,
      scope: state.scope,
      top_k: String(state.topK),
      fuzzy: String(state.fuzzy),
    });
    const response = await fetch(`/api/search?${params.toString()}`, {
      signal: state.controller.signal,
    });
    const data = await response.json();
    if (!response.ok) {
      dom.resultsMeta.textContent = "";
      dom.resultsList.innerHTML = "";
      dom.resultsList.appendChild(
        createErrorState(
          "Pencarian tidak dapat diproses.",
          data.error || "Periksa kata kunci pencarian lalu coba lagi."
        )
      );
      return;
    }
    renderResults(data);
    window.scrollTo({ top: 0, behavior: "instant" });
  } catch (err) {
    if (err.name === "AbortError") return;
    dom.resultsMeta.textContent = "";
    dom.resultsList.innerHTML = "";
    dom.resultsList.appendChild(
      createErrorState(
        "Pencarian tidak dapat diproses saat ini.",
        "Periksa koneksi ke server lokal lalu coba lagi.",
        () => runSearch(trimmed, false)
      )
    );
  }
}

async function openSongDetail(docId, query, syncHistory = true) {
  setSearchValidationError("");
  if (state.controller) {
    state.controller.abort();
  }
  state.controller = new AbortController();

  if (syncHistory) {
    const url = new URL(window.location.href);
    url.searchParams.set("song", docId);
    if (query) {
      url.searchParams.set("q", query);
      if (state.scope !== "all") url.searchParams.set("scope", state.scope);
      if (state.mode !== "hybrid") url.searchParams.set("mode", state.mode);
      if (state.topK !== 10) url.searchParams.set("top_k", String(state.topK));
    } else {
      url.searchParams.delete("q");
      url.searchParams.delete("scope");
      url.searchParams.delete("mode");
      url.searchParams.delete("top_k");
    }
    window.history.pushState({ song: docId, q: query || "" }, "", url);
  }

  setViewMode("detail");
  dom.detailCard.innerHTML = "";
  dom.detailCard.appendChild(createDetailSkeleton());

  try {
    const response = await fetch(`/api/song?id=${encodeURIComponent(docId)}`, {
      signal: state.controller.signal,
    });
    const data = await response.json();
    if (!response.ok) {
      dom.detailCard.innerHTML = "";
      dom.detailCard.appendChild(
        createErrorState(
          "Lagu tidak ditemukan.",
          data.error || "Data lagu yang diminta tidak tersedia di katalog."
        )
      );
      return;
    }
    renderSongDetail(data, query);
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (err) {
    if (err.name === "AbortError") return;
    dom.detailCard.innerHTML = "";
    dom.detailCard.appendChild(
      createErrorState(
        "Gagal memuat detail lagu.",
        "Periksa koneksi ke server lokal lalu coba lagi.",
        () => openSongDetail(docId, query, false)
      )
    );
  }
}

function resetToHome(syncHistory = true) {
  state.lastSearch = null;
  state.scope = "all";
  state.mode = "hybrid";
  state.topK = 10;
  dom.input.value = "";
  setSearchValidationError("");
  updateInputAffordances();
  syncFilterTabs();
  syncSearchControls();
  setViewMode("home");
  dom.resultsMeta.textContent = "";
  dom.resultsList.innerHTML = "";
  dom.detailCard.innerHTML = "";

  if (syncHistory) {
    const url = new URL(window.location.href);
    url.search = "";
    window.history.pushState({}, "", url);
  }
  dom.input.focus();
}

/* ==========================================================================
   Event Bindings & Keyboard Shortcuts
   ========================================================================== */

dom.form.addEventListener("submit", (e) => {
  e.preventDefault();
  runSearch(dom.input.value, true);
});

dom.input.addEventListener("input", updateInputAffordances);

dom.clearBtn.addEventListener("click", () => {
  dom.input.value = "";
  setSearchValidationError("");
  updateInputAffordances();
  dom.input.focus();
});

dom.brandLink.addEventListener("click", (e) => {
  e.preventDefault();
  resetToHome(true);
});

dom.randomSongBtn.addEventListener("click", async () => {
  dom.randomSongBtn.disabled = true;
  const labelSpan = dom.randomSongBtn.querySelector("span");
  const prevText = labelSpan ? labelSpan.textContent : "";
  if (labelSpan) labelSpan.textContent = "Memilih...";
  try {
    const resp = await fetch("/api/discover?count=1");
    if (resp.ok) {
      const data = await resp.json();
      const pick = data.random_picks && data.random_picks[0];
      if (pick) {
        await openSongDetail(pick.doc_id, "", true);
      }
    }
  } finally {
    dom.randomSongBtn.disabled = false;
    if (labelSpan) labelSpan.textContent = prevText;
  }
});

for (const chip of document.querySelectorAll(".suggestion-chip")) {
  chip.addEventListener("click", () => {
    const q = chip.dataset.query || "";
    dom.input.value = q;
    state.scope = "all";
    state.mode = "hybrid";
    setSearchValidationError("");
    updateInputAffordances();
    syncSearchControls();
    runSearch(q, true);
  });
}

for (const tab of dom.filterTabs) {
  tab.addEventListener("click", () => {
    const nextScope = tab.dataset.scope || "all";
    if (!VALID_SCOPES.has(nextScope) || nextScope === state.scope) return;
    state.scope = nextScope;
    syncFilterTabs();
    const q = dom.input.value.trim() || (state.lastSearch && state.lastSearch.query) || "";
    if (q) {
      runSearch(q, true);
    }
  });
}

if (dom.modeSelect) {
  dom.modeSelect.addEventListener("change", () => {
    const nextMode = (dom.modeSelect.value || "hybrid").toLowerCase();
    if (!VALID_MODES.has(nextMode) || nextMode === state.mode) return;
    state.mode = nextMode;
    syncSearchControls();
    const q = dom.input.value.trim() || (state.lastSearch && state.lastSearch.query) || "";
    if (q) {
      runSearch(q, true);
    }
  });
}

if (dom.topkSelect) {
  dom.topkSelect.addEventListener("change", () => {
    const parsed = parseInt(dom.topkSelect.value, 10);
    if (Number.isNaN(parsed) || parsed < 1 || parsed > 50 || parsed === state.topK) return;
    state.topK = parsed;
    syncSearchControls();
    const q = dom.input.value.trim() || (state.lastSearch && state.lastSearch.query) || "";
    if (q) {
      runSearch(q, true);
    }
  });
}

dom.backBtn.addEventListener("click", () => {
  const params = new URLSearchParams(window.location.search);
  const q = params.get("q") || dom.input.value.trim();
  if (!q) {
    resetToHome(true);
    return;
  }

  const scope = params.get("scope") || state.scope || "all";
  const mode = params.get("mode") || state.mode || "hybrid";
  const topKParam = parseInt(params.get("top_k") || String(state.topK), 10);

  state.scope = VALID_SCOPES.has(scope) ? scope : "all";
  state.mode = VALID_MODES.has(mode) ? mode : "hybrid";
  state.topK = !Number.isNaN(topKParam) && topKParam >= 1 && topKParam <= 50 ? topKParam : 10;

  const url = new URL(window.location.href);
  url.search = "";
  url.searchParams.set("q", q);
  if (state.scope !== "all") url.searchParams.set("scope", state.scope);
  if (state.mode !== "hybrid") url.searchParams.set("mode", state.mode);
  if (state.topK !== 10) url.searchParams.set("top_k", String(state.topK));
  window.history.pushState(
    { q, scope: state.scope, mode: state.mode, topK: state.topK },
    "",
    url
  );

  if (
    state.lastSearch &&
    state.lastSearch.query === q &&
    (state.lastSearch.scope || "all") === state.scope &&
    (state.lastSearch.mode || "hybrid") === state.mode &&
    (state.lastSearch.top_k || 10) === state.topK
  ) {
    renderResults(state.lastSearch);
  } else {
    runSearch(q, false);
  }
});

/* Global "/" shortcut to focus search, Escape to blur search */
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const activeTag = document.activeElement ? document.activeElement.tagName : "";
    const isEditable =
      activeTag === "INPUT" ||
      activeTag === "TEXTAREA" ||
      activeTag === "SELECT" ||
      (document.activeElement && document.activeElement.isContentEditable);
    if (!isEditable) {
      e.preventDefault();
      dom.input.focus();
      dom.input.select();
    }
  } else if (e.key === "Escape" && document.activeElement === dom.input) {
    dom.input.blur();
  }
});

function syncFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const q = params.get("q") || "";
  const songId = params.get("song");
  const scopeParam = (params.get("scope") || "all").toLowerCase();
  const modeParam = (params.get("mode") || "hybrid").toLowerCase();
  const topKParam = parseInt(params.get("top_k") || "10", 10);

  state.scope = VALID_SCOPES.has(scopeParam) ? scopeParam : "all";
  state.mode = VALID_MODES.has(modeParam) ? modeParam : "hybrid";
  state.topK = !Number.isNaN(topKParam) && topKParam >= 1 && topKParam <= 50 ? topKParam : 10;
  dom.input.value = q;
  updateInputAffordances();
  syncFilterTabs();
  syncSearchControls();

  if (songId !== null && songId !== "") {
    openSongDetail(songId, q, false);
  } else if (q) {
    if (
      state.lastSearch &&
      state.lastSearch.query === q &&
      (state.lastSearch.scope || "all") === state.scope &&
      (state.lastSearch.mode || "hybrid") === state.mode &&
      (state.lastSearch.top_k || 10) === state.topK
    ) {
      renderResults(state.lastSearch);
    } else {
      runSearch(q, false);
    }
  } else {
    resetToHome(false);
  }
}

window.addEventListener("popstate", syncFromUrl);
loadCorpusInfo();
syncFromUrl();
