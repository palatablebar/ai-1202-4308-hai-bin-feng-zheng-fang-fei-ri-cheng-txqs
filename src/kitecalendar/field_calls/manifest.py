from collections import defaultdict

from .contracts import Listing
from ..primitives import Problem, fingerprint, integer, key, real, text, vector, words


from dataclasses import dataclass

@dataclass(frozen=True)
class FieldCallsAttributes:
    beach: str
    gust_kmh: float
    cross_kmh: float
    length_m: int
    family: bool
    announced: int
    wind_code: str

    @classmethod
    def read(cls, attributes):
        unknown = sorted(set(attributes) - {'beach', 'gust_kmh', 'cross_kmh', 'length_m', 'family', 'announced', 'wind_code'})
        if unknown:
            raise Problem('UNRECOGNIZED_ATTRIBUTE', unknown[0])
        if 'beach' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'beach')
        beach = text(attributes['beach'], 'beach', 96)
        if 'gust_kmh' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'gust_kmh')
        gust_kmh = real(attributes['gust_kmh'], 'gust_kmh', 0, 150)
        if 'cross_kmh' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'cross_kmh')
        cross_kmh = real(attributes['cross_kmh'], 'cross_kmh', 0, 150)
        if 'length_m' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'length_m')
        length_m = integer(attributes['length_m'], 'length_m', 1, 1000)
        if 'family' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'family')
        if type(attributes['family']) is not bool:
            raise Problem('BOOLEAN_REQUIRED', 'family')
        family = attributes['family']
        if 'announced' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'announced')
        announced = integer(attributes['announced'], 'announced')
        if 'wind_code' not in attributes:
            raise Problem('ATTRIBUTE_MISSING', 'wind_code')
        wind_code = text(attributes['wind_code'], 'wind_code', 96)
        if wind_code not in ('N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW', 'CALM'):
            raise Problem('ATTRIBUTE_OUT_OF_DOMAIN', 'wind_code')
        return cls(
            beach=beach,
            gust_kmh=gust_kmh,
            cross_kmh=cross_kmh,
            length_m=length_m,
            family=family,
            announced=announced,
            wind_code=wind_code,
        )

    def export(self):
        return {
            'beach': self.beach,
            'gust_kmh': self.gust_kmh,
            'cross_kmh': self.cross_kmh,
            'length_m': self.length_m,
            'family': self.family,
            'announced': self.announced,
            'wind_code': self.wind_code,
        }


def wind_vector(fields):
    if fields['cross_kmh'] > fields['gust_kmh']:
        raise Problem('CROSSWIND_EXCEEDS_GUST')


def validate_fields(fields, schema):
    verified = FieldCallsAttributes.read(fields).export()
    wind_vector(verified)
    return verified


def review_rows(stream, policy, market):
    versions = defaultdict(list)
    rejected = []
    for line, raw in enumerate(stream, 1):
        try:
            listing = Listing.read(raw, market)
            row = listing.envelope()
            if not listing.withdraw:
                row['fields'] = validate_fields(listing.fields, policy)
        except Problem as error:
            rejected.append({'line': line, **error.response()})
            continue
        versions[listing.key].append((line, row))
    ordered = []
    for identity, candidates in sorted(versions.items()):
        values = defaultdict(list)
        newest = max(row['revision'] for _, row in candidates)
        for line, row in candidates:
            if row['revision'] == newest:
                values[fingerprint(row)].append((line,row))
            else:
                rejected.append({'line': line, 'error': 'SUPERSEDED_FEED_ROW', 'key': identity})
        if len(values) != 1:
            for colliding in values.values():
                rejected.extend({'line': line, 'error': 'REVISION_CONTENT_COLLISION', 'key': identity} for line, _ in colliding)
            continue
        copies = next(iter(values.values()))
        ordered.append(copies[0][1])
        rejected.extend({'line': line, 'error': 'DUPLICATE_FEED_ROW', 'key': identity} for line, _ in copies[1:])
    return ordered, sorted(rejected, key=lambda issue: issue['line'])
