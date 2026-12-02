from dataclasses import dataclass, field
from typing import Mapping

from ..primitives import Problem, integer, real, text, words


@dataclass(frozen=True)
class Decision:
    hit: object
    eligible: bool
    reason: str
    value: float = 0.0
    details: Mapping = field(default_factory=dict)

    def alternatives(self):
        return self.hit.row['key'], self.reason


def allow(hit, reason, value, **evidence):
    return Decision(hit, True, reason, value, evidence)


def refuse(hit, reason, **evidence):
    return Decision(hit, False, reason, 0.0, evidence)


@dataclass(frozen=True)
class FlyerRequest:
    max_gust_kmh: float
    max_cross_kmh: float
    min_line_m: int
    kids: bool
    forecast_ttl: int
    per_beach: int

    @classmethod
    def read(cls, values):
        supported = {'forecast_ttl', 'kids', 'locale', 'max_cross_kmh', 'max_gust_kmh', 'min_line_m', 'per_beach'}
        unknown = sorted(values.keys() - supported)
        if unknown:
            raise Problem('UNKNOWN_QUERY_FACT', unknown[0])
        kids = values.get('kids')
        if type(kids) is not bool:
            raise Problem('QUERY_BOOLEAN_REQUIRED', 'kids')
        parsed = cls(
            max_gust_kmh=real(values.get('max_gust_kmh'), 'max_gust_kmh', 0, 150),
            max_cross_kmh=real(values.get('max_cross_kmh'), 'max_cross_kmh', 0, 150),
            min_line_m=integer(values.get('min_line_m'), 'min_line_m'),
            kids=kids,
            forecast_ttl=integer(values.get('forecast_ttl'), 'forecast_ttl', 1, 86400),
            per_beach=integer(values.get('per_beach'), 'per_beach', 1, 10),
        )
        return parsed
