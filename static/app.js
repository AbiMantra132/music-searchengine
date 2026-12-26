const pageEl = document.getElementById("page");
const formEl = document.getElementById("search-form");
const inputEl = document.getElementById("query-input");
const clearBtn = document.getElementById("clear-btn");
const resultsAreaEl = document.getElementById("results-area");
const resultsMetaEl = document.getElementById("results-meta");
const resultsListEl = document.getElementById("results-list");
const detailAreaEl = document.getElementById("detail-area");
const detailCardEl = document.getElementById("detail-card");
const backBtn = document.getElementById("back-btn");
const brandLink = document.getElementById("brand-link");

let activeController = null;
let lastSearchData = null;

function updateClearButton() {
  clearBtn.hidden = inputEl.value.length === 0;
}

function buildHighlightedParagraph(text, query, className) {
  const container = document.createElement("p");
  container.className = className;

  const words = Array.from(
    new Set(
      (query || "")
        .toLowerCase()
        .replace(/[^a-z\s]/g, " ")
        .split(/\s+/)
        .filter((w) => w.length >= 2)
    )
  );

  if (!words.length || !text) {
    container.textContent = text || "";
    return container;
  }

  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`(${escaped.join("|")})`, "gi");
  const parts = text.split(regex);

  for (const part of parts) {
    if (!part) continue;
    if (words.includes(part.toLowerCase())) {
      const mark = document.createElement("mark");
      mark.textContent = part;
      container.appendChild(mark);
    } else {
      container.appendChild(document.createTextNode(part));
    }
  }
  return container;
}

function formatNumber(num) {
  if (num === null || num === undefined) return null;
  return Number(num).toLocaleString("id-ID");
}

function renderResults(data) {
  lastSearchData = data;
  pageEl.classList.add("has-results");
  detailAreaEl.hidden = true;
  resultsAreaEl.hidden = false;
  resultsListEl.innerHTML = "";

  if (!data.results || data.results.length === 0) {
    resultsMetaEl.textContent = `Tidak ditemukan hasil untuk "${data.query}" (${data.elapsed_ms} ms)`;
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Lagu tidak ditemukan. Coba gunakan potongan lirik yang lain.";
    resultsListEl.appendChild(empty);
    return;
  }

  resultsMetaEl.textContent = `Menampilkan ${data.total} hasil (${data.elapsed_ms} ms)`;

  for (const item of data.results) {
    const card = document.createElement("a");
    card.className = "result-card";
    const detailUrl = new URL(window.location.origin + "/");
    detailUrl.searchParams.set("song", item.doc_id);
    if (data.query) {
      detailUrl.searchParams.set("q", data.query);
    }
    card.href = detailUrl.pathname + detailUrl.search;

    card.addEventListener("click", (e) => {
      e.preventDefault();
      openSongDetail(item.doc_id, data.query, true);
    });

    const headerEl = document.createElement("div");
    headerEl.className = "result-header";

    const titleEl = document.createElement("h2");
    titleEl.className = "result-title";
    titleEl.textContent = item.song_name || "Judul tidak diketahui";

    const scoreEl = document.createElement("span");
    scoreEl.className = "result-score";
    scoreEl.textContent = `Skor ${Number(item.score || 0).toFixed(2)}`;

    headerEl.appendChild(titleEl);
    headerEl.appendChild(scoreEl);

    const artistEl = document.createElement("div");
    artistEl.className = "result-artist";
    artistEl.textContent = item.artist_name || "Artis tidak diketahui";

    const snippetEl = buildHighlightedParagraph(item.snippet, data.query, "result-snippet");

    card.appendChild(headerEl);
    card.appendChild(artistEl);
    card.appendChild(snippetEl);
    resultsListEl.appendChild(card);
  }
}

