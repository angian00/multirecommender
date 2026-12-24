"""Modello dei gusti: prevede il voto che darei a un titolo a partire da quelli già dati.

Il voto previsto è una media di partenza, più quanto conta per me il voto del
pubblico, più l'effetto di ogni caratteristica (regista, cast, generi, parole
chiave...). Ogni effetto è frenato verso zero quando si basa su pochi voti.
"""

import math
from collections import defaultdict

# Più alto è il valore, più voti servono perché una caratteristica pesi (regressione ridge).
# Valori scelti con una validazione incrociata sui miei voti: vedi docs/recommendation-criteria.md.
SHRINKAGE = {"maker": 18, "cast": 36, "genre": 36, "keyword": 75, "language": 36, "country": 36, "decade": 36, "type": 36}
PUBLIC_SHRINKAGE = 5
PASSES = 25
NEUTRAL_PUBLIC = 6.5
PUBLIC_PRIOR_VOTES = 100


def public_score(details: dict) -> float:
    """Voto medio TMDB, avvicinato alla media quando i votanti sono pochi."""
    votes = details["vote_count"]
    return (details["vote_average"] * votes + NEUTRAL_PUBLIC * PUBLIC_PRIOR_VOTES) / (votes + PUBLIC_PRIOR_VOTES)


def features(key: str, details: dict) -> list[tuple[str, str]]:
    found = [("maker", name) for name in details["makers"]]
    found += [("cast", name) for name in details["cast"]]
    found += [("genre", name) for name in details["genres"]]
    found += [("keyword", name) for name in details["keywords"]]
    found += [("country", code) for code in details["countries"]]
    found += [("language", details["language"]), ("type", key.split(":")[0])]
    if details["year"]:
        found.append(("decade", str(details["year"] // 10 * 10)))
    return list(dict.fromkeys(found))


class TasteModel:
    def __init__(self, shrinkage: dict[str, float] = SHRINKAGE):
        self._shrinkage = shrinkage
        self.mean = 0.0
        self.effects: dict[tuple[str, str], float] = {}
        self._public_weight = self._fame_weight = 0.0

    @staticmethod
    def _numeric(details: dict) -> tuple[float, float]:
        return public_score(details) - NEUTRAL_PUBLIC, math.log10(details["vote_count"] + 1) - 3

    def fit(self, samples: list[tuple[str, dict, float]]) -> "TasteModel":
        """Stima gli effetti uno alla volta, ripetendo finché si stabilizzano."""
        self.mean = sum(rating for _, _, rating in samples) / len(samples)
        rows = defaultdict(list)
        for index, (key, details, _) in enumerate(samples):
            for feature in features(key, details):
                rows[feature].append(index)
        rows = {feature: indexes for feature, indexes in rows.items() if len(indexes) > 1}
        numeric = [self._numeric(details) for _, details, _ in samples]
        residual = [rating - self.mean for _, _, rating in samples]
        effects = dict.fromkeys(rows, 0.0)
        weights = [0.0, 0.0]
        for _ in range(PASSES):
            shift = sum(residual) / len(residual)
            self.mean += shift
            residual = [value - shift for value in residual]
            for column in (0, 1):
                values = [pair[column] for pair in numeric]
                total = sum(v * (r + weights[column] * v) for v, r in zip(values, residual))
                updated = total / (sum(v * v for v in values) + PUBLIC_SHRINKAGE)
                residual = [r - (updated - weights[column]) * v for v, r in zip(values, residual)]
                weights[column] = updated
            for feature, indexes in rows.items():
                old = effects[feature]
                total = sum(residual[i] for i in indexes) + old * len(indexes)
                updated = total / (len(indexes) + self._shrinkage[feature[0]])
                for i in indexes:
                    residual[i] -= updated - old
                effects[feature] = updated
        self.effects = effects
        self._public_weight, self._fame_weight = weights
        return self

    def predict(self, key: str, details: dict) -> float:
        public, fame = self._numeric(details)
        effects = sum(self.effects.get(feature, 0.0) for feature in features(key, details))
        return self.mean + self._public_weight * public + self._fame_weight * fame + effects

    def affinity(self, key: str, details: dict) -> float:
        """Solo l'effetto delle caratteristiche, senza notorietà, voto del pubblico e decennio."""
        return sum(self.effects.get(f, 0.0) for f in features(key, details) if f[0] != "decade")
