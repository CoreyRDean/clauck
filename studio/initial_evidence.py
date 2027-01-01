"""One manual run's optional byte receipt. No search, tools or model dispatch."""
import re

import engine
import graph
import intake
import privacy


_METHOD = 'selected-originals-v1'
_REFRESH = 'The sources, request or workflow changed. Preview the local byte check again.'


def _scope(plan, key):
    graph.require(not plan.dynamic and intake.collection_inputs(plan).get(key) == '',
                  'Choose local references for an unpinned document input in a fixed workflow.')
    reachable = plan.affected(key)
    authors = sorted(k for k in reachable if plan.nodes[k]['kind'] == 'agent'
                     and engine.allows_references(plan.nodes[k]))
    graph.require(authors, 'No connected Agent can use these local references. '
                  'Connect an Agent with source access or run without the byte check.')
    reviewers = sorted(k for k in plan.targets if plan.nodes[k]['kind'] == 'review'
                       and plan.targets[k] in authors)
    return dict(authors=authors, reviewers=reviewers)


class _Selection:
    def __init__(self, g, references, question):
        graph.validate(g)
        graph.require(type(references) is dict, 'Choose local references.')
        extra = ' confirmed' if 'confirmed' in references else ''
        graph.shape(references, 'token selected input' + extra, 'Byte check selection')
        selected = references['selected']
        self.key = references['input']
        graph.require(type(self.key) is str and type(references.get('confirmed', False)) is bool
                      and type(references['token']) is str and type(selected) is list and selected
                      and all(type(s) is str for s in selected) and len(selected) == len(set(selected)),
                      'Choose local references.')
        graph.require(graph.string(question) and len(question.encode()) <= graph.LIMIT,
                      'Describe what to do with the sources within the run input limit.')
        privacy.screen([g, question])
        self.scope = _scope(engine._Plan(g), self.key)
        self.question = question
        self.graph_digest = graph.digest(g)
        self.selection = graph.digest([_METHOD, self.graph_digest, references['token'],
                                       sorted(selected), self.key, question])

    def measure(self, documents):
        import source_checks
        result = source_checks.measure(documents, self.question.encode(), initial=True, full=True)
        del result['inventory'], result['matches']
        result.update(self.scope, receiptBytes=len(result['text'].encode()),
                      promptBytes=len(graph.encode(result['text'])))
        result['complete'] = (result['controlPassed'] and result['receiptHashes'] == 'full'
                              and result['receiptRows'] == result['count'] > 0)
        result['proof'] = graph.digest([self.selection, result])
        return result


def preview(home, g, references, question):
    """Display the exact receipt before consent. Leave the picker draft available."""
    import ref_grants
    selection = _Selection(g, references, question)
    documents = ref_grants.Store(home).preview_documents(references['token'], references['selected'])
    return selection.measure(documents)


class Approval(_Selection):
    """Bind a reviewed proof to the verified bytes that Store.bind actually grants."""
    def __init__(self, g, references, question):
        request = dict(references)
        self.proof = request.pop('evidenceProof', None)
        graph.require(type(self.proof) is str and re.fullmatch('[0-9a-f]{64}', self.proof)
                      and request.get('confirmed') is True, 'Confirm the local byte check in Studio.')
        super().__init__(g, request, question)
        self.identity = graph.digest([self.selection, self.proof])
        self.binding = None

    def capture(self, documents):
        import ref_grants
        result = self.measure(documents)
        if result['proof'] != self.proof:
            raise ref_grants.EvidenceChanged(_REFRESH)
        if not result['complete']:
            raise ref_grants.EvidenceChanged('A full inventory and a passed clipping test are required. '
                                             'Change the selection or run without the byte check.')
        return dict(method=_METHOD, input=self.key, text=result['text'], **self.scope)

    def accept(self, occurrence, reference, record):
        self.binding = occurrence, reference, record

    def freeze(self, g, inputs, occurrence, reference):
        graph.require(self.binding and self.binding[:2] == (occurrence, reference)
                      and reference and graph.digest(g) == self.graph_digest
                      and inputs[self.key]['ownerRequest'] == self.question, _REFRESH)
        return self.binding[2]


def validate(record, reference):
    graph.shape(record, 'method input text authors reviewers', 'Initial byte check')
    graph.require(reference and record['method'] == _METHOD and type(record['input']) is str
                  and type(record['text']) is str and record['text']
                  and len(graph.encode(record['text'])) <= graph.LIMIT
                  and type(record['authors']) is list and record['authors']
                  and type(record['reviewers']) is list
                  and all(type(k) is str for k in record['authors'] + record['reviewers']),
                  'Invalid initial byte check')


def for_author(record, plan, key, states, versions):
    """A branch must actually have contributed to this Agent before it gets the receipt."""
    if record and key in record['authors'] and engine.allows_references(plan.nodes[key]):
        active = dict(states)
        active[key] = dict(versions=versions)
        if record['input'] in plan.contributors(active, key):
            return record['text']
    return ''