function renderSongDetail(song, query) {
  pageEl.classList.add("has-results");
  resultsAreaEl.hidden = true;
  detailAreaEl.hidden = false;
  detailCardEl.innerHTML = "";

  backBtn.textContent = query ? "← Kembali ke hasil pencarian" : "← Kembali ke beranda";

  const titleEl = document.createElement("h2");
  titleEl.className = "detail-title";
  titleEl.textContent = song.song_name || "Judul tidak diketahui";

  const artistEl = document.createElement("p");
  artistEl.className = "detail-artist";
  artistEl.textContent = song.artist_name || "Artis tidak diketahui";

  detailCardEl.appendChild(titleEl);
  detailCardEl.appendChild(artistEl);

  const info = song.chart_info || {};
  const metaFields = [];
  if (info.peak_position !== null && info.peak_position !== undefined) {
    const peakText = info.peak_note
      ? `#${info.peak_position} ${info.peak_note}`
      : `#${info.peak_position}`;
    metaFields.push(["Posisi Puncak Chart", peakText]);
  }
  if (info.weeks_on_chart !== null && info.weeks_on_chart !== undefined) {
    metaFields.push(["Lama di Chart", `${formatNumber(info.weeks_on_chart)} minggu`]);
  }
  if (info.top_10_weeks !== null && info.top_10_weeks !== undefined) {
    metaFields.push(["Minggu di Top 10", `${formatNumber(info.top_10_weeks)} minggu`]);
  }
  if (info.peak_streams !== null && info.peak_streams !== undefined) {
    metaFields.push(["Peak Streams", formatNumber(info.peak_streams)]);
  }
  if (info.total_streams !== null && info.total_streams !== undefined) {
    metaFields.push(["Total Streams", formatNumber(info.total_streams)]);
  }

  if (metaFields.length > 0) {
    const gridEl = document.createElement("div");
    gridEl.className = "detail-meta-grid";
    for (const [label, value] of metaFields) {
      const box = document.createElement("div");
      box.className = "meta-item";

      const labelEl = document.createElement("div");
      labelEl.className = "meta-label";
      labelEl.textContent = label;

      const valueEl = document.createElement("div");
      valueEl.className = "meta-value";
      valueEl.textContent = value;

      box.appendChild(labelEl);
      box.appendChild(valueEl);
      gridEl.appendChild(box);
    }
    detailCardEl.appendChild(gridEl);
  }

  const lyricsWrap = document.createElement("div");
  lyricsWrap.className = "detail-lyrics-wrap";

  const lyricsHeading = document.createElement("h3");
  lyricsHeading.className = "detail-lyrics-heading";
  lyricsHeading.textContent = "Lirik Lengkap";

  const lyricsEl = buildHighlightedParagraph(
    song.lyrics || "Lirik tidak tersedia.",
    query,
    "detail-lyrics"
  );

  lyricsWrap.appendChild(lyricsHeading);
  lyricsWrap.appendChild(lyricsEl);
  detailCardEl.appendChild(lyricsWrap);
}

function renderError(message, target = "results") {
  pageEl.classList.add("has-results");
  if (target === "detail") {
    resultsAreaEl.hidden = true;
    detailAreaEl.hidden = false;
    detailCardEl.innerHTML = "";
    const errEl = document.createElement("div");
    errEl.className = "error-state";
    errEl.textContent = message;
    detailCardEl.appendChild(errEl);
    return;
  }

  detailAreaEl.hidden = true;
  resultsAreaEl.hidden = false;
  resultsMetaEl.textContent = "";
  resultsListEl.innerHTML = "";
  const errEl = document.createElement("div");
  errEl.className = "error-state";
  errEl.textContent = message;
  resultsListEl.appendChild(errEl);
}

