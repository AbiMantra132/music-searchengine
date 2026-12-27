import json
import math
import os
from collections import defaultdict

from src.config import load_config, resolve_path
from src.doc_stats import build_doc_stats, compute_doc_stats
from src.preprocessing import clean_tokens_raw, preprocess_text
from src.trigram_index import generate_trigrams

_CFG = load_config()
_RET_CFG = _CFG["retrieval"]

DEFAULT_HYBRID_WEIGHTS = dict(_RET_CFG["hybrid_weights"])

# Strict hierarchy: Title (2.5) > Artist (1.2) > Lyrics hybrid (1.0)
FIELD_PRIORITY_WEIGHTS = dict(_RET_CFG["field_priority_weights"])

DEFAULT_BM25_K1 = float(_RET_CFG["bm25"]["k1"])
DEFAULT_BM25_B = float(_RET_CFG["bm25"]["b"])

DEFAULT_FUZZY_CONFIG = dict(_RET_CFG["fuzzy"])

VALID_MODES = ("hybrid", "bm25", "phrase", "proximity", "fuzzy")
VALID_SCOPES = ("all", "lyrics", "title", "artist")


def levenshtein_distance(a, b):
    """Compute Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)

    if len(a) < len(b):
        a, b = b, a

    prev_row = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr_row = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr_row.append(
                min(
                    curr_row[j - 1] + 1,     # insertion
                    prev_row[j] + 1,         # deletion
                    prev_row[j - 1] + cost,  # substitution
                )
            )
        prev_row = curr_row
    return prev_row[-1]


class LyricSearchEngine:
    """Search engine supporting Phrase, BM25, Fuzzy (trigram + edit distance), Proximity, and Hybrid retrieval."""

    def __init__(
        self,
        documents,
        positional_index,
        trigram_index,
        doc_stats=None,
        config=None,
    ):
        self.config = config if config is not None else load_config()
        ret_cfg = self.config.get("retrieval", _RET_CFG)
        self.default_hybrid_weights = dict(ret_cfg.get("hybrid_weights", DEFAULT_HYBRID_WEIGHTS))
        self.field_priority_weights = dict(ret_cfg.get("field_priority_weights", FIELD_PRIORITY_WEIGHTS))
        self.bm25_k1 = float(ret_cfg.get("bm25", {}).get("k1", DEFAULT_BM25_K1))
        self.bm25_b = float(ret_cfg.get("bm25", {}).get("b", DEFAULT_BM25_B))
        self.fuzzy_cfg = dict(ret_cfg.get("fuzzy", DEFAULT_FUZZY_CONFIG))

        self.documents = documents
        self.doc_map = {str(doc["doc_id"]): doc for doc in documents}
        self.positional_index = positional_index
        self.trigram_index = trigram_index
        self.vocab_size = len(positional_index)
        self.trigram_size = len(trigram_index)

        if doc_stats is None:
            doc_stats = compute_doc_stats(positional_index, total_docs=len(documents))

        self.num_docs = doc_stats["num_docs"]
        self.avgdl = doc_stats["avgdl"]
        self.doc_lengths = {str(k): v for k, v in doc_stats["doc_lengths"].items()}
        self._field_cache = {}

    @classmethod
    def from_files(
        cls,
        documents_path=None,
        positional_index_path=None,
        trigram_index_path=None,
        doc_stats_path=None,
        config=None,
    ):
        """Load prebuilt JSON indices from disk, generating doc_stats if missing."""
        cfg = config if config is not None else load_config()
        paths = cfg["paths"]

        documents_path = documents_path or resolve_path(paths["documents"])
        positional_index_path = positional_index_path or resolve_path(paths["positional_index"])
        trigram_index_path = trigram_index_path or resolve_path(paths["trigram_index"])
        if doc_stats_path is None:
            doc_stats_path = resolve_path(paths["doc_stats"])

        with open(documents_path, "r", encoding="utf-8") as f:
            documents = json.load(f)
        with open(positional_index_path, "r", encoding="utf-8") as f:
            positional_index = json.load(f)
        with open(trigram_index_path, "r", encoding="utf-8") as f:
            trigram_index = json.load(f)

        if doc_stats_path and os.path.exists(doc_stats_path):
            with open(doc_stats_path, "r", encoding="utf-8") as f:
                doc_stats = json.load(f)
        elif doc_stats_path:
            doc_stats = build_doc_stats(
                positional_index=positional_index,
                total_docs=len(documents),
                output_path=doc_stats_path,
            )
        else:
            doc_stats = compute_doc_stats(positional_index, total_docs=len(documents))

        return cls(
            documents=documents,
            positional_index=positional_index,
            trigram_index=trigram_index,
            doc_stats=doc_stats,
            config=cfg,
        )

    def normalize_query(self, query):
        """Return ordered preprocessed query terms."""
        return preprocess_text(query or "")

    def fuzzy_expand_term(self, term, max_edit_distance=None, max_candidates=None, trigram_pool=None):
        """Expand a query term using trigram overlap and Levenshtein distance."""
        if term in self.positional_index:
            return [(term, 1.0)]

        if max_candidates is None:
            max_candidates = int(self.fuzzy_cfg.get("max_candidates", 5))
        if trigram_pool is None:
            trigram_pool = int(self.fuzzy_cfg.get("trigram_pool", 50))
        if max_edit_distance is None:
            short_max_len = int(self.fuzzy_cfg.get("short_term_max_len", 4))
            short_dist = int(self.fuzzy_cfg.get("short_term_max_dist", 1))
            long_dist = int(self.fuzzy_cfg.get("long_term_max_dist", 2))
            max_edit_distance = short_dist if len(term) <= short_max_len else long_dist

        query_trigrams = set(generate_trigrams(term))
        if not query_trigrams:
            return []

        overlap_counts = defaultdict(int)
        for tri in query_trigrams:
            for cand in self.trigram_index.get(tri, ()):
                overlap_counts[cand] += 1

        if not overlap_counts:
            return []

        # Score candidate pool by trigram Jaccard similarity before exact edit distance
        ranked_pool = []
        len_q = len(term)
        for cand, shared in overlap_counts.items():
            if abs(len(cand) - len_q) > max_edit_distance:
                continue
            cand_tris_count = max(len(cand), 1)
            union = len(query_trigrams) + cand_tris_count - shared
            jaccard = shared / union if union > 0 else 0.0
            ranked_pool.append((jaccard, shared, cand))

        ranked_pool.sort(reverse=True)

        matches = []
        for _, _, cand in ranked_pool[:trigram_pool]:
            dist = levenshtein_distance(term, cand)
            if dist <= max_edit_distance:
                max_len = max(len_q, len(cand), 1)
                similarity = 1.0 - (dist / max_len)
                df = len(self.positional_index.get(cand, {}))
                matches.append((cand, similarity, dist, df))

        matches.sort(key=lambda item: (item[1], -item[2], item[3]), reverse=True)
        return [(cand, sim) for cand, sim, _, _ in matches[:max_candidates]]

    def _resolve_query_slots(self, query_terms, allow_fuzzy=True):
        """Resolve each query term slot to [(vocab_term, similarity), ...]."""
        slots = []
        for term in query_terms:
            if term in self.positional_index:
                slots.append([(term, 1.0)])
            elif allow_fuzzy:
                slots.append(self.fuzzy_expand_term(term))
            else:
                slots.append([])
        return slots

    def _collect_candidates(self, slots):
        """Gather all doc_ids containing at least one resolved term."""
        candidates = set()
        for slot_terms in slots:
            for cand, _ in slot_terms:
                postings = self.positional_index.get(cand)
                if postings:
                    candidates.update(postings.keys())
        return candidates

    def _get_field_data(self, doc_id):
        """Lazily cache raw and stemmed tokens for song title and artist."""
        cached = self._field_cache.get(doc_id)
        if cached is not None:
            return cached

        doc = self.doc_map.get(doc_id) or {}
        meta = doc.get("metadata") or {}
        title = str(meta.get("song name") or "")
        artist = str(meta.get("artist name") or "")

        title_raw = clean_tokens_raw(title)
        artist_raw = clean_tokens_raw(artist)
        data = {
            "title_raw": title_raw,
            "title_str": " ".join(title_raw),
            "title_stems": set(preprocess_text(title)),
            "artist_raw": artist_raw,
            "artist_str": " ".join(artist_raw),
            "artist_stems": set(preprocess_text(artist)),
        }
        self._field_cache[doc_id] = data
        return data

    def _score_field_match(self, field_raw, field_str, field_stems, raw_query_tokens, raw_query_str, slots):
        """Score how well a query matches a metadata field (title or artist) in [0, 1]."""
        if not field_raw:
            return 0.0

        if raw_query_str:
            if field_str == raw_query_str:
                return 1.0
            if len(raw_query_tokens) >= 2 and f" {raw_query_str} " in f" {field_str} ":
                coverage = len(raw_query_tokens) / max(len(field_raw), 1)
                return max(0.85, min(0.98, 0.85 + 0.13 * coverage))

        if not slots:
            return 0.0

        total_sim = 0.0
        matched_slots = 0
        for slot_terms in slots:
            best_sim = 0.0
            for cand, sim in slot_terms:
                if cand in field_stems and sim > best_sim:
                    best_sim = sim
            if best_sim > 0.0:
                matched_slots += 1
                total_sim += best_sim

        if matched_slots == 0:
            return 0.0

        # Quadratic coverage penalty: prevents a 1-of-N incidental title word
        # from overpowering a multi-word exact lyric phrase match while keeping
        # full/high-coverage title & artist matches strictly dominant.
        coverage = matched_slots / len(slots)
        slot_score = (total_sim / len(slots)) * coverage
        # Scale slightly below exact full-field match so exact titles/artists always win ties
        return 0.85 * slot_score

    def _collect_field_candidates(self, raw_query_tokens, raw_query_str, slots):
        """Find doc_ids matching title or artist (including stopword-only titles)."""
        matched = set()
        slot_cands = {cand for slot in slots for cand, _ in slot}

        for doc_id in self.doc_map:
            fdata = self._get_field_data(doc_id)
            if raw_query_str and (
                fdata["title_str"] == raw_query_str
                or fdata["artist_str"] == raw_query_str
                or (
                    len(raw_query_tokens) >= 2
                    and (
                        f" {raw_query_str} " in f" {fdata['title_str']} "
                        or f" {raw_query_str} " in f" {fdata['artist_str']} "
                    )
                )
            ):
                matched.add(doc_id)
                continue

            if slot_cands and (
                slot_cands & fdata["title_stems"] or slot_cands & fdata["artist_stems"]
            ):
                matched.add(doc_id)

        return matched

    def score_bm25(self, slots, candidates, k1=None, b=None):
        """Compute Okapi BM25 scores over candidate documents."""
        if k1 is None:
            k1 = self.bm25_k1
        if b is None:
            b = self.bm25_b

        scores = {doc_id: 0.0 for doc_id in candidates}
        if not candidates or self.num_docs == 0 or self.avgdl <= 0:
            return scores

        for slot_terms in slots:
            if not slot_terms:
                continue

            # Track best similarity-weighted BM25 contribution per document for this slot
            best_doc_contrib = {}
            for cand, sim in slot_terms:
                postings = self.positional_index.get(cand)
                if not postings:
                    continue
                df = len(postings)
                idf = math.log(((self.num_docs - df + 0.5) / (df + 0.5)) + 1.0)

                for doc_id, positions in postings.items():
                    if doc_id not in scores:
                        continue
                    tf = len(positions)
                    dl = self.doc_lengths.get(doc_id, self.avgdl)
                    denom = tf + k1 * (1.0 - b + b * (dl / self.avgdl))
                    term_score = sim * idf * ((tf * (k1 + 1.0)) / denom)
                    if term_score > best_doc_contrib.get(doc_id, 0.0):
                        best_doc_contrib[doc_id] = term_score

            for doc_id, contrib in best_doc_contrib.items():
                scores[doc_id] += contrib

        return scores

    def _slot_positions_in_doc(self, slots, doc_id):
        """Return per-slot sorted position lists and best similarity in a document."""
        slot_positions = []
        slot_sims = []
        for slot_terms in slots:
            if len(slot_terms) == 1:
                cand, sim = slot_terms[0]
                positions = self.positional_index.get(cand, {}).get(doc_id)
                if positions:
                    slot_positions.append(positions)
                    slot_sims.append(sim)
                else:
                    slot_positions.append([])
                    slot_sims.append(0.0)
                continue

            pos_set = set()
            best_sim = 0.0
            for cand, sim in slot_terms:
                positions = self.positional_index.get(cand, {}).get(doc_id)
                if positions:
                    pos_set.update(positions)
                    if sim > best_sim:
                        best_sim = sim
            slot_positions.append(sorted(pos_set) if pos_set else [])
            slot_sims.append(best_sim)
        return slot_positions, slot_sims

    def score_phrase_doc(self, slot_positions):
        """Score exact and partial contiguous phrase matches in [0, 1]."""
        k = len(slot_positions)
        if k == 0:
            return 0.0
        if k == 1:
            return 1.0 if slot_positions[0] else 0.0

        pos_sets = [set(p) for p in slot_positions]
        longest_run = 0

        for start_idx in range(k):
            if not pos_sets[start_idx]:
                continue
            if k - start_idx <= longest_run:
                break
            for start_pos in pos_sets[start_idx]:
                run = 1
                while (
                    start_idx + run < k
                    and (start_pos + run) in pos_sets[start_idx + run]
                ):
                    run += 1
                if run > longest_run:
                    longest_run = run
                    if longest_run == k:
                        return 1.0

        if longest_run >= 2:
            return 0.5 * (longest_run / k)
        return 0.0

    def score_proximity_doc(self, slot_positions):
        """Score compactness of matched query terms via minimum covering span in [0, 1]."""
        total_slots = len(slot_positions)
        matched_slots = [(idx, positions) for idx, positions in enumerate(slot_positions) if positions]
        m = len(matched_slots)

        if m == 0:
            return 0.0
        if total_slots == 1:
            return 1.0
        if m < 2:
            return 0.0

        events = []
        for idx, positions in matched_slots:
            for pos in positions:
                events.append((pos, idx))
        events.sort(key=lambda x: x[0])

        counts = defaultdict(int)
        covered = 0
        left = 0
        min_span = None

        for right_pos, right_idx in events:
            if counts[right_idx] == 0:
                covered += 1
            counts[right_idx] += 1

            while covered == m:
                left_pos, left_idx = events[left]
                span = right_pos - left_pos + 1
                if min_span is None or span < min_span:
                    min_span = span
                    if min_span == m:
                        return (m / total_slots) * 1.0
                counts[left_idx] -= 1
                if counts[left_idx] == 0:
                    covered -= 1
                left += 1

        if not min_span:
            return 0.0

        coverage = m / total_slots
        compactness = m / min_span
        return coverage * compactness

    def score_fuzzy_doc(self, slot_sims):
        """Average best term similarity across query slots in [0, 1]."""
        if not slot_sims:
            return 0.0
        return sum(slot_sims) / len(slot_sims)

    def _extract_snippet(self, doc, matched_raw_terms, window_chars=160):
        """Extract a readable lyric excerpt centered near the first query match."""
        meta = doc.get("metadata") or {}
        lyrics = str(meta.get("lyrics") or doc.get("text") or "")
        if not lyrics:
            return ""

        lower_lyrics = lyrics.lower()
        best_idx = -1
        for term in matched_raw_terms:
            idx = lower_lyrics.find(term)
            if idx != -1 and (best_idx == -1 or idx < best_idx):
                best_idx = idx

        if best_idx == -1:
            return (lyrics[:window_chars] + "...") if len(lyrics) > window_chars else lyrics

        half = window_chars // 2
        start = max(0, best_idx - half // 2)
        end = min(len(lyrics), start + window_chars)
        if start > 0:
            space = lyrics.find(" ", start)
            if space != -1 and space < best_idx:
                start = space + 1
        snippet = lyrics[start:end].strip()
        if start > 0:
            snippet = "..." + snippet
        if end < len(lyrics):
            snippet = snippet + "..."
        return snippet

    def _matches_lyrics_text(self, doc, raw_query_words, matched_terms):
        """Check whether at least one query word or matched stem occurs in the lyrics text."""
        meta = doc.get("metadata") or {}
        lyrics = str(meta.get("lyrics") or "").lower()
        if not lyrics:
            return False
        for word in raw_query_words:
            if len(word) >= 2 and word in lyrics:
                return True
        for term in matched_terms:
            if len(term) >= 2 and term in lyrics:
                return True
        return False

    def search(
        self,
        query,
        top_k=10,
        mode="hybrid",
        weights=None,
        allow_fuzzy=True,
        deduplicate=True,
        scope="all",
    ):
        """Search songs matching a lyric query using the selected retrieval mode and scope."""
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode '{mode}'. Choose from {VALID_MODES}.")
        if scope not in VALID_SCOPES:
            raise ValueError(f"Unsupported scope '{scope}'. Choose from {VALID_SCOPES}.")

        raw_query_words = clean_tokens_raw(query or "")
        raw_query_str = " ".join(raw_query_words)
        query_terms = self.normalize_query(query or "")
        if not query_terms and not raw_query_words:
            return []

        active_weights = dict(self.default_hybrid_weights)
        if weights:
            active_weights.update(weights)

        use_fuzzy = allow_fuzzy or mode == "fuzzy"
        slots = self._resolve_query_slots(query_terms, allow_fuzzy=use_fuzzy)
        candidates = self._collect_candidates(slots)
        if (mode == "hybrid" or scope in ("title", "artist")) and raw_query_words:
            candidates.update(self._collect_field_candidates(raw_query_words, raw_query_str, slots))

        if not candidates:
            return []

        bm25_scores = self.score_bm25(slots, candidates)
        max_bm25 = max(bm25_scores.values(), default=0.0)

        resolved_vocab_terms = []
        for slot in slots:
            for cand, _ in slot:
                resolved_vocab_terms.append(cand)
        snippet_terms = list(dict.fromkeys(raw_query_words + resolved_vocab_terms))

        fpw = self.field_priority_weights
        field_denom = fpw["title"] + fpw["artist"] + fpw["lyrics"]

        results = []
        for doc_id in candidates:
            slot_positions, slot_sims = self._slot_positions_in_doc(slots, doc_id)

            s_bm25 = bm25_scores.get(doc_id, 0.0)
            s_bm25_norm = (s_bm25 / max_bm25) if max_bm25 > 0 else 0.0
            s_phrase = self.score_phrase_doc(slot_positions)
            s_proximity = self.score_proximity_doc(slot_positions)
            s_fuzzy = self.score_fuzzy_doc(slot_sims)

            s_lyrics_hybrid = (
                active_weights["phrase"] * s_phrase
                + active_weights["bm25"] * s_bm25_norm
                + active_weights["proximity"] * s_proximity
                + active_weights["fuzzy"] * s_fuzzy
            )

            fdata = self._get_field_data(doc_id)
            s_title = self._score_field_match(
                fdata["title_raw"],
                fdata["title_str"],
                fdata["title_stems"],
                raw_query_words,
                raw_query_str,
                slots,
            )
            s_artist = self._score_field_match(
                fdata["artist_raw"],
                fdata["artist_str"],
                fdata["artist_stems"],
                raw_query_words,
                raw_query_str,
                slots,
            )

            s_hybrid = (
                fpw["title"] * s_title
                + fpw["artist"] * s_artist
                + fpw["lyrics"] * s_lyrics_hybrid
            ) / field_denom

            if scope == "title":
                if s_title == 0.0:
                    continue
                primary_score = s_title
            elif scope == "artist":
                if s_artist == 0.0:
                    continue
                primary_score = s_artist
            elif scope == "lyrics":
                if s_lyrics_hybrid == 0.0:
                    continue
                primary_score = s_lyrics_hybrid if mode == "hybrid" else (
                    s_bm25 if mode == "bm25" else (
                        s_phrase if mode == "phrase" else (
                            s_proximity if mode == "proximity" else s_fuzzy
                        )
                    )
                )
            elif mode == "hybrid":
                primary_score = s_hybrid
            elif mode == "bm25":
                primary_score = s_bm25
            elif mode == "phrase":
                primary_score = s_phrase
            elif mode == "proximity":
                primary_score = s_proximity
            else:  # mode == "fuzzy"
                primary_score = s_fuzzy

            if mode == "phrase" and s_phrase == 0.0:
                continue
            if mode == "proximity" and s_proximity == 0.0:
                continue

            doc = self.doc_map.get(doc_id) or {}
            meta = doc.get("metadata") or {}
            song_name = str(meta.get("song name") or "")
            artist_name = str(meta.get("artist name") or "")

            matched_terms = [
                cand
                for slot in slots
                for cand, _ in slot
                if doc_id in self.positional_index.get(cand, {})
            ]

            if scope == "lyrics" and not self._matches_lyrics_text(doc, raw_query_words, matched_terms):
                continue

            results.append({
                "doc_id": doc.get("doc_id", doc_id),
                "song_name": song_name,
                "artist_name": artist_name,
                "score": primary_score,
                "scores": {
                    "hybrid": s_hybrid,
                    "title": s_title,
                    "artist": s_artist,
                    "lyrics_hybrid": s_lyrics_hybrid,
                    "bm25": s_bm25,
                    "bm25_norm": s_bm25_norm,
                    "phrase": s_phrase,
                    "proximity": s_proximity,
                    "fuzzy": s_fuzzy,
                },
                "matched_terms": list(dict.fromkeys(matched_terms)),
                "snippet": self._extract_snippet(doc, snippet_terms),
            })

        # Sort by primary score, then hybrid/BM25 tie-breaker
        results.sort(
            key=lambda r: (r["score"], r["scores"]["hybrid"], r["scores"]["bm25"]),
            reverse=True,
        )

        if not deduplicate:
            return results[:top_k]

        seen_songs = set()
        unique_results = []
        for item in results:
            key = (item["song_name"].strip().lower(), item["artist_name"].strip().lower())
            if key in seen_songs:
                continue
            seen_songs.add(key)
            unique_results.append(item)
            if len(unique_results) >= top_k:
                break
        return unique_results
