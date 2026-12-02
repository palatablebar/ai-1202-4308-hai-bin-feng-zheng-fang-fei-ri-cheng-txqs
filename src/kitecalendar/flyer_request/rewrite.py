import unicodedata
from ..primitives import integer, key, real
from string import ascii_lowercase, digits
import re

from .contracts import Span, normalize_with_offsets, normalized
from ..primitives import Problem


WORDS = re.compile(r'[\u3400-\u9fff]+|[a-z0-9]+(?:[.:-][a-z0-9]+)*|[^\W_\u3400-\u9fff]+', re.UNICODE)
FILLERS = frozenset({'找', '查', '问', '看', '借', '办', '调', '配', '约', '还有呢', '同前', '呢', 'where', 'please'})


def tokens(value):
    return tuple(dict.fromkeys(word.group(0) for word in WORDS.finditer(normalized(value))
                               if word.group(0) not in FILLERS))


from bisect import bisect_right


def boundaries(source):
    blocked = re.finditer(r'(?<![^\s；;,，、])(?:[-!]|排除:)[^\s；;,，、]+',source)
    cursor = 0
    for negative in blocked:
        if negative.start()>cursor:
            yield cursor,negative.start()
        cursor = negative.end()
    if cursor < len(source):
        yield cursor,len(source)


def candidates(aliases, query, locale, at):
    included = tuple(boundaries(query))
    emitted = set()
    for rule in aliases:
        if at < rule['from'] or at>=rule['until'] or rule['locale'] not in ('any',locale):
            continue
        title = normalized(rule['term'])
        if not title:
            continue
        constraint = re.compile(('(?<![a-z0-9])' if title[0] in ascii_lowercase+digits else '')+re.escape(title)+
                                ('(?![a-z0-9])' if title[-1] in ascii_lowercase+digits else ''))
        for possible in constraint.finditer(query):
            left,right = possible.span()
            if any(begin<=left and right<=stop for begin,stop in included):
                evidence = (left,right,normalized(rule['target']),2*rule['priority']+(rule['locale']==locale!='any'))
                if evidence not in emitted:
                    emitted.add(evidence)
                    yield evidence


def select_matches(options):
    from bisect import bisect_left
    forward = sorted(options,key=lambda span:(span[0],span[1],span[2],-span[3]))
    starts = [span[0] for span in forward]
    solutions = [(0, 0, ())] * (len(forward)+1)
    for index in range(len(forward)-1,-1,-1):
        head = forward[index]
        future = solutions[bisect_left(starts,head[1],index+1)]
        take = (future[0]+head[1]-head[0],future[1]+head[3],(head,)+future[2])
        skip = solutions[index+1]
        solutions[index] = max((take,skip),key=lambda result:(result[0],result[1],-len(result[2])))
    return solutions[0][2]


def expand(raw, aliases, locale, at):
    phrase, positions = normalize_with_offsets(raw)
    marked = select_matches(tuple(candidates(aliases,phrase,locale,at)))
    rendered, recorded = [], []
    old = 0
    for a,b,value,weight in marked:
        left,right = positions[a][0],positions[b-1][1]
        if left >= old:
            recorded.append(Span(left,right,raw[left:right],value,weight))
            rendered.append(raw[old:left]+' '+value+' ')
            old = right
    rendered.append(raw[old:])
    final = ' '.join(''.join(rendered).split())
    if len(final)>640:
        raise Problem('QUERY_EXPANSION_TOO_LARGE')
    return final,tuple(recorded)


def signed_terms(sentence):
    punctuation = '\\s；;,，、'
    positives, negatives = {}, {}
    scanner = re.compile(f'(?P<direction>排除:|[-!]+)?(?P<value>[^{punctuation}]+)')
    for indexed in scanner.finditer(sentence):
        direction, fragment = indexed.groups()
        destination = negatives if direction else positives
        destination.update(dict.fromkeys(tokens(fragment)))
    return tuple(positives),tuple(negatives)

INLINE_FOCUS = re.compile(r'(?<!\S)阵风上限=([^，；、,;\s]+)')


def extract_focus(body, facts):
    qualifier = None
    filtered = dict(facts)
    for occurrence in INLINE_FOCUS.finditer(body):
        value = unicodedata.normalize('NFKC',occurrence[1])
        try:
            parsed = real(float(value), 'max_gust_kmh', 0, 150)
        except (ValueError, OverflowError):
            raise Problem('INVALID_INLINE_MAX_GUST_KMH', 'max_gust_kmh') from None
        if qualifier is not None and qualifier != parsed:
            raise Problem('CONFLICTING_INLINE_MAX_GUST_KMH', 'max_gust_kmh')
        qualifier = parsed
    if qualifier is not None:
        if 'max_gust_kmh' in filtered and filtered['max_gust_kmh'] != qualifier:
            raise Problem('CONFLICTING_INLINE_MAX_GUST_KMH', 'max_gust_kmh')
        filtered['max_gust_kmh'] = qualifier
    masked = INLINE_FOCUS.sub(lambda match: ' '*len(match[0]),body)
    return masked, filtered
