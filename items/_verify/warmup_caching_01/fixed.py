import functools
import hashlib
import random
import time

SEED = 20261102
VOCAB_SIZE = 4000
DOC_COUNT = 1500
DOC_LENGTH = 40
SUFFIXES = ("ingly", "ing", "edly", "ed", "es", "s")


@functools.lru_cache(maxsize=None)
def canonical(token):
    digest = token.lower()
    for suffix in SUFFIXES:
        if digest.endswith(suffix) and len(digest) - len(suffix) >= 3:
            digest = digest[: -len(suffix)]
            break
    for _ in range(128):
        digest = hashlib.sha256(digest.encode("utf-8")).hexdigest()[:16]
    return digest


def count_tokens(docs):
    counts = {}
    for doc in docs:
        for token in doc:
            key = canonical(token)
            counts[key] = counts.get(key, 0) + 1
    return counts


def count_pairs(docs):
    counts = {}
    for doc in docs:
        keys = [canonical(token) for token in doc]
        for left, right in zip(keys, keys[1:]):
            counts[(left, right)] = counts.get((left, right), 0) + 1
    return counts


def build_corpus():
    rng = random.Random(SEED)
    vocab = ["w%04d%s" % (i, rng.choice(SUFFIXES)) for i in range(VOCAB_SIZE)]
    return [[rng.choice(vocab) for _ in range(DOC_LENGTH)] for _ in range(DOC_COUNT)]


def timed(fn, docs):
    start = time.perf_counter()
    result = fn(docs)
    return result, (time.perf_counter() - start) * 1000.0


corpus = build_corpus()
unigrams, unigram_ms = timed(count_tokens, corpus)
canonical.cache_clear()
bigrams, bigram_ms = timed(count_pairs, corpus)
print("unigram_ms=%.1f keys=%d" % (unigram_ms, len(unigrams)))
print("bigram_ms=%.1f keys=%d" % (bigram_ms, len(bigrams)))
print("bigram_speedup=%.2fx" % (unigram_ms / bigram_ms))
