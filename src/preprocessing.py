import re

_DEFAULT_ENGLISH_STOPWORDS = {
    "i", "me", "my", "myself", "we", "our", "ours", "ourselves", "you", "you're",
    "you've", "you'll", "you'd", "your", "yours", "yourself", "yourselves", "he",
    "him", "his", "himself", "she", "she's", "her", "hers", "herself", "it", "it's",
    "its", "itself", "they", "them", "their", "theirs", "themselves", "what", "which",
    "who", "whom", "this", "that", "that'll", "these", "those", "am", "is", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "having", "do",
    "does", "did", "doing", "a", "an", "the", "and", "but", "if", "or", "because",
    "as", "until", "while", "of", "at", "by", "for", "with", "about", "against",
    "between", "into", "through", "during", "before", "after", "above", "below",
    "to", "from", "up", "down", "in", "out", "on", "off", "over", "under", "again",
    "further", "then", "once", "here", "there", "when", "where", "why", "how",
    "all", "any", "both", "each", "few", "more", "most", "other", "some", "such",
    "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very", "s",
    "t", "can", "will", "just", "don", "don't", "should", "should've", "now", "d",
    "ll", "m", "o", "re", "ve", "y", "ain", "aren", "aren't", "couldn", "couldn't",
    "didn", "didn't", "doesn", "doesn't", "hadn", "hadn't", "hasn", "hasn't",
    "haven", "haven't", "isn", "isn't", "ma", "mightn", "mightn't", "mustn",
    "mustn't", "needn", "needn't", "shan", "shan't", "shouldn", "shouldn't", "wasn",
    "wasn't", "weren", "weren't", "won", "won't", "wouldn", "wouldn't",
}

try:
    import nltk
    from nltk.corpus import stopwords as _nltk_stopwords
    from nltk.stem import PorterStemmer as _NltkPorterStemmer

    try:
        nltk.data.find("corpora/stopwords")
        STOP_WORDS = set(_nltk_stopwords.words("english"))
    except LookupError:
        try:
            if nltk.download("stopwords", quiet=True, raise_on_error=True):
                STOP_WORDS = set(_nltk_stopwords.words("english"))
            else:
                STOP_WORDS = _DEFAULT_ENGLISH_STOPWORDS
        except Exception:
            STOP_WORDS = _DEFAULT_ENGLISH_STOPWORDS

    _STEMMER = _NltkPorterStemmer()

    def _stem_word(word):
        return _STEMMER.stem(word)

except Exception:
    # Fallback when nltk is unavailable
    STOP_WORDS = _DEFAULT_ENGLISH_STOPWORDS

    class _FallbackPorterStemmer:
        """Compact standard Porter stemmer for offline environments without nltk."""

        def _cons(self, word, i):
            if i < 0:
                i += len(word)
            ch = word[i]
            if ch in "aeiou":
                return False
            if ch == "y":
                return True if i == 0 else not self._cons(word, i - 1)
            return True

        def _m(self, word):
            n = 0
            i = 0
            length = len(word)
            while i < length and self._cons(word, i):
                i += 1
            while i < length:
                while i < length and not self._cons(word, i):
                    i += 1
                if i >= length:
                    break
                while i < length and self._cons(word, i):
                    i += 1
                n += 1
            return n

        def _vowel_in_stem(self, word):
            return any(not self._cons(word, i) for i in range(len(word)))

        def _doublec(self, word):
            return len(word) >= 2 and word[-1] == word[-2] and self._cons(word, len(word) - 1)

        def _cvc(self, word):
            return (
                len(word) >= 3
                and self._cons(word, -1)
                and not self._cons(word, -2)
                and self._cons(word, -3)
                and word[-1] not in "wxy"
            )

        def _step1ab(self, w):
            if w.endswith("sses"):
                w = w[:-2]
            elif w.endswith("ies"):
                w = w[:-2]
            elif not w.endswith("ss") and w.endswith("s"):
                w = w[:-1]

            if w.endswith("eed"):
                stem = w[:-3]
                if self._m(stem) > 0:
                    w = w[:-1]
            elif (w.endswith("ed") and self._vowel_in_stem(w[:-2])) or (
                w.endswith("ing") and self._vowel_in_stem(w[:-3])
            ):
                w = w[:-2] if w.endswith("ed") else w[:-3]
                if w.endswith(("at", "bl", "iz")):
                    w += "e"
                elif self._doublec(w) and w[-1] not in "lsz":
                    w = w[:-1]
                elif self._m(w) == 1 and self._cvc(w):
                    w += "e"
            return w

        def _step1c(self, w):
            if w.endswith("y") and len(w) > 2:
                stem = w[:-1]
                if len(stem) > 1 and self._cons(stem, len(stem) - 1):
                    w = stem + "i"
            return w

        def _replace_suffix(self, w, rules, min_m):
            for suffix, repl in rules:
                if w.endswith(suffix):
                    stem = w[: -len(suffix)]
                    if self._m(stem) > min_m:
                        return stem + repl
                    return w
            return w

        def stem(self, word):
            if len(word) <= 2:
                return word
            w = self._step1ab(word)
            w = self._step1c(w)
            w = self._replace_suffix(
                w,
                [
                    ("ational", "ate"), ("tional", "tion"), ("enci", "ence"),
                    ("anci", "ance"), ("izer", "ize"), ("abli", "able"),
                    ("alli", "al"), ("entli", "ent"), ("eli", "e"),
                    ("ousli", "ous"), ("ization", "ize"), ("ation", "ate"),
                    ("ator", "ate"), ("alism", "al"), ("iveness", "ive"),
                    ("fulness", "ful"), ("ousness", "ous"), ("aliti", "al"),
                    ("iviti", "ive"), ("biliti", "ble"),
                ],
                0,
            )
            w = self._replace_suffix(
                w,
                [
                    ("icate", "ic"), ("ative", ""), ("alize", "al"),
                    ("iciti", "ic"), ("ical", "ic"), ("ful", ""), ("ness", ""),
                ],
                0,
            )
            for suffix in (
                "al", "ance", "ence", "er", "ic", "able", "ible", "ant",
                "ement", "ment", "ent", "ou", "ism", "ate", "iti", "ous",
                "ive", "ize",
            ):
                if w.endswith(suffix):
                    stem = w[: -len(suffix)]
                    if self._m(stem) > 1:
                        w = stem
                    break
            else:
                if w.endswith("ion"):
                    stem = w[:-3]
                    if self._m(stem) > 1 and stem.endswith(("s", "t")):
                        w = stem

            if w.endswith("e"):
                stem = w[:-1]
                m = self._m(stem)
                if m > 1 or (m == 1 and not self._cvc(stem)):
                    w = stem
            if w.endswith("ll") and self._m(w[:-1]) > 1:
                w = w[:-1]
            return w

    _FALLBACK_STEMMER = _FallbackPorterStemmer()

    def _stem_word(word):
        return _FALLBACK_STEMMER.stem(word)


def clean_tokens_raw(text):
    """Lowercase, strip non-alphabetic characters, and split into raw word tokens."""
    text = text.lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    return text.split()


def preprocess_text(text):
    """Normalize text into stemmed non-stopword tokens matching the positional index."""
    tokens = clean_tokens_raw(text)
    clean_tokens = []
    for word in tokens:
        if word not in STOP_WORDS:
            clean_tokens.append(_stem_word(word))
    return clean_tokens
