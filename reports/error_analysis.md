# Analisis Kesalahan (Error Analysis) & Iterasi Perbaikan — Stanza

Dokumen ini merangkum pola kegagalan retrieval yang ditemukan dari evaluasi 30 query uji terverifikasi (`data/eval/queries_qrels.json`) terhadap korpus 7.802 lagu unik, perbaikan yang diterapkan pada model ranking, serta dampaknya terhadap metrik evaluasi.

---

## 1. Ringkasan Perbandingan Model & Dampak Perbaikan

Seluruh eksperimen dijalankan dengan dataset, `qrels`, dan konfigurasi identik (`config.yaml`, `top_k = 5`, `seed = 42`).

> **Catatan batas atas teoretis `Precision@5`:** Karena 24 dari 30 query uji hanya memiliki 1 lagu relevan target (mencari 1 lagu spesifik dari potongan lirik), batas atas teoretis maksimum untuk `Precision@5` pada query set ini adalah **`0.2667`**. Capaian `Hybrid` pasca-perbaikan (`0.2533`) setara **95,0%** dari batas atas teoretis.

| Model | Precision@5 | Recall@5 | MRR@5 | nDCG@5 | Hit@5 | Latensi Warm (mean) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` *(baseline)* | 0.1467 | 0.5873 | 0.5417 | 0.5427 | 0.6667 | 16.20 ms |
| `phrase` | 0.1933 | 0.6571 | 0.6500 | 0.6517 | 0.6667 | 5.63 ms |
| `proximity` | 0.2067 | 0.7238 | 0.7333 | 0.7307 | 0.7333 | 7.93 ms |
| `fuzzy` | 0.2267 | 0.8405 | 0.8667 | 0.8538 | 0.8667 | 26.95 ms |
| `hybrid_no_fuzzy` | 0.2200 | 0.7738 | 0.7833 | 0.7748 | 0.8000 | 21.84 ms |
| `hybrid` *(sebelum perbaikan)* | 0.2133 | 0.7405 | 0.7250 | 0.7225 | 0.7667 | 34.60 ms |
| **`hybrid` *(sesudah perbaikan)*** | **0.2533** | **0.9405** | **0.9500** | **0.9415** | **0.9667** | **34.87 ms** |

**Dampak perbaikan error analysis pada `Hybrid`:**
- `Recall@5`: `0.7405` → **`0.9405`** (**+0.2000** / +27,0% relatif)
- `MRR@5`: `0.7250` → **`0.9500`** (**+0.2250** / +31,0% relatif)
- `nDCG@5`: `0.7225` → **`0.9415`** (**+0.2190** / +30,3% relatif)
- `Hit@5`: `0.7667` → **`0.9667`** (29 dari 30 query muncul di Top-5; dan **30/30 = 100%** di Top-10)

---

## 2. Kategorisasi Kegagalan, Penyebab, dan Tindakan Perbaikan

### A. Positif Palsu (False Positives) — Dominasi Field Judul & Frekuensi Term BM25

#### Kasus 1: Dominasi Bobot Judul pada Query Lirik Multi-Kata *(Diperbaiki)*
- **Contoh query:**
  - `Q02`: `"the club isnt the best place to find a lover"` (Target: *Ed Sheeran - Shape of You*)
  - `Q03`: `"weight of the world on your shoulders"` (Target: *Jung Kook - Seven*)
  - `Q07`: `"vacuum cleaner cortina coffee"` (Target: *Arctic Monkeys - I Wanna Be Yours*)
  - `Q10`: `"strawberries summer berries wonderful"` (Target: *Harry Styles - Watermelon Sugar*)
- **Hasil sebelum perbaikan (`Hybrid v1`):**
  - `Q02` → Top-1 *Tyler, The Creator - BEST INTEREST* (`0.1645`), Top-2 *Chappell Roan - Pink Pony Club* (`0.1557`); target *Shape of You* tidak masuk Top-5 (`MRR@5 = 0.0`).
  - `Q03` → Top-1 *Mumford & Sons - Broad-Shouldered Beasts* (`0.2138`); target *Seven* tidak masuk Top-5 (`MRR@5 = 0.0`).
  - `Q10` → Top-1 *Summer Cem - Summer Cem* (`0.1861`); target *Watermelon Sugar* tidak masuk Top-5 (`MRR@5 = 0.0`).
- **Penyebab:** Pada `LyricSearchEngine._score_field_match()` versi awal, skor kecocokan parsial judul dihitung linear (`0.85 * matched_slots / len(slots)`), lalu dikalikan bobot prioritas judul `2.5×`. Akibatnya, lagu yang hanya kebetulan memuat **1 dari 4–6 kata query** di judul memperoleh boost judul lebih besar daripada skor lirik sempurna (`phrase=1.0`, `proximity=1.0`) milik lagu target.
- **Perubahan yang diterapkan (`src/retrieval.py`):** Menambahkan penalti cakupan kuadratik (`coverage = matched_slots / len(slots)`, sehingga `slot_score = (total_sim / len(slots)) * coverage`) pada kecocokan parsial field judul/artis. Pencarian judul/artis penuh tetap bernilai `1.0` dan mempertahankan hierarki `Title > Artist > Lyrics`, sementara 1 kata kebetulan di judul tereduksi drastis.
- **Hasil sesudah perbaikan (`Hybrid v2`):** `Q02`, `Q03`, `Q07`, `Q08`, `Q09`, `Q10`, dan `Q11` **seluruhnya langsung naik ke peringkat #1 (`MRR@5 = 1.0000`)**.

#### Kasus 2: Positif Palsu pada Baseline `BM25` karena Term Dominan (Repetisi Lirik)
- **Contoh query:** `Q01`: `"blinded by the lights"` (Target: *The Weeknd - Blinding Lights*, *Hugh Jackman - From Now On*).
- **Hasil `BM25`:** Peringkat #1 adalah *San Holo - Light* (`BM25 = 13.62`) karena kata `"light"` diulang sangat sering dalam lirik pendek, padahal lagu tersebut tidak mengandung frasa `"blinded by the lights"` sama sekali.
- **Tindakan / Solusi di `Hybrid`:** Menggabungkan komponen `phrase` (`0.35`) dan `proximity` (`0.20`) bersama `bm25_norm` (`0.35`) membuat *The Weeknd - Blinding Lights* (`phrase = 1.0`, `proximity = 1.0`) menempati peringkat #1 (`skor = 0.6568`).

---

### B. Hasil Kosong (Zero Results) — Stopwords & Typo di Luar Vocabulary

#### Kasus 3: Query Typo pada Model Tanpa Fuzzy (`BM25`, `Phrase`, `Proximity`, `Hybrid No Fuzzy`)
- **Contoh query:** `Q13` (`"blynded lghts"`), `Q14` (`"sweter weathr californa"`), `Q16` (`"espreso slep swet"`), `Q18` (`"bergma smpai selmanya"`).
- **Hasil baseline `BM25` & `Hybrid No Fuzzy`:** `Recall@5 = 0.0000`, `MRR@5 = 0.0000` (hasil kosong karena token hasil typo tidak ada di `positional_index`).
- **Tindakan / Solusi di `Hybrid`:** Ekspansi `Trigram Index` (Jaccard pool 50 kandidat) + `Levenshtein Distance` (edit distance ≤ 1 untuk kata pendek ≤ 4 huruf, ≤ 2 untuk kata lebih panjang) menaikkan `MRR@5` kategori `typo_fuzzy` dari **`0.0000` menjadi `0.8333`** dan `Recall@10` menjadi **`1.0000`**.

#### Kasus 4: Judul Lagu yang Seluruh Katanya Berupa Stopwords
- **Contoh query:** `Q19` (`"as it was"` — *Harry Styles*) dan `Q20` (`"all of me"` — *John Legend* & *21 Savage*).
- **Hasil `BM25` / `Phrase` / `Proximity` / `Fuzzy`:** Mengembalikan hasil kosong (`0 hasil`) karena seluruh token terhapus saat stopword removal (`preprocess_text("as it was") == []`).
- **Tindakan / Solusi di `Hybrid`:** Pencocokan langsung raw string judul/artis di `_collect_field_candidates()` dan `_score_field_match()` berhasil menemukan *Harry Styles - As It Was* di peringkat #1 dan kedua versi *All of Me* di Top-2 (`Recall@5 = 1.0000`, `MRR@5 = 1.0000`).

---

### C. Relevan Terlalu Rendah (Relevant Ranked Below Top-K) — Batasan Transposisi Trigram

#### Kasus 5: `Q15` (`"beleiver fird tirred"` → Target: *Imagine Dragons - Believer*)
- **Hasil `Hybrid`:** Target *Imagine Dragons - Believer* (`doc_id = 14`) tidak masuk Top-5 (`MRR@5 = 0.0`), baru muncul di rentang Top-10 (`Recall@10 = 1.0`). Top-3 diisi *PARTYNEXTDOOR - BELIEVE IT*, *Imanbek - Belly Dancer*, dan *Belly - Belly, The Weeknd*.
- **Penyebab:**
  1. Transposisi huruf `ie` ↔ `ei` pada `"beleiver"` (stem `"beleiv"`) terhadap `"believ"` memutus 4 dari 6 trigram (`ele, lei, eiv, iv$` vs `eli, lie, iev, ev$`), sehingga hanya berbagi 2 trigram (`$be, bel`) dengan banyak kata awalan `bel-` lain (`bell`, `belly`, `belt`).
  2. Query pendek 3 kata yang seluruhnya typo (`fird`, `tirred`) menurunkan kemiripan agregat sehingga lagu dengan judul mengandung `"believ"`/`"belly"` muncul lebih dulu di Top-5.
- **Rencana mitigasi lanjutan:** Menambah ukuran `trigram_pool` atau menggunakan Damerau-Levenshtein / bigram fallback untuk kasus transposisi huruf bersebelahan.

---

### D. Query Ambigu (Ambiguous Queries)

#### Kasus 6: `Q29` (`"fever dream quiet night"` → Target: *Taylor Swift - Cruel Summer*) & Query 1 Kata (`Q25`–`Q28`)
- **Hasil `Hybrid` pada `Q29`:** Peringkat #1 adalah *Alex Warren - FEVER DREAM* (`0.2297`) karena frasa `"fever dream"` merupakan judul persis lagu tersebut (`s_title` tinggi), sementara target lirik *Taylor Swift - Cruel Summer* berada tepat di **peringkat #2 (`0.1396`, `MRR@5 = 0.50`, `Recall@5 = 1.0`)**.
- **Hasil pada query 1 kata ambigu (`"stay"`, `"perfect"`, `"hello"`, `"memories"`):**
  - Pada baseline `BM25`, lagu dengan lirik repetitif seperti *Nirvana - Smells Like Teen Spirit* mengalahkan *Adele - Hello* untuk query `"hello"` (`MRR@5 = 0.25`).
  - Pada `Hybrid`, prioritas judul tepat menempatkan lagu berjudul persis di posisi teratas (`Recall@5` kategori `ambiguous_hard` naik dari `0.6865` → **`0.9524`**, `MRR@5` naik dari `0.5694` → **`0.9167`**).
- **Mitigasi untuk pengguna di UI:** Tersedia **filter scope (`Semua`, `Lirik`, `Judul`, `Artis`)** sehingga bila pengguna ingin mencari frasa `"fever dream quiet night"` khusus di dalam lirik (mengabaikan judul lagu lain), filter `Lirik` langsung menaikkan *Taylor Swift - Cruel Summer* ke peringkat #1.

---

## 3. Rujukan File Bukti
- Ringkasan metrik JSON: `reports/evaluation_summary.json`
- Skor detail per query (180 baris = 30 query × 6 model): `reports/evaluation_per_query.csv`
- Benchmark performa (latensi, memori, ukuran indeks): `reports/performance_benchmark.json`
- Grafik perbandingan model & kategori: `reports/model_comparison.png`, `reports/category_comparison.png`
