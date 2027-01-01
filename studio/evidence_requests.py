"""Recognize possible references in owner input. This module never opens a locator."""
import re
from urllib.parse import urlsplit

import engine
import evidence_scope as scope
import graph
import privacy
from graph import require

_MAX = 12
_REMOTE = re.compile(r"\bhttps?://[^\s\x00-\x1f<>'\x22\`]+", re.I)
_PATH = re.compile(r"""(?:^|[\s=(\[])([~]?/(?!/)[^\s\x00-\x1f<>'"\`]+)""")
_QUOTED = re.compile(r"""([\`"'])([~]?/(?!/)[^\x00-\x1f\`"']+)\1""")
_REPO = re.compile(r'\b(repositor(?:y|ies)|repos?|checkout|branches|branch|open (?:pull requests?|PRs?))\b', re.I)
_LABEL = re.compile(r'\b(folder|directory|repo|repository|checkout|file)\s*[:=]?\s*$', re.I)
_REF_NAME = r"[\x60'\x22]?([A-Za-z0-9_][A-Za-z0-9_./-]{0,254})(?![\w./~^@:*-])"
_EXCLUSIONS = re.compile(
    r"\b(?:exclude[sd]?|excluding|except|avoid|ignore|skip|never|without|not|don['’]t|no|instead of|rather than)"
    r"(?:\s*[:=]\s*|\s+)(?:(?:use|using|read|inspect|include|check out|look at|rely on|on|from)\s+)?"
    r"(?:the\s+)?(?:(?:branch|ref|commit)(?:\s*[:=]\s*|\s+))?" + _REF_NAME, re.I)
_MORE = re.compile(r"""[\x60'"]?(?:\s*,\s*|\s+(?:or|and)\s+)""" + _REF_NAME, re.I)
# In ordinary prose "commit the change" is an action. Keep explicit
# selectors and full commit IDs. Never promote an abbreviated ID to a ref.
_COMMIT = r"commit(?!\s+(?:the|a|an)\s+(?![a-f0-9]{40}\b))"
_WANTED = re.compile(
    r"(?:\b(?:branch|ref|" + _COMMIT + r"|revision|target)(?:\s+(?:is|the))?(?:\s*[:=]\s*|\s+)"
    + _REF_NAME +
    r"|(?<![\w./-])(dev(?:elop)?|main|master|trunk|[0-9a-f]{40}|refs/(?:heads|remotes)/[a-z0-9_./-]+)"
    r"(?![\w/~^@:-]|\.\w))", re.I)
_IGNORE = set(('an the a open branch this repo is code and or repository only these its any our my your '
               'https http at on current it files for here file all source in from of with by as into to '
               'not do use read inspect exclude excluding ignore never except instead no without include review '
               'folder directory checkout if but then also PR PRs pull changes branches ref commit '
               'should must can will please before after').lower().split())


def _strings(value):
    todo = [value]
    while todo:
        item = todo.pop()
        if type(item) is str:
            yield item
        elif type(item) is list:
            todo.extend(reversed(item))
        elif type(item) is dict:
            if 'ownerRequest' in item and 'units' in item:
                # The contents of an imported collection are not owner instructions.
                todo.append(item['ownerRequest'])
            else:
                todo.extend(reversed(list(item.values())))


_OUTPUTS = {'destination', 'outputdirectory', 'outputfolder', 'outputdir', 'exportfolder', 'exportdirectory'}
_OUTPUT_PORTS = _OUTPUTS | {'folder', 'directory', 'outdir'}


_ROLE = r'\b(?:dest|destination|output[ _-]?(?:directory|folder|dir)|export[ _-]?(?:folder|directory))\b'
_READ_ROLE = re.compile(
    r'\b(?:read|review|inspect|search|analy[sz]e|open|list|scan|audit|examine|check|compare|diff)\b'
    r'(?:(?!\.(?!\w)|\b(?:then|save|write|export|deliver)\b)[^,;\n]){0,80}' + _ROLE +
    r'|' + _ROLE + r'[^.,;\n]{0,64}\b(?:source|input|evidence|inspect|read|review|repository|repo|checkout|branch|ref|' + _COMMIT + r'|revision)\b', re.I)


