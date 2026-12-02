from ..flight_records import track_record
from ..primitives import Problem
from collections import Counter
from math import isfinite

from .contracts import allow, refuse


def wind(fields, reading, at, ttl):
    instant = fields['announced']
    values = (fields['gust_kmh'], fields['cross_kmh'])
    if reading:
        values = (reading.get('gust_kmh'), reading.get('cross_kmh'))
        instant = reading['observed_at']
        if reading.get('schema') != 'wind-v2':
            return None
    if instant > at or at-instant >= ttl:
        return None
    if any(type(n) not in (int, float) or not 0 <= n <= 150 or not isfinite(n) for n in values):
        return None
    return values, instant


def evaluate(hits, flight, frame, states, intent):
    approved, notes = [], []
    for hit in hits:
        row = hit.row
        site = row['fields']
        conditions = states.get(row['key'])
        forecast = wind(site, conditions.reading if conditions else {}, frame.at, flight.forecast_ttl)
        if forecast is None:
            notes.append(refuse(hit, 'WIND_OBSERVATION_UNUSABLE'))
            continue
        (gust, cross), applied_at = forecast
        if gust > flight.max_gust_kmh or cross > flight.max_cross_kmh:
            notes.append(refuse(hit, 'WIND_WINDOW_CLOSED', gust_kmh=gust, cross_kmh=cross))
            continue
        if site['length_m'] < flight.min_line_m or (flight.kids and not site['family']):
            notes.append(refuse(hit, 'FLIGHT_FIELD_CONSTRAINT'))
            continue
        # 放飞实绩只在当前修订号、查询时刻前的反馈上汇总（由信号折叠保证），
        # 老场次凭成功放飞记录获得有界加成；无实绩的新场次不被惩罚。
        record = track_record(conditions) if conditions is not None else None
        record_bonus = record.bonus if record is not None else 0.0
        slack = min(flight.max_gust_kmh-gust, flight.max_cross_kmh-cross)
        evidence = {'shore': site['beach'], 'ttl_until': applied_at+flight.forecast_ttl,
                    'cross_kmh': cross, 'gust_kmh': gust, 'wind_code': site['wind_code'],
                    'flight_record_bonus': record_bonus}
        if record is not None and (record.exposures or record.decided):
            evidence['flight_record'] = record.evidence()
        approved.append(allow(hit, 'WIND_WINDOW', slack+hit.score+record_bonus, **evidence))
    quotas, order = Counter(), []
    for choice in sorted(approved, key=lambda result: (-result.value, result.details['ttl_until'] * -1, result.hit.row['key'])):
        beach = choice.details['shore']
        if quotas[beach] >= flight.per_beach:
            notes.append(refuse(choice.hit, 'SHORE_FRONT_PAGE_CAP'))
        else:
            quotas[beach] += 1
            order.append(choice)
    return order + notes



def wind_profile(hit, requirements, frame):
    """The receipt distinguishes the published gust margin from the measured value."""
    listing = hit.row
    row = listing['fields']
    value = requirements.max_gust_kmh-row['gust_kmh']
    return {
        'bulletin_gust_slack_kmh': round(value, 6),
        'published_gust_kmh': row['gust_kmh'],
        'listing_revision': listing['revision'],
        'record_opens': listing['opens'],
        'record_closes': listing['closes'],
    }


def verify_need(self):
    if self.max_cross_kmh > self.max_gust_kmh:
        raise Problem('WIND_VECTOR_LIMITS_INCONSISTENT')



def beach_disposition(requirements, confirmed, excluded):
    review = {
        'gust_ceiling': requirements.max_gust_kmh,
        'minimum_field_m': requirements.min_line_m,
        'bulletin_age_limit': requirements.forecast_ttl,
    }
    effects = {reason:0 for reason in ('WIND_WINDOW_CLOSED', 'SHORE_FRONT_PAGE_CAP')}
    measurements = {}
    for decision in confirmed:
        part = decision.details.get('ttl_until')
        if part is not None:
            measurements[decision.hit.row['key']] = part
    for deferred in excluded:
        restriction = deferred.reason
        if restriction in effects:
            effects[restriction] += 1
    review['dispositions'] = effects
    review['observed_ttl_until'] = measurements
    review['material_checks_complete'] = all(item.hit.row['revision']>0 for item in confirmed)
    return {'flight_admission':review}
