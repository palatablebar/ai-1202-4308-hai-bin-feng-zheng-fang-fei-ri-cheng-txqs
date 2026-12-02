from collections import Counter


class Disposition:
    def __init__(self, frame, query, retrieved, decided):
        self.route_size = frame.size
        self.visits = []
        self.denials = Counter()
        self.bag = set()
        self.query_terms = frozenset(query.positive)
        self.edition = decided.edition
        self.routes = dict(retrieved.route_counts)
        self.total = len(retrieved.hits)
        self.population = retrieved.pool_size
        self.approved = len(decided.allowed)
        for blocked in decided.withheld:
            self.denials[blocked.reason] += 1
        if self.approved+sum(self.denials.values()) != self.total:
            raise RuntimeError('disposition count changed during publication')
        for position,item in enumerate(decided.allowed[:self.route_size],1):
            entity = item.hit.row
            self.bag.update(item.hit.overlap)
            self.visits.append({'rank':position,'key':entity['key'],'label':entity['label'],
                                'details':dict(item.details),'revision':entity['revision'],
                                'group':entity['group'],'reason':item.reason,'score':round(item.value,6),
                                'sources':list(item.hit.routes),'matched':list(item.hit.overlap),'until':entity['closes']})

    def metrics(self):
        ratio = len(self.bag & self.query_terms)/len(self.query_terms) if self.query_terms else 0.0
        return {'eligible':self.approved,'considered':self.total,'query_coverage':ratio,
                'indexed':self.population,'withheld':sum(self.denials.values()),'rendered':len(self.visits)}


def compile_result(frame, query, retrieved, decided):
    checklist = Disposition(frame, query, retrieved, decided)
    return checklist.visits, checklist.denials, checklist.metrics()


from collections import Counter
from dataclasses import asdict

from .contracts import Receipt
from ..primitives import Problem


def render(frame, terms, retrieval, policy):
    if terms.edition != policy.edition or retrieval.edition != terms.edition:
        raise Problem('RECEIPT_VERSION_MISMATCH', status=409)
    entries, reasons, metrics = compile_result(frame, terms, retrieval, policy)
    receipt = {'status':'matched' if entries else 'insufficient_evidence', 'operation':'find-flyouts',
               'rows':entries, 'metrics':metrics, 'filters':dict(sorted(reasons.items())),
               'query':{'effective':terms.changed,'follows_context':terms.carried,
                        'changes':[asdict(span) for span in terms.rewrites]},
               'business_checks':policy.review,'retrieval_paths':retrieval.route_counts, 'versions':{'terms':terms.edition,'index':retrieval.edition,
                   'policy':policy.edition,'receipt':policy.edition},
               'business_result':operational_view(entries,reasons,terms), 'flight_program': flight_program(entries,metrics)}
    return Receipt(policy.edition, terms.stamp, policy.signal_head, frame.request, receipt)


def operational_view(rows, suppressed, query):
    first_position = {}
    signatures = set()
    for offset, card in enumerate(rows,1):
        first_position.setdefault(card['group'],offset)
        signatures.add(tuple(card['sources']))
    position = sorted(first_position.items(),key=lambda pair:pair[1])
    return {'groups_reached':len(first_position),'first_positions':dict(position),
            'distinct_retrieval_paths':len(signatures),'front_page_size':len(rows)}


def flight_program(rows, stat):
    issued = tuple(row for row in rows if row['revision'] > 0)
    weather_refresh_due = min((line['details']['ttl_until'] for line in issued if line['details'].get('ttl_until') is not None),default=None)
    scoped = {}
    feedback = {}
    for delivered in issued:
        bucket = delivered['group']
        row = {'record':delivered['key'], 'revision':delivered['revision'], 'reason':delivered['reason']}
        scoped.setdefault(bucket,[]).append(row)
        evidence = delivered['details'].get('flight_record')
        if evidence is not None:
            feedback[delivered['key']] = evidence
    return {'weather_refresh_due':weather_refresh_due,'issued_by_group':scoped,
            'feedback_evidence':feedback,'omitted_candidates':stat['eligible']-stat['rendered']}