def output_port(node, port):
    cfg = node['config']
    return (node['kind'] == 'program' and port.lower().replace('_', '').replace('-', '') in _OUTPUT_PORTS and
            (cfg['stdin'] in ('@all', port) or port in cfg['argv']))


def source_inputs(plan, inputs, *, notes=(), recorded=()):
    """Omit only a standalone output path sent exclusively to Script directory ports.

    This affects suggestions, never the actual inputs or grants. Do not infer
    what the Script does. A separate mention still requests the same source.
    """
    candidates = set()
    for key, value in inputs.items():
        if ((key.lower() == 'dest' or key.lower().replace('_', '').replace('-', '') in _OUTPUTS) and
                key in plan.nodes and plan.nodes[key]['kind'] == 'input' and plan.nodes[key]['out'] == 'text' and
                type(value) is str and value.isprintable() and re.fullmatch(r'~?/(?!/).+', value) and
                not re.search(r'\s~?/|https?://|[,;|<>\x22\x60]', value, re.I)):
            # A path can contain spaces, but do not discard trailing source
            # instructions, revision constraints or a previously reviewed locator.
            tail = _without_locators(value)
            # Bare names like “dev” are common folder suffixes. A labelled
            # revision, a full ref or an exclusion still needs a source review.
            constrained = any(m[1] or m[2].lower().startswith('refs/') or len(m[2]) == 40
                              for m in _WANTED.finditer(tail))
            if (_REPO.search(tail) or constrained or _EXCLUSIONS.search(tail)
                    or _REMOTE.search(value) or (recorded and any(
                        s['origin'] in recorded for s in hints(value)['suggestions']))):
                continue
            candidates.add(key)
    if not candidates:
        return inputs
    if any(_READ_ROLE.search(_without_locators(text)) for text in _strings([inputs, notes])):
        return inputs
    consumed = set()
    for key, edges in plan.edges.items():
        node = plan.nodes[key]
        for src, port, _ in edges:
            if src not in candidates:
                continue
            if output_port(node, port):
                consumed.add(src)
            else:
                candidates.discard(src)
    return {k:v for k,v in inputs.items() if k not in candidates or k not in consumed}


def _output_citation(run, plan, value):
    """Recognize only a standalone citation of a recorded Script readback.

    This is a hint about the owner's request. It never checks the current file
    or grants acceptance. An explicit read or prior source stays reviewable.
    """
    strings = (s.strip() for s in _strings(value) if s.strip())
    match = re.fullmatch(r'(?i:(?:cite +)?verified output) *: *([\x22\x27\x60]?)(/[^"\x27\x60\r\n]+)\1',
                         next(strings, ''))
    if not match or next(strings, None):
        return False
    path = match[2]
    if not path.isprintable() or any(p in ('', '.', '..') for p in path.split('/')[1:]):
        return False
    if any(e['event'] == scope.EVENT and e['origin'] == origin(path) for e in run['events']):
        return False
    for event in reversed(run['events']):
        if event['event'] != 'completed' or not event.get('scriptResult'):
            continue
        key = event['node']
        state = run['states'].get(key, {})
        receipt = state.get('output')
        if (plan.nodes.get(key, {}).get('kind') != 'program' or state.get('status') != 'completed'
                or event.get('version') != state.get('version') or type(receipt) is not dict
                or receipt.get('path') != path):
            continue
        try:
            graph.text_receipt({'text': receipt.get('readback'), 'claim': receipt}, path.rsplit('/', 1)[1])
        except ValueError:
            return False
        return True
    return False


def followup(run, plan, value):
    if _output_citation(run, plan, value):
        return dict(suggestions=[], hidden=0)
    return hints(value, context=owner(run, plan))


def owner(run, plan):
    """No graph prompts, tool results, original documents or generated form labels."""
    items = []
    # Revision instructions are already shared with the author. Private gate
    # notes (including approvals and responses) stay out of source recognition.
    items.extend(e['note'] for e in run['events'] if e['event'] == 'revise' and e.get('note'))
    for key, state in run['states'].items():
        if state['status'] == 'completed' and engine.answer_gate(plan.nodes[key]):
            items.append(state['output'])
    items = [value for value in items if not _output_citation(run, plan, value)]
    previous = {e['origin'] for e in run['events'] if e['event'] == scope.EVENT}
    return [source_inputs(plan, run['inputs'], notes=items, recorded=previous), *items]


