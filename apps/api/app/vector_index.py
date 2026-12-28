"""Local lexical retrieval over the approved passages in one source.

Both backends use the same unit-normalized counts of hashed words and adjacent
word pairs. These are lexical features, not neural embeddings. With hundreds of
passages per scope an exact cosine scan avoids approximate-index filtering loss.
"""

import hashlib
from threading import Lock

import numpy as np
import sqlalchemy as sa
from sklearn.feature_extraction.text import HashingVectorizer

_SCOPES = ("local", "sandbox", "example")
# Bump this tag whenever the representation changes to invalidate persisted rows.
_RECIPE = b"word-unigrams-bigrams-v1\0"
_FEATURES = HashingVectorizer(
    n_features=1024,
    ngram_range=(1, 2),
    alternate_sign=False,
    dtype=np.float32,
    token_pattern=r"(?u)\b\w\w+(?:-\w+)*\b",
    stop_words="an and are did do for from how in is of on or the to was were what why".split(),
)
_analyze = _FEATURES.build_analyzer()


def _embed(texts: list[str]) -> np.ndarray:
    return _FEATURES.transform(texts).toarray()


class VectorIndex:
    """The caller supplies a complete, sanitized snapshot, never model-generated SQL."""

    def __init__(self, engine: sa.Engine):
        self.engine = engine
        self.backend = "pgvector" if engine.dialect.name == "postgresql" else "memory"
        self._lock = Lock()
        self._cache: dict[str, tuple[dict[str, str], np.ndarray]] = {}

    def search(
        self,
        scope: str,
        passages: dict[str, str],
        query: str,
        limit: int = 8,
        *,
        keys: list[str] | None = None,
    ) -> list[str]:
        """Refresh the whole scope, then rank only allowed keys with shared terms."""
        if scope not in _SCOPES or limit < 1:
            raise ValueError("Invalid assistant scope or result limit.")
        fingerprints = {
            key: hashlib.sha256(_RECIPE + passages[key].encode()).hexdigest()
            for key in sorted(passages)
        }
        # Hash collisions alone must never make an unrelated passage eligible.
        terms = set(_analyze(query))
        candidates = passages.keys() if keys is None else passages.keys() & set(keys)
        eligible = {k for k in candidates if not terms.isdisjoint(_analyze(passages[k]))}
        target = _embed([query])[0]
        if self.backend == "pgvector":
            return self._postgres(scope, passages, fingerprints, eligible, target, limit)

        with self._lock:
            if not passages:
                self._cache.pop(scope, None)
                return []
            cached = self._cache.get(scope)
            if cached is None or cached[0] != fingerprints:
                matrix = _embed([passages[k] for k in fingerprints])
                self._cache[scope] = (fingerprints, matrix)
            else:
                matrix = cached[1]
        # Both operands have unit length, so their dot product is cosine similarity.
        scores = dict(zip(fingerprints, matrix @ target, strict=True))
        return sorted(eligible, key=lambda k: (-scores[k], k))[:limit]

    def _postgres(
        self,
        scope: str,
        passages: dict[str, str],
        fingerprints: dict[str, str],
        eligible: set[str],
        target: np.ndarray,
        limit: int,
    ) -> list[str]:
        with self.engine.begin() as conn:
            # Serialize refresh and query for this scope, including an empty first run.
            conn.execute(
                sa.text("SELECT pg_advisory_xact_lock(hashtext('cloudpulse'), hashtext(:scope))"),
                {"scope": scope},
            )
            existing = dict(
                conn.execute(
                    sa.text(
                        "SELECT passage_id, fingerprint FROM assistant_vectors WHERE scope = :scope"
                    ),
                    {"scope": scope},
                ).all()
            )
            removed = existing.keys() - fingerprints.keys()
            if removed:
                conn.execute(
                    sa.text(
                        "DELETE FROM assistant_vectors WHERE scope = :scope "
                        "AND passage_id = ANY(:removed)"
                    ),
                    {"scope": scope, "removed": list(removed)},
                )
            changed = [k for k, value in fingerprints.items() if existing.get(k) != value]
            if changed:
                vectors = _embed([passages[k] for k in changed])
                conn.execute(
                    sa.text("""
                        INSERT INTO assistant_vectors (scope, passage_id, fingerprint, embedding)
                        VALUES (:scope, :key, :fingerprint, CAST(:vector AS public.vector))
                        ON CONFLICT (scope, passage_id) DO UPDATE SET
                            fingerprint = EXCLUDED.fingerprint, embedding = EXCLUDED.embedding
                    """),
                    [
                        {
                            "scope": scope,
                            "key": k,
                            "fingerprint": fingerprints[k],
                            "vector": str(row.tolist()),
                        }
                        for k, row in zip(changed, vectors, strict=True)
                    ],
                )
            if not eligible:
                return []
            return list(
                conn.scalars(
                    sa.text("""
                        SELECT passage_id FROM assistant_vectors
                        WHERE scope = :scope AND passage_id = ANY(:eligible)
                        ORDER BY embedding OPERATOR(public.<=>) CAST(:target AS public.vector),
                                 passage_id COLLATE "C"
                        LIMIT :limit
                    """),
                    {
                        "scope": scope,
                        "eligible": list(eligible),
                        "target": str(target.tolist()),
                        "limit": limit,
                    },
                )
            )
