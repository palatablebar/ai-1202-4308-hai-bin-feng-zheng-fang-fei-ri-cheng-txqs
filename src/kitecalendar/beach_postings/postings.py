from collections import Counter, defaultdict
from math import log1p
import re
import unicodedata


UNIT = re.compile(r'[\u3400-\u9fff]+|[^\W_]+', re.UNICODE)


def searchable(value):
    return unicodedata.normalize('NFKC', value).casefold()


def fragments(value):
    bits = []
    for word in UNIT.findall(searchable(value)):
        bits.append(word)
        if all('\u3400' <= ch <= '\u9fff' for ch in word):
            bits.extend(word[i:i+2] for i in range(len(word) - 1))
    return bits


from collections import defaultdict


class Postings:
    def __init__(self, rows):
        self.documents, self.display, self.tags = {}, {}, {}
        self.collections = {}
        self.collections_by_fragment = defaultdict(set)
        for value in rows:
            identifier = value['key']
            lines = tuple(searchable(value[prop]) for prop in ('label','body'))
            attached_tags = tuple(map(searchable,value['tags']))
            tag_and_label = frozenset(part for text in (lines[0],*attached_tags) for part in fragments(text))
            body_terms = frozenset(fragments(lines[1]))
            self.documents[identifier], self.display[identifier] = value, lines
            self.tags[identifier] = attached_tags
            self.collections[identifier] = tag_and_label, body_terms
            for word in tag_and_label|body_terms:
                self.collections_by_fragment[word].add(identifier)

    def lexical(self, query, eligible):
        asked = set(part for term in query for part in fragments(term))
        matched = set()
        for symbol in asked:
            matched |= self.collections_by_fragment.get(symbol,set())
        matching = {}
        total = max(1,len(self.collections))
        for candidate in matched & eligible:
            headline, description = self.collections[candidate]
            all_terms = headline | description
            shared = asked & all_terms
            rates = ((total-len(self.collections_by_fragment[token])+1)/total for token in sorted(shared))
            rare_weight = sum(rates)
            breadth = len(shared)/len(asked)
            precision = len(shared)/max(1,len(all_terms))
            anchored = len(asked & headline)
            matching[candidate] = rare_weight + 2*breadth + precision + anchored / 2
        return matching

    def eligible(self, negative):
        denied = {name for name, fields in self.display.items()
                  if any(any(term in field for field in (*fields, *self.tags[name])) for term in negative)}
        return self.documents.keys() - denied

    def matched(self, name, terms):
        title, detail = self.display[name]
        return tuple(term for term in terms if term in title or term in detail or term in self.tags[name])

    def secondary(self, terms, eligible):
        board = {}
        for name in eligible:
            headline, _ = self.display[name]
            tags = self.tags[name]
            anchors = tuple(UNIT.findall(headline)) + tags
            total = 0
            for token in terms:
                for anchor in anchors:
                    if anchor == token:
                        total += 7
                        break
                    if len(token) > 1 and anchor.startswith(token):
                        total += 3
                        break
            if total:
                board[name] = total
        return board


def rank_fuse(channels, cap):
    ledger = defaultdict(list)
    for label, raw in channels.items():
        ranked = sorted((name for name in raw if raw[name] > 0), key=lambda name: (-raw[name], name))
        for rank, name in enumerate(ranked[:cap], 1):
            ledger[name].append((label, 1.0 / (28 + rank)))
    return {name: (sum(score for _, score in evidence), tuple(lane for lane, _ in evidence))
            for name, evidence in ledger.items()}


from collections import defaultdict


def score_beaches(documents, candidates, limits):
    by_sector = defaultdict(list)
    gust, cross, line, family = limits
    for forecast_id in candidates:
        field = documents[forecast_id]['fields']
        if field['length_m'] < line or (family and not field['family']):
            continue
        if field['gust_kmh'] > gust or field['cross_kmh'] > cross:
            continue
        safety_factor = min((gust-field['gust_kmh'])/(1+gust), (cross-field['cross_kmh'])/(1+cross))
        by_sector[field['beach']].append((forecast_id,safety_factor,field['announced']))
    return by_sector


def domain_lane(postings, intent, candidates):
    limits = [intent.facts.get(label) for label in ('max_gust_kmh','max_cross_kmh','min_line_m','kids')]
    if any(type(value) not in (int,float) or value < 0 for value in limits[:3]):
        return {}
    local = score_beaches(postings.documents,candidates,limits)
    exposure = {}
    for spots in local.values():
        for order,(forecast,risk,_) in enumerate(sorted(spots,key=lambda row:(-row[1],-row[2],row[0]))):
            exposure[forecast] = (1 + risk) / (1 + order)
    return exposure