def is_repo(value):
    try:
        url = urlsplit(value)
        parts = url.path.strip('/').split('/')
        return (url.path.endswith('.git') or
                url.hostname in ('github.com', 'www.github.com', 'gitlab.com', 'bitbucket.org',
                                 'codeberg.org') and len(parts) >= 2)
    except ValueError:
        return False


def _without_locators(text):
    return _REMOTE.sub(' ', _PATH.sub(' ', _QUOTED.sub(' ', text)))


def _constraints(text):
    blocked, choices = [], []
    for match in _EXCLUSIONS.finditer(text):
        while match:
            item = match[1].rstrip('.')
            if item.lower() in _IGNORE:
                break
            if item not in blocked:
                blocked.append(item)
                if len(blocked) > 24:
                    return [], blocked
            match = _MORE.match(text, match.end())
    for match in _WANTED.finditer(text):
        item = (match[1] or match[2]).rstrip('.')
        if item.lower() not in _IGNORE and item not in blocked and item not in choices:
            choices.append(item)
            if len(choices) > 1:
                break
    return choices, blocked


def _branch(ref):
    if ref.startswith('refs/remotes/'):
        return ref.split('/', 3)[-1]
    return ref.removeprefix('refs/heads/')


def _ambiguous(text, choices, excluded):
    if len(choices) > 1 or re.search(r'\b(?:HEAD|dev|develop|main|master|trunk)[~^@]', text, re.I):
        return True
    alternative = r"""(?<![\w./-])([\w./-]{1,255})[\x60'"]?\s+(?:or|vs\.?)\s+[\x60'"]?([\w./-]+)"""
    for pair in re.finditer(alternative, text, re.I):
        left, right = (item.rstrip('.') for item in pair.groups())
        if left not in excluded and right not in excluded and (left in choices or right in choices):
            return True
    hashes = re.finditer(r'\b' + _COMMIT + r'(?:\s+is)?(?:\s*[:=]\s*|\s+)'
                         r'[\x60\x22\x27]?([a-f0-9]{4,64})\b', text, re.I)
    return any(len(m[1]) != 40 for m in hashes)


def _proposal(locator, choices, excluded):
    # A slash after /tree/ may be part of a ref or a file path. A URL also
    # cannot resolve a disagreement with the owner's separately stated branch.
    candidates = set(choices)
    if locator.lower().startswith(('https://', 'http://')):
        tail = re.search(r'/(tree|blob|commits?)/(.*)', urlsplit(locator).path)
        if tail:
            name = tail[2].rstrip('/')
            if tail[1] == 'commit' and not re.fullmatch('[0-9a-f]{40}', name):
                return ''
            if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}', name):
                return ''
            else:
                candidates.add(name)
    if len(candidates) != 1:
        return ''
    candidate = next(iter(candidates))
    if (_branch(candidate) in {_branch(b) for b in excluded}
            or any(part.upper() == 'HEAD' for part in candidate.split('/'))
            or candidate.startswith(('refs/pull/', 'refs/tags/')) or '..' in candidate):
        return ''
    return candidate


def kind_for(locator, repo=False):
    if locator.lower().startswith(('https://', 'http://')):
        return 'repo' if is_repo(locator) else 'url'
    name = locator.rsplit('/', 1)[-1].lower()
    if name.endswith('.pdf'):
        return 'pdf'
    if name.endswith(('.jpg', '.jpeg', '.png', '.webp', '.heic')):
        return 'image'
    if name.endswith('.git') or repo and ('.' not in name or name.endswith('.repo')):
        return 'repo'
    return 'file' if '.' in name else 'folder'


