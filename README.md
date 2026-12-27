# Stanza — Mini Search Engine Lirik Lagu (UAS Information Retrieval)

**Stanza** adalah mesin pencari lirik lagu end-to-end berbasis **Hybrid Information Retrieval** yang menggabungkan **Okapi BM25**, **Positional Phrase Matching**, **Term Proximity**, dan **Trigram + Levenshtein Fuzzy Matching** dengan prioritas bidang (*Title > Artist > Lyrics*). Sistem dilengkapi antarmuka Web (HTML/CSS/JS tanpa framework eksternal) dan CLI, evaluasi metrik retrieval otomatis, serta benchmark performa.

---

## 1. Lingkungan & Cara Instalasi

- **Bahasa:** Python 3.12 (teruji pada Python `3.12.10`, Windows 11)
- **Dependensi utama (`requirements.txt`):**
  - `pandas` — pemuatan dan validasi dataset CSV
  - `nltk` — korpus `stopwords` bahasa Inggris dan `PorterStemmer`
  - `tqdm` — progress bar pembangunan indeks
  - `PyYAML` — pembacaan konfigurasi terpusat `config.yaml`
  - `matplotlib` — pembuatan grafik perbandingan evaluasi di `reports/`

### Instalasi dari Lingkungan Bersih

```powershell
# 1. Buat dan aktifkan virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instal seluruh pustaka
pip install -r requirements.txt

# 3. Unduh korpus stopwords NLTK (otomatis juga dicek saat runtime)
python -c "import nltk; nltk.download('stopwords')"
```

---

## 2. Dataset

- **Sumber:** Kaggle — *Spotify Top Songs & Lyrics* (`data/raw/data.csv`, ~16,52 MB, encoding `UTF-8`)
- **Izin penggunaan:** Digunakan untuk keperluan akademik dan eksperimen mata kuliah *Information Retrieval*.
- **Kolom dataset (10 kolom):** `artist and title`, `wks`, `t10`, `pk`, `x?`, `PkStreams`, `total`, `artist name`, `song name`, `lyrics`.
- **Kolom teks yang diindeks:** `artist name`, `song name`, `lyrics` (digabung dengan tetap menyimpan metadata terpisah & metadata chart persisten `chart_info`).
- **Ringkasan validasi & deduplikasi (`src/dataset_loader.py`):**
  - Baris mentah CSV: **8.058 baris**
  - Baris dengan kolom wajib kosong/whitespace dibuang: **16 baris**
  - Duplikat pasangan `(artist name, song name)` case-insensitive dibuang (mempertahankan entri dengan `total` streams tertinggi): **240 baris**
  - **Total dokumen final terindeks: 7.802 lagu unik** (melampaui syarat minimum 500 dokumen)
  - Jumlah kata unik (vocabulary): **52.029 term**
  - Jumlah trigram unik: **8.905 trigram**
  - Rata-rata panjang dokumen (`avgdl`): **240,94 token**

---

## 3. Perintah Menjalankan Sistem

Pastikan virtual environment aktif (atau panggil `.\.venv\Scripts\python.exe`).

```powershell
# 1. Membangun ulang seluruh indeks dari data mentah + menyimpan log performa
python main.py

# 2. Menjalankan aplikasi Web UI (default: http://127.0.0.1:8000)
python app.py
# Opsi host/port kustom:
python app.py --host 127.0.0.1 --port 8080

# 3. Menjalankan pencarian via CLI (sekali jalan atau mode interaktif)
python search.py "blinded by the lights" --mode hybrid --top-k 5
python search.py "blynded lghts" --mode hybrid --top-k 5
python search.py "coldplay" --scope artist --top-k 5
python search.py  # mode interaktif

# 4. Menjalankan evaluasi kualitas retrieval (30 query uji + 3 OOV) & benchmark performa
python -m src.evaluate

# 5. Menjalankan seluruh pengujian unit & API (28 test)
python -m unittest discover -s tests -v
```

---

## 4. Konfigurasi & Metode Retrieval

Seluruh parameter eksperimen disimpan terpusat di [`config.yaml`](config.yaml) dan dimuat melalui `src/config.py`:

- **Preprocessing konsisten (`src/preprocessing.py`):** Case folding → pembersihan karakter non-alfabet → stopword removal (NLTK English stopwords) → stemming (`PorterStemmer`). Proses identik diterapkan pada dokumen saat indexing dan query saat pencarian.
- **Model Ranking yang tersedia (`VALID_MODES`):**
  - `bm25` *(baseline)*: Okapi BM25 (`k1 = 1.5`, `b = 0.75`) menggunakan `doc_stats.json`.
  - `phrase`: Kecocokan frasa berurutan penuh (`1.0`) dan parsial (`0.5 * longest_run / k`) berbasis `positional_index.json`.
  - `proximity`: Kekompakan jarak antar-term query menggunakan *minimum covering span* (`coverage * m / min_span`).
  - `fuzzy`: Ekspansi kata typo menggunakan `trigram_index.json` (Jaccard top-50 pool) + `Levenshtein Distance` (jarak ≤ 1 untuk kata ≤ 4 huruf, jarak ≤ 2 untuk kata > 4 huruf).
  - `hybrid` *(model utama / default)*:
    - Skor lirik gabungan: `0.35 * phrase + 0.35 * bm25_norm + 0.20 * proximity + 0.10 * fuzzy`
    - Prioritas bidang dengan penalti cakupan kuadratik untuk kecocokan parsial: `title = 2.5`, `artist = 1.2`, `lyrics = 1.0` (mendukung judul berbasis stopwords seperti `"as it was"` dan `"all of me"`).