async function openSongDetail(docId, query, syncHistory = true) {
  if (activeController) {
    activeController.abort();
  }
  activeController = new AbortController();

  if (syncHistory) {
    const url = new URL(window.location.href);
    url.searchParams.set("song", docId);
    if (query) {
      url.searchParams.set("q", query);
    }
    window.history.pushState({ song: docId, q: query || "" }, "", url);
  }

  pageEl.classList.add("has-results");
  resultsAreaEl.hidden = true;
  detailAreaEl.hidden = false;
  detailCardEl.innerHTML = "<p class='results-meta'>Memuat detail lagu...</p>";

  try {
    const response = await fetch(`/api/song?id=${encodeURIComponent(docId)}`, {
      signal: activeController.signal,
    });
    const data = await response.json();
    if (!response.ok) {
      renderError(data.error || "Detail lagu tidak ditemukan.", "detail");
      return;
    }
    renderSongDetail(data, query);
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (err) {
    if (err.name === "AbortError") return;
    renderError("Gagal memuat detail lagu. Pastikan app.py sedang berjalan.", "detail");
  }
}

async function runSearch(query, syncHistory = true) {
  const trimmed = query.trim();
  if (!trimmed) {
    resetToInitial(syncHistory);
    return;
  }

  if (activeController) {
    activeController.abort();
  }
  activeController = new AbortController();

  if (syncHistory) {
    const url = new URL(window.location.href);
    url.search = "";
    url.searchParams.set("q", trimmed);
    window.history.pushState({ q: trimmed }, "", url);
  }

  pageEl.classList.add("has-results");
  detailAreaEl.hidden = true;
  resultsAreaEl.hidden = false;
  resultsMetaEl.textContent = "Mencari...";

  try {
    const endpoint = `/api/search?q=${encodeURIComponent(trimmed)}&mode=hybrid&top_k=10`;
    const response = await fetch(endpoint, { signal: activeController.signal });
    const data = await response.json();
    if (!response.ok) {
      renderError(data.error || "Terjadi kesalahan saat mencari.");
      return;
    }
    renderResults(data);
  } catch (err) {
    if (err.name === "AbortError") return;
    renderError("Gagal terhubung ke server Python. Pastikan app.py sedang berjalan.");
  }
}

function resetToInitial(syncHistory = true) {
  lastSearchData = null;
  inputEl.value = "";
  updateClearButton();
  pageEl.classList.remove("has-results");
  resultsAreaEl.hidden = true;
  detailAreaEl.hidden = true;
  resultsMetaEl.textContent = "";
  resultsListEl.innerHTML = "";
  detailCardEl.innerHTML = "";
  if (syncHistory) {
    const url = new URL(window.location.href);
    url.search = "";
    window.history.pushState({}, "", url);
  }
  inputEl.focus();
}

formEl.addEventListener("submit", (e) => {
  e.preventDefault();
  runSearch(inputEl.value);
});

inputEl.addEventListener("input", updateClearButton);

clearBtn.addEventListener("click", () => {
  inputEl.value = "";
  updateClearButton();
  inputEl.focus();
});

brandLink.addEventListener("click", (e) => {
  e.preventDefault();
  resetToInitial(true);
});

backBtn.addEventListener("click", () => {
  const params = new URLSearchParams(window.location.search);
  const q = params.get("q") || inputEl.value.trim();
  if (!q) {
    resetToInitial(true);
    return;
  }

  const url = new URL(window.location.href);
  url.search = "";
  url.searchParams.set("q", q);
  window.history.pushState({ q }, "", url);

  if (lastSearchData && lastSearchData.query === q) {
    renderResults(lastSearchData);
  } else {
    runSearch(q, false);
  }
});

function syncFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const q = params.get("q") || "";
  const songId = params.get("song");
  inputEl.value = q;
  updateClearButton();

  if (songId !== null && songId !== "") {
    openSongDetail(songId, q, false);
  } else if (q) {
    if (lastSearchData && lastSearchData.query === q) {
      renderResults(lastSearchData);
    } else {
      runSearch(q, false);
    }
  } else {
    resetToInitial(false);
  }
}

window.addEventListener("popstate", syncFromUrl);
syncFromUrl();