def hints(values, *, context=()):
    """Bound the scan and mark every guess as a proposal. Never resolve or stat."""
    current = '\n'.join(_strings(values))[:2_000_000]
    other = '\n'.join(_strings(context))[:2_000_000]
    text = (other + '\n' + current)
    rows = []
    seen = set()
    hidden = 0
    found = [(m.start(), m[2], m.end()) for m in _QUOTED.finditer(current)]
    ranges = {i for i, _, _ in found}
    found += [(m.start(), m[1], m.end()) for m in _PATH.finditer(current) if m.start() not in ranges]
    found += [(m.start(), m[0], m.end()) for m in _REMOTE.finditer(current)]
    if found:
        prose = _without_locators(text)
        choices, excluded = _constraints(prose)
        ambiguous = _ambiguous(prose, choices, excluded)
        repo = (_REPO.search(text) or any(is_repo(m[0]) for m in _REMOTE.finditer(text))
                or bool(choices and excluded) or any(x.startswith('refs/') for x in choices))
        depth = 'deep' if re.search(r'\bdeep(?:er)?\b', text, re.I) else 'light'
    end = 0
    for start, address, stop in sorted(found):
        if start < end:
            continue
        end = stop
        remote = address.lower().startswith(('https://', 'http://'))
        locator = address if start in ranges else address.rstrip('.,;:!)]}')
        if not remote:
            locator = locator.rstrip('/')
        if not locator or locator in seen:
            continue
        seen.add(locator)
        label = _LABEL.search(current[max(0, start-50):start])
        kind = kind_for(locator, repo)
        if label and not remote:
            word = label[1].lower()
            if word in ('directory', 'folder'):
                kind = 'folder'
            elif word != 'file':
                kind = 'repo'
            elif kind not in ('image', 'pdf'):
                kind = 'file'
        risk = ''
        try:
            privacy.screen(locator)
            if len(locator.encode()) > 1024 or not locator.isprintable():
                raise ValueError()
            if remote:
                parts = urlsplit(locator)
                if (parts.username is not None or parts.password is not None
                        or '?' in locator or '#' in locator):
                    raise ValueError()
            if kind == 'repo':
                privacy.screen([choices, excluded])
        except ValueError:
            hidden += 1
            continue
        if len(rows) >= _MAX:
            hidden += 1
            continue
        ref, omit = '', []
        if kind == 'repo':
            if len(excluded) > 24:
                # Never silently lose an exclusion to the source editor's maximum.
                hidden += 1
                continue
            omit = list(excluded)
            ref = '' if ambiguous else _proposal(locator, choices, omit)
            if not ref:
                risk = 'Confirm one exact branch or commit. No default branch will be used.'
            if re.search(r'\b(?:PRs?|pull requests?)\b', text, re.I):
                risk += ' Open pull requests require separate proof.'
        # Keep alternatives visible without treating any one of them as a selection.
        options = [] if kind != 'repo' or ref else [
            name for name in choices if _proposal(locator, [name], omit) == name and
            not re.fullmatch(r'[0-9a-f]{4,39}', name, re.I)]
        rows.append(dict(kind=kind, locator=locator, ref=ref, choices=options, excluded=omit, depth=depth,
                         risk=risk.strip(), origin=origin(locator)))
    return dict(suggestions=rows, hidden=hidden)


def origin(locator):
    return graph.digest(['source-address-v1', locator])


def scope_text(kind, ref='', excluded=()):
    if kind == 'repo':
        return ('Committed tree · ' + (ref or 'version unresolved') +
                (' · exclude ' + ', '.join(excluded) if excluded else ''))
    return dict(file='Selected text or archive', folder='Selected folder · supported text',
                url='Single public HTTPS document', image='Screenshot · recognized text only',
                pdf='PDF · extracted text only', text='Supplied excerpt · original unknown',
                search='Search lead only · no original')[kind]


def description(kind, locator, ref='', excluded=()):
    return dict(kind=kind, title=(locator if locator.startswith(('https://', 'http://'))
                                 else locator.rstrip('/').rsplit('/', 1)[-1])[:1024],
                origin=origin(locator), ref=ref, excluded=list(excluded), scope=scope_text(kind, ref, excluded))