- **Filter bidang (`VALID_SCOPES`):** `all`, `lyrics`, `title`, `artist`.
- **Konfigurasi evaluasi:** `seed = 42`, `k_values = [1, 3, 5, 10]`, `primary_k = 5`, `benchmark_warm_runs = 3`.

---

## 5. Keluaran, Evaluasi, & Struktur Proyek

### Ringkasan Hasil Evaluasi (30 Query Uji, Top-5)

| Model | Precision@5 | Recall@5 | MRR@5 | nDCG@5 | Hit@5 | Latensi Warm (mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` *(baseline)* | 0.1467 | 0.5873 | 0.5417 | 0.5427 | 0.6667 | 16.20 ms |
| `phrase` | 0.1933 | 0.6571 | 0.6500 | 0.6517 | 0.6667 | 5.63 ms |
| `proximity` | 0.2067 | 0.7238 | 0.7333 | 0.7307 | 0.7333 | 7.93 ms |
| `fuzzy` | 0.2267 | 0.8405 | 0.8667 | 0.8538 | 0.8667 | 26.95 ms |
| `hybrid_no_fuzzy` | 0.2200 | 0.7738 | 0.7833 | 0.7748 | 0.8000 | 21.84 ms |
| **`hybrid` *(utama)*** | **0.2533** | **0.9405** | **0.9500** | **0.9415** | **0.9667** | **34.87 ms** |

- **Negative / OOV query check:** `3/3` lulus (mengembalikan 0 hasil tanpa error).
- **Performa sistem:**
  - Total ukuran indeks di disk (`data/processed/`): **77,48 MB** (`documents.json` 33,87 MB, `positional_index.json` 38,37 MB, `trigram_index.json` 5,15 MB, `doc_stats.json` 0,10 MB)
  - Waktu muat indeks dari disk: **~0,90 detik** (`903 ms`)
  - Durasi pembangunan indeks penuh (7.802 lagu, termasuk profiling memori): **192,71 detik** (peak memory Python `189,40 MB`)
  - Latensi query `hybrid` warm: **34,87 ms** rata-rata (median `23 ms`, cold query pertama `~595 ms`)

### Struktur Direktori & Lokasi Keluaran

```text
UAS IR/
├── config.yaml                          # Konfigurasi terpusat eksperimen & aplikasi
├── README.md                            # Dokumentasi instalasi, data, perintah, & hasil
├── DESIGN.md                            # Panduan sistem desain antarmuka Stanza
├── requirements.txt                     # Daftar dependensi Python
├── main.py                              # Pipeline ingestion & pembangunan indeks persisten
├── app.py                               # Server HTTP + REST API (/api/search, /api/song, /api/discover, /api/health)
├── search.py                            # Antarmuka pencarian CLI
├── data/
│   ├── raw/data.csv                     # Dataset mentah Spotify Top Songs & Lyrics
│   ├── processed/                       # Indeks persisten (documents, positional_index, trigram_index, doc_stats)
│   └── eval/queries_qrels.json          # 30 query uji terverifikasi + 3 negative query + ground truth doc_id
├── src/
│   ├── config.py                        # Loader config.yaml
│   ├── dataset_loader.py                # Validasi, deduplikasi konsisten, & ekstraksi metadata chart
│   ├── preprocessing.py                 # Case folding, cleaning, stopwords, Porter stemming
│   ├── positional_index.py              # Pembangunan positional inverted index
│   ├── trigram_index.py                 # Pembangunan trigram index untuk fuzzy search
│   ├── doc_stats.py                     # Statistik panjang dokumen & avgdl untuk BM25
│   ├── retrieval.py                     # Mesin pencari Hybrid / BM25 / Phrase / Proximity / Fuzzy
│   └── evaluate.py                      # Evaluasi metrik, benchmark performa, & pembuat grafik
├── static/
│   ├── index.html                       # Antarmuka web Stanza (filter scope, pilih model, pilih top-k, validasi)
│   ├── app.js                           # Logika frontend & sinkronisasi URL
│   └── style.css                        # Styling minimalis aksesibel (WCAG AA)
├── tests/
│   ├── test_retrieval.py                # 17 unit test (retrieval, deduplikasi, fallback, config, metrik)
│   └── test_web_app.py                  # 11 integration test HTTP API & keamanan static path
└── reports/
    ├── indexing_report.json             # Log terstruktur pembangunan indeks & pelacakan doc_id 0
    ├── indexing_log.txt                 # Ringkasan teks pembangunan indeks
    ├── evaluation_summary.json          # Metrik evaluasi agregat & per kategori (JSON)
    ├── evaluation_per_query.csv         # Skor metrik detail setiap query untuk seluruh model
    ├── performance_benchmark.json       # Latensi query, waktu load/indexing, ukuran indeks, & memori
    ├── model_comparison.png             # Grafik perbandingan kualitas antar model (Top-5)
    ├── category_comparison.png          # Grafik perbandingan BM25 vs Hybrid per kategori query
    ├── error_analysis.md                # Analisis kesalahan (4 kategori) & dampak perbaikan metrik
    └── functional_test_matrix.md        # Matriks pengujian fungsional (13 kasus uji, 100% lulus)
```
