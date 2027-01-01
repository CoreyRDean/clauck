"""Describe the assembled plan without invoking user code, resolving credentials or reading sources."""
import re

import engine
import graph
import plan_inspection
import result_routes


# Review receives the draft, author inputs and optional context. A later
# result cannot travel backwards. A task prompt is not an independent input.
# These are questions about one criterion, never new launch rules.
_ACTION = re.compile(
    r'\b(?:open|verify|test|inspect|read|launch|run|confirm|check|compare|require|ensure|'
    r'validate|evidence|verification|proof|demonstrate|observe)\b', re.I)
_SAVED = re.compile(
    r'\b(?:(?:written|saved|exported|delivered|on.disk|output|installed|packaged) '
    r'(?:\w+ ){0,3}(?:files?|artifacts?|build|package|copy|page|[a-z0-9_-]+\.[a-z0-9]+)|'
    r'(?:file|artifact) (?:on disk|exists|was written|has been written)|file readback|write receipt)\b', re.I)
_EXPECTED = re.compile(
    r'\b(?:independent(?:ly)?|reference|expected|exact|authoritative|approved|required) '
    r'(?:[\w-]+ ){0,3}(?:policy|content-security-policy|CSP)\b', re.I)
_LIMITED = re.compile(
    r'\b(?:avoid|never|without|optional(?:ly)?|if available|unless|if supplied|do not|don.t|'
    r'no need|not (?:required|needed)|not yet|later|after (?:the )?(?:writer|write|export)|'
    r'(?:propose|describe|plan|specify|design|outline) (?:a |the |how |tests? )|'
    r'(?:static|source) (?:review|inspection|only)|(?:provided|supplied) (?:file|receipt|evidence))\b', re.I)


def _questions(text):
    def quoted(m):
        return 'example' if _ACTION.search(m[0]) or _EXPECTED.search(m[0]) else m[0]

    cleaned = re.sub(r'''"[^"\n]*"|“[^”\n]*”|(?<!\w)'[^'\n]*'(?!\w)|\x60[^\x60\n]*\x60''', quoted, text)
    for s in re.split(r'[;\n!?]|\.(?=\s|$)', cleaned):
        if _LIMITED.search(s) or not _ACTION.search(s):
            continue
        if _SAVED.search(s) or (re.search(r'\b(?:open|run|launch|play|load)\b', s, re.I) and
                                re.search(r'\b[\w-]+\.(?:html?|app|exe)\b', s, re.I)):
            yield 'file'
        if _EXPECTED.search(s):
            yield 'policy'


def _review_order(plan, live, conditional):
    """Follow declared inputs and wires. Do not inspect or run Script code."""
    import evidence_requests
    receipts = {k for k in live if plan.nodes[k]['kind']=='check' and
                plan.nodes[k]['config']['op']=='text_receipt'}
    programs = {k for k in live if plan.nodes[k]['kind']=='program' and any(
        evidence_requests.output_port(plan.nodes[k], port) for _,port,_ in plan.edges[k])}
    questions = []
    for key, node in plan.nodes.items():
        if key not in live or node['kind']!='review':
            continue
        cues = {}
        for i, text in enumerate(node['config']['criteria']):
            for cue in _questions(text):
                cues.setdefault(cue, i)
        if not cues:
            continue
        author = plan.targets[key]
        if 'policy' in cues:
            # Other inputs might contain a policy. Ask for a check, never a grant.
            # graph._support limits the optional second Review port to
            # derivatives of this draft. It cannot introduce a policy input.
            policies = {k for k, port, _ in plan.edges[author] if k in live and
                        plan.nodes[k]['out'] in ('text', 'object', 'array') and
                        re.search('policy|csp', k.rsplit('/', 1)[-1]+' '+port, re.I)}
            if not policies - conditional:
                questions.append(dict(node=key, kind='policy', criterion=cues['policy'],
                                      conditional=key in conditional or bool(policies)))
        if 'file' not in cues or not (receipts or programs):
            continue
        later = (receipts | programs) & plan.affected(key)
        if not later:
            continue
        # An unrelated earlier Script or receipt cannot make this later
        # result visible. Keep the question scoped to that specific result.
        target = min(later, key=lambda k:(k not in receipts, k in conditional, k))
        questions.append(dict(node=key, kind='file', criterion=cues['file'], later=target,
                              conditional=key in conditional or target in conditional))
    return questions


def _cost(plan, calls, selected):
    return dict(calls=sum(c['turns'] for c in calls if c['node'] in selected),
                reviews=sum(c['turns'] for c in calls if c['kind']=='review' and c['node'] in selected),
                scripts=sum(plan.nodes[k]['kind']=='program' for k in selected),
                decisions=sum(plan.nodes[k]['kind']=='human' for k in selected))


def inspect(plan, report, *, inputs=None, maximum=None):
    """These are upper counts for one pass of the known graph before retries."""
    _, conditional, skipped, _ = result_routes.routes(plan, inputs or {})
    live = plan.nodes.keys() - skipped
    calls = report['calls'] if report is not None else [
        dict(node=k, kind=n['kind'], turns=len(n['config']['criteria']) if n['kind']=='review' else 1)
        for k,n in plan.nodes.items() if engine.uses_model(n)]
    counts = _cost(plan, calls, live)
    changes = {}
    evidence = []
    for key, node in plan.nodes.items():
        if key not in live:
            continue
        kind, cfg = node['kind'], node['config']
        if key in plan.targets:
            target = plan.targets[key]
            if target in live:
                if target not in changes:
                    changes[target] = dict(target=target, triggers=[], **_cost(plan, calls, live & plan.affected(target)))
                changes[target]['triggers'].append(key)
        row = dict(node=key, conditional=key in conditional)
        if kind == 'review':
            target = plan.targets[key]
            evidence.append(dict(row, kind=kind, target=target, criteria=len(cfg['criteria']),
                                 authorInputs=[port for k,port,_ in plan.edges[target] if k in live],
                                 context=any(port=='context' and k in live for k,port,_ in plan.edges[key])))
        elif kind == 'check':
            evidence.append(dict(row, kind='check', rule=cfg['op']))
        elif kind in ('program','human'):
            evidence.append(dict(row, kind=kind))
    result = dict(counts, changes=list(changes.values()), evidence=evidence, dynamic=bool(plan.dynamic),
                  contracts=sum(n['kind']=='agent' and 'contract' in n['config']
                                for k,n in plan.nodes.items() if k in live),
                  agents=sum(plan.nodes[k]['kind']=='agent' for k in live),
                  conditional=len(conditional & live), skipped=len(skipped))
    if report is not None:
        questions = _review_order(plan, live, conditional)
        if questions:
            result['reviewOrder'] = questions
    if maximum is not None:
        result['remaining'] = maximum - result['calls']
    return result


def preflight(g, plan, result, inputs, policy, terms, research, reference, budget, design):
    requirements = plan_inspection.resources(plan, inputs, policy=policy, terms=terms, research=research,
                                            reference=reference, design=design)
    if requirements:
        result['requirements'] = requirements
    if plan.scoped and not design and not reference and not plan_inspection.requires_originals(plan, inputs):
        result['noActiveReaders'] = True
    if budget is not None:
        coverage = inspect(plan, None, inputs=inputs, maximum=budget['maximum']-budget['used'])
        if coverage['changes'] or coverage['remaining'] < 0:
            result['correctionBudget'] = {k:coverage[k] for k in ('calls','remaining','changes','dynamic')}