def append(run, plan, target, row, stage, *, reset=False, explanation='', version='',
           omissions=(), passage=None, claim='', inspected=''):
    key = row['source']
    previous = scope.latest(run).get(key)
    require(not previous or target == previous['node'], 'Review the original destination.')
    require(len(scope.latest(run, target)) < 24 or previous, 'Review the 24 sources for this step first.')
    require(len([e for e in run['events'] if e['event'] == scope.EVENT]) < 192,
            'Evidence history is full. Preserve this run and start another.')
    record = {k:row[k] for k in ('source', 'kind', 'title', 'origin', 'scope', 'depth',
                                  'required', 'ref', 'excluded')}
    record.update(actor='local operator', prior=previous['binding'] if previous else '',
                  stage=stage, version=version, passage=passage, omissions=list(omissions),
                  explanation=explanation, claim=claim, invalidates=reset, inspected=inspected)
    privacy.screen(record)
    if previous:
        # A new inspection receipt or a private annotation alone does not
        # justify dispatching the same work or retiring an exact approval.
        fields = ('kind','scope','origin','stage','depth','required','version','passage','omissions','claim')
        require(any(previous[k] != record[k] for k in fields),
                'This step already has the same evidence. Its results and approvals are unchanged.')
    if reset:
        for name, old, fresh in engine._invalidate(run, target, plan.affected(target)):
            if old.get('feedback') and old['status'] in ('failed', 'ready'):
                # A failed correction is still owed. Replacing a source does not
                # retract the owner's instructions or reset the revision count.
                fresh['feedback'] = old['feedback']
                if 'reviewContext' in old:
                    fresh['reviewContext'] = old['reviewContext']
    engine._event(run, scope.EVENT, target, **record)
    current = run['events'][-1]
    current['binding'] = scope.commitment(run, current)
    scope.verify(run, plan)
    return current


def protect_exclusions(run, row):
    prior = {name for event in run['events'] if event['event'] == scope.EVENT and
             event['origin'] == row['origin'] for name in event['excluded']}
    require(prior <= set(row['excluded']), 'Keep the earlier exclusions for this source.')


def launch_requests(run):
    result = []
    for e in run['events'][1:]:
        if e['event'] != scope.EVENT or e['explanation'] != 'No source access granted.' or e['prior']:
            break
        result.append(dict(origin=e['origin'], target=e['node'], stage=e['stage']))
    return result


def reserve(run, plan, requests, *, known=None, after=''):
    """Owner chose a particular waiting step before submitting a form or launching."""
    require(type(requests) is list and 0 < len(requests) <= _MAX, 'Review the requested sources.')
    # For responses, use the exact current hints. Older mentions can otherwise
    # displace a new one or silently change its kind, ref or exclusions.
    if known is None:
        known = hints(owner(run, plan))['suggestions']
    if type(known) is not dict:
        known = {item['origin']: item for item in known}
    eligible = plan.affected(after) if after else set(plan.nodes)
    submitted = set()
    for item in requests:
        graph.shape(item, 'origin target stage', 'Source review')
        target = item['target']
        hint = known.get(item['origin'])
        require(target in eligible and plan.nodes[target]['kind'] == 'agent' and hint
                and not any(target.startswith(k + '/') for k in plan.dynamic)
                and run['states'][target]['status'] == 'ready'
                and item['stage'] in ('requested', 'declined', 'deferred'),
                'Choose an upcoming Agent and review this source again.')
        identity = (target, hint['origin'])
        prior = [r for r in scope.latest(run, target).values() if r['origin'] == hint['origin']]
        require(identity not in submitted and (not prior or (
            after and len(prior) == 1 and prior[0]['stage'] in ('requested', 'deferred', 'declined')
            and (prior[0]['kind'] != 'repo' or hint['kind'] == 'repo')
            and (not prior[0]['ref'] or prior[0]['ref'] == hint['ref']))),
            'The step already has this source. Review it under Evidence.')
        submitted.add(identity)
        protect_exclusions(run, hint)
        row = description(hint['kind'], hint['locator'], hint['ref'], hint['excluded'])
        # Preview and confirmation reconstruct the same revision independently.
        # An occurrence-stable source label keeps the large-request ticket identical.
        label = graph.digest(['request-v1', run['id'], len(run['events']), target, hint['origin']])[:12]
        row.update(required=True, depth=hint['depth'], source=prior[0]['source'] if prior else 'E-' + label)
        append(run, plan, target, row, item['stage'], explanation='No source access granted.')
    if run['status'] not in ('running', 'paused'):
        run['status'] = engine._status(run)
