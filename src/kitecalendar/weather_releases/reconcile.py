from collections import defaultdict
from itertools import groupby
from operator import itemgetter

from ..primitives import Problem


def apply_changes(previous, incoming):
    rows, removed, rights = {}, previous.tombstones.copy(), previous.scoped.copy()
    pending = [(ref,0,row) for ref,row in previous.rows.items()]
    pending.extend((row['key'],1,row) for row in incoming)
    edits, duplicates = [], []
    for ref, events in groupby(sorted(pending,key=lambda item:item[:2]),key=itemgetter(0)):
        chain = list(events)
        live = chain[0][2] if chain[0][1] == 0 else None
        kind, next_row = chain[-1][1:]
        if kind == 0:
            rows[ref] = live
            continue
        barrier = removed.get(ref,0)
        highest = max(barrier,live['revision'] if live else 0)
        if next_row['revision'] <= highest:
            if next_row == live or (next_row['withdraw'] and barrier == next_row['revision']):
                duplicates.append(ref)
                if live:
                    rows[ref] = live
                continue
            error = 'STALE_SOURCE_REVISION' if highest > next_row['revision'] else 'EDITION_RECORD_CONFLICT'
            raise Problem(error,ref,409)
        edits.append(ref)
        if next_row['withdraw']:
            removed[ref] = next_row['revision']
            rights.pop(ref,None)
        else:
            rows[ref] = next_row
            rights[ref] = next_row['audience']
    return rows,removed,rights,edits,duplicates


def recover_rows(active, archive):
    reopened = {}
    restrictions = {ref: frozenset(roles) for ref,roles in active.scoped.items()}
    for ref, previous in sorted(archive.rows.items()):
        if active.tombstones.get(ref,0) >= previous['revision']:
            continue
        prior = frozenset(previous['audience'])
        enforced = restrictions.get(ref,prior)
        if 'all' in prior:
            audience = enforced
        elif 'all' in enforced:
            audience = prior
        else:
            audience = prior.intersection(enforced)
        reopened[ref] = dict(previous,audience=sorted(audience))
    return reopened,dict(active.tombstones),dict(active.scoped)


def distinct_beach_minutes(windows):
    total, trailing = 0, 0
    for start, finish in sorted(windows):
        total += max(0, finish-max(start, trailing))
        trailing = max(trailing, finish)
    return total // 60


def summarize_change(before, after):
    by_shore = defaultdict(list)
    weather_updates, shorter, missing_bulletins = [], [], []
    for field_id, outing in sorted(after.items()):
        meteorology = outing['fields']
        issued = meteorology['announced']
        valid_from = max(outing['opens'], issued)
        if valid_from >= outing['closes']:
            missing_bulletins.append(field_id)
            continue
        beach = meteorology['beach']
        by_shore[beach].append((valid_from, outing['closes'], meteorology['gust_kmh'], meteorology['family']))
        older = before.get(field_id)
        if older is not None:
            old_weather = older['fields']
            if old_weather['gust_kmh'] < meteorology['gust_kmh'] or old_weather['cross_kmh'] < meteorology['cross_kmh']:
                weather_updates.append({'field': field_id, 'gust_kmh': meteorology['gust_kmh'], 'cross_kmh': meteorology['cross_kmh']})
            if outing['closes'] < older['closes']:
                shorter.append({'field': field_id, 'last_launch_at': outing['closes']})
    forecasts = {beach: {'published_minutes': distinct_beach_minutes((start, stop) for start, stop, _, _ in rows),
                         'strongest_gust_kmh': max(row[2] for row in rows), 'has_family_program': any(row[3] for row in rows)}
                 for beach, rows in sorted(by_shore.items())}
    return {'beach_bulletins': forecasts, 'stronger_wind': weather_updates,
            'early_closures': shorter, 'no_bulletin_window': missing_bulletins}
