from cgi import test
import re
import nltk
from nltk.corpus import stopwords
from nltk.stem import PorterStemmer

nltk.download("stopwords", quiet=True)

STOP_WORDS = set(stopwords.words("english"))
STEMMER = PorterStemmer()

def preprocess_text(text):
  # case folding
  text = text.lower()

  # cleaning
  text = re.sub(r"[^a-z\s]", " ", text)

  # tokenization
  tokens = text.split()

  # stopword removal and stemming
  clean_tokens = []
  for word in tokens:
      if word not in STOP_WORDS:
          stemmed_word = STEMMER.stem(word)
          clean_tokens.append(stemmed_word)

  return clean_tokens