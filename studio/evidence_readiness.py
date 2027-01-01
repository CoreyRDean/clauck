"""Local advice for validated Studio graphs. Never authorizes or runs any work.

A reader can retrieve excerpts when originals are selected. A worker can be
granted window tools. Neither status proves a target was selected or used.
Only explicit requests and structural constraints produce gaps. Prompt cues
are advisory. Never return operator text, target values or parser errors.
"""
import re

import engine
import graph
import intake
from result_routes import routes as _routes
import public_research


_LOCAL = {'file', 'folder', 'repo'}
_KINDS = _LOCAL | {'search', 'pdf', 'image', 'url'}
_CONTENT = {'read_source', 'search_sources'}
_WEB = re.compile(r'\b(?:web search(?:es)?|search (?:the )?(?:internet|web|online)|web research|online research|look up online|search_web)\b', re.I)
_ORIGINAL = re.compile(r'\b(?:read_source|search_sources|(?:read|inspect|open|search|audit|review) (?:the |all |each |every |selected |source |original |complete |local )*(?:files?|folders?|originals|original(?=\s*(?:$|[.!?,:;]))|documents?|sources?|repo(?:sitory)?|codebase|references?))\b', re.I)
_RESEARCH = re.compile(r'\b(?:research(?!\s+(?:notes?|summar(?:y|ies)|papers?|reports?|briefs?|findings|questions?|drafts?|plan|ideas?|topics?|materials?|results?)\b)|investigate|fact.check|verify (?:claims|sources)|cite (?:your )?sources)\b', re.I)
_DEEP = re.compile(r'\b(?:deep(?:er|ly)?|thorough(?:ly)?|comprehensive|exhaustive|in full|every file|all files|entire repo(?:sitory)?)\b', re.I)
_RESTRICT = re.compile(r"\b(?:no|never(?: use)?|without|don['’]t(?: use)?|do not(?: use)?) (?:any |the |external |outside )?(?:tools?|research|web|search|internet)\b", re.I)
_FIXED = re.compile(r'''(?:\b(?:fixed|preset|hard[- ]?coded|predefined) (?:search )?quer(?:y|ies)\b|\b(?:search(?: the web)? for|query\s*[:=]|search_web\s*\()\s*["'“])''', re.I)


# Local advice only. A writing assignment about research is not a request to
# collect material. Deliberate private or supplied-only work must stay possible.
_SUPPLIED = re.compile(
    r'\b(?:private|confidential|offline|(?:local|internal|supplied|provided|attached|upstream)[ -]only|'
    r'only (?:use |consult |rely on )?(?:the )?(?:supplied|given|provided|attached|existing|local|upstream)|'
    r'(?:do not|never|don.t) (?:find|collect|gather|seek|look up|research)|'
    r'(?:supplied|provided|attached|upstream) [\w -]{0,36} only|'
    r'(?:no|without|avoid|never|do not|don.t) (?:use |search |access )?(?:any |the )?'
    r'(?:external|public|outside|online|web|internet|search|tools?))\b', re.I)
_SEEK = re.compile(
    r'\b(?:(?:find|seek|identify|gather|locate|discover|collect|source|obtain|consult|inspect|'
    r'search for|look up|investigate|retrieve|cite|verify|research|survey) '
    r'[^.!?\n]{0,80}?\b(?:studies|publications?|papers?|literature|datasets?|data sets?|'
    r'(?:peer[- ]reviewed|scholarly|academic|published) (?:articles?|sources?|research)|'
    r'(?:public|academic|scholarly|scientific|credible|independent|external|primary|online|official) '
    r'(?:sources?|references?|data|evidence)|counterevidence)|'
    r'(?:conduct|perform|do|carry out) (?:independent |external |public |academic |deep )?research|'
    r'(?:academic|scholarly|scientific|industry|research|counterevidence|primary evidence|data) scout|'
    r'(?:deep |general )?research specialist|literature search)\b', re.I)


_DIRECT_WEB = re.compile(r'\b(?:search (?:the )?(?:internet|web|online)|search_web|look up online)\b', re.I)
_PRIMARY = re.compile(r'\b(?:read|open|inspect|check|verify|review) (?:the |each |full |actual |an? )*'
                      r'(?:original|primary) (?:papers?|studies|publications?|sources?|documents?|reports?)\b', re.I)


def supplied_only(prompt):
    task = re.sub(r'\b(?:omit|exclude|(?:never|do not) (?:include|send|share|use)) '
                  r'(?:any )?private\b', '', prompt, flags=re.I)
    if _DIRECT_WEB.search(task):
        task = re.sub(r'\b[\w-]*(?:memos?|notes?|files?|documents?|attachments?|inputs?) '
                      r'(?:stays?|remains?) (?:private|confidential)\b', '', task, flags=re.I)
    return bool(_SUPPLIED.search(task))


def research_request(prompt, criteria, label=''):
    """First strong cue and the matching review index, without copying task text."""
    if supplied_only(prompt):
        return None
    for index, text in enumerate([prompt, *criteria, label]):
        if not supplied_only(text) and (_WEB.search(text) or _SEEK.search(text) or _PRIMARY.search(text)):
            return index - 1 if 0 < index <= len(criteria) else -1
    return None


def _text_slot(schema, fields):
    """Can the selected output carry new text? A fixed choice is not a passage."""
    for name in fields:
        schema = schema.get('properties', {}).get(name, {})
    if schema.get('type') == 'array':
        return schema.get('maxItems', 1) > 0 and _text_slot(schema['items'], ())
    if schema.get('type') == 'object':
        return any(_text_slot(child, ()) for child in schema['properties'].values())
    return (schema.get('type') == 'string' and 'const' not in schema and 'enum' not in schema
            and schema.get('maxLength', 1) > 0)


def _carriers(plan, parents, conditional, blocked, needs, target):
    """Trace possible text to an Agent's inputs, not to its execution dependencies.

    Carry field projections backwards through collect and pins. Only the
    artifact passes a Review. An Agent may always omit or rewrite evidence.
    Limit the work on branching graphs with many nested field projections.
    """
    from collections import deque
    queue = deque((src, port, (), target in conditional, False)
                  for src, port, _ in plan.edges[target] if src in parents[target])
    found, seen, limited = {}, set(), False
    incompatible = {(flag, not choice) for flag, choice in needs[target]}
    # A shorter, unconditional connection is preferable to a possible relay.
    while queue:
        key, inlet, fields, optional, relay = queue.popleft()
        if key in blocked or not needs[key].isdisjoint(incompatible):
            continue
        optional |= key in conditional
        mark = key, fields, optional, relay
        if mark in seen:
            continue
        seen.add(mark)
        if len(seen) > 2048:
            limited = True
            break
        node = plan.nodes[key]
        kind, config = node['kind'], node['config']
        if node['out'] in ('boolean', 'number'):
            continue
        wires = [(s, p) for s, p, _ in plan.edges[key] if s in parents[key]]
        if kind == 'agent':
            schema = config.get('contract', {}).get('schema')
            if schema and not _text_slot(schema, fields):
                continue
            if not schema and fields and (len(fields) > 1 or fields[0] not in config['fields']):
                continue
            hit = optional, relay, inlet
            if key not in found or hit < found[key]:
                found[key] = hit
            fields, relay = (), True
        elif kind == 'review':
            wires = [(s, p) for s, p in wires if s == plan.targets[key]]
        elif kind == 'human' and 'form' in config:
            continue
        elif kind == 'check' and config['op'] == 'schema':
            if not _text_slot(graph.loads(config['arg'])['schema'], fields):
                continue
        elif kind == 'check' and config['op'] in graph.PAIR_RULES:
            wires = wires[:1]
        elif key in plan.until:
            wires = [(s, p) for s, p in wires if p != 'entry']
            optional |= len(wires) > 1
        elif key in plan.aggregates or (kind == 'script' and config['op'] == 'collect'):
            if fields:
                wires = [(s, p) for s, p in wires if p == fields[0]]
                fields = fields[1:]
        elif kind == 'script' and config['op'] == 'field':
            fields = (config['arg'],) + fields
        elif kind == 'script' and config['op'] == 'fixture':
            continue
        elif kind in ('dynamic', 'api', 'program') or (kind == 'script' and config['op'] in
                                                       ('program', 'bundle', 'documents', 'dependencies')):
            limited = True
            continue
        elif kind == 'script' and config['op'] == 'template':
            used = set(re.findall(r'\{([\w-]+)\}', config['arg']))
            wires = [(s, p) for s, p in wires if p in used]
        for source, _ in wires:
            queue.append((source, inlet, fields, optional, relay))
    return found, limited


def _original_mode(access):
    if access is None:
        return 'default'
    tools = access['tools']
    if 'read_source' in tools:
        return 'read' if 'list_sources' in tools or 'search_sources' in tools else 'id'
    if 'search_sources' in tools:
        return 'search'
    return 'list' if 'list_sources' in tools else 'none'


# A criterion can ask for evidence even if the writer uses an earlier reader.
# Naming a tool in a proposed task is still a hint, never a permission.
_EXPECT_FILES = re.compile(r'\b(?:originals|original (?:files?|documents?|sources?)|source documents?)\b', re.I)
_NO_READ = re.compile(r"\b(?:no|never|without|don['’]t|do not|avoid) (?:read_source|"
                      r"(?:(?:read|open|inspect|consult|use)(?:ing)? )?(?:the |any |local |original )*"
                      r"(?:files?|documents?|originals?))\b", re.I)
_READ_HERE = re.compile(r'\b(?:read_source|(?:read|open|inspect) (?:the |all |each |every |selected |original |local )*'
                        r'(?:files?|documents?|originals?))\b', re.I)


def scenario_resources(plan, steps, collections):
    """Trace the ports selected by this simulation, including decisions inside pins.

    No prompts, samples, instruction identities or permission records leave this
    calculation. A route shows possible text flow, never the contents of a reply.
    """
    live = {s['id']: s for s in steps if s['status'] in ('run', 'resume')}
    blocked = plan.nodes.keys() - live.keys()
    parents = {key: {src for src, port, _ in plan.edges[key] if port in row['ports']}
               for key, row in live.items()}
    # Conditions are settled for these vertices. Do not merge distinct passes
    # of a repeat or infer a route from other possible executions.
    needs = dict.fromkeys(live, frozenset())
    defaults = engine.work_agents(plan)
    linked = not plan.dynamic and '' in collections.values()
    access = {k: plan.nodes[k]['config'].get('access') for k in live if live[k]['kind'] == 'agent'}
    modes = {k: _original_mode(a) for k, a in access.items()}
    private = {k for k in access if supplied_only(plan.nodes[k]['config']['prompt'])}
    failed = {s['id'] for s in steps if s['status'] == 'failed'}
    criteria = {}
    for key, target in plan.targets.items():
        if plan.nodes[key]['kind'] == 'review' and (key in live or key in failed):
            criteria.setdefault(target, []).extend(plan.nodes[key]['config']['criteria'])
    for key, config in access.items():
        step = live[key]
        task = plan.nodes[key]['config']['prompt']
        checks = criteria.get(key, [])
        request = _NO_READ.sub(' ', task)
        text = _RESTRICT.sub(' ', request) + '\n' + _NO_READ.sub(' ', ' '.join(checks))
        supplied = key in private
        research = research_request(task, checks, step['label']) is not None
        local = _ORIGINAL.search(text) or _PRIMARY.search(text) or _EXPECT_FILES.search(text)
        web = _WEB.search(text) and not supplied
        mode = modes[key]
        pins = (config or {}).get('instructions', [])
        connected = sum(len(m['tools']) for m in (config or {}).get('mcp', []))
        issues = []
        row = step['resources'] = dict(web=key in defaults, guidance=len(pins), connected=connected,
                                      originals=mode if linked else 'unlinked', passage=None, lead=None,
                                      issues=issues, limited=False)
        if mode not in ('default', 'none') and not linked:
            issues.append('inventory')
        if supplied and key in defaults:
            issues.append('private')
        if not (local or web or research):
            continue

        sources, row['limited'] = _carriers(plan, parents, set(), blocked, needs, key)
        # Show one example per capability. Prefer a complete read over an
        # excerpt, then a direct input over text relayed through another Agent.
        ranks = {'read': 0, 'default': 0, 'id': 1, 'search': 2}
        def example(candidates, original):
            if not candidates:
                return None
            source = min(candidates, key=lambda k: (ranks[modes[k]] if original else 0,
                                                    sources[k][1], k))
            _, relay, port = sources[source]
            return dict(source=source, port=port, mode=modes[source] if original else 'web', relay=relay)
        if linked and (local or research):
            row['passage'] = example([s for s in sources if modes.get(s) in ranks], True)
        if not supplied and (web or research):
            row['lead'] = example((sources.keys() & defaults) - private, False)
        if local:
            direct = _READ_HERE.search(request)
            route = row['passage']
            best = mode if linked else 'none'
            if not direct and route and ranks[route['mode']] < ranks.get(best, 3):
                best = route['mode']
            if best == 'id':
                issues.append('lookup')
            elif best == 'search':
                issues.append('excerpts')
            elif best not in ranks and 'inventory' not in issues:
                issues.append('read_here' if direct else 'originals')
        if web and key not in defaults:
            if _DIRECT_WEB.search(task):
                issues.append('web_here')
            elif not row['lead']:
                issues.append('web')
        if (research and not local and not web and key not in defaults and not row['lead']
                and not row['passage'] and not (linked and mode in ranks)):
            issues.append('research')


def _passages(plan, parents, conditional, blocked, needs):
    """Report only existing graph IDs and capability metadata, never local values.

    Group repeated passes for the single resource row an editor can change.
    Each displayed example names a specific expanded producer and input.
    """
    rows, origins = {}, {}
    for key, node in plan.nodes.items():
        if node['kind'] != 'agent':
            continue
        name = re.sub(r':\d+/', '/', key)
        row = rows.setdefault(name, dict(skipped=True, limited=False, routes=[], more=0))
        if key in blocked:
            continue
        row['skipped'] = False
        sources, limited = _carriers(plan, parents, conditional, blocked, needs, key)
        origins[key] = sources
        row['limited'] |= limited
        for source, (optional, relay, port) in sources.items():
            mode = _original_mode(plan.nodes[source]['config'].get('access'))
            if mode in ('list', 'none'):
                continue
            row['routes'].append(dict(source=source, port=port, mode=mode, conditional=optional,
                                      relay=relay, target=key, direct=any(
                                          s == source and p == port for s, p, _ in plan.edges[key])))
    for row in rows.values():
        row['routes'].sort(key=lambda r: (r['conditional'], r['mode'] == 'search', r['relay'], r['source']))
        row['more'] = max(0, len(row['routes']) - 3)
        del row['routes'][3:]
    return rows, origins


def passage_routes(plan):
    if plan.dynamic or '' not in intake.collection_inputs(plan).values():
        return {}
    return _passages(plan, *_routes(plan, {}))[0]


def inspect(g, *, inputs=None, grants=None, policy=None, reference=False, budget=None, requests=None, terms=None,
            research=None):
    """Read a graph and optional run settings. No IO. None grants means design."""
    findings = []
    result = dict(findings=findings, missingResearch=[], researchNeeds={}, readers=[], workers=[], selectable=[], conditional=[], blocked=[])

    def add(code, level, key, message, fix):
        findings.append(dict(code=code, level=level, node=key, message=message, fix=fix))

    try:
        graph.validate(g)
        plan = engine._Plan(g)
        collections = intake.collection_inputs(plan)
        parents, conditional, blocked, needs = _routes(plan, inputs or {})
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        add('graph', 'warning', '', 'Evidence routes could not be checked.',
            'Validate the graph and its pinned Cycles first.')
        return result

    design = grants is None
    selectable = {k for k, pin in collections.items() if not pin and not plan.dynamic}
    workers = engine.work_agents(plan)
    models = {k for k, n in plan.nodes.items() if engine.uses_model(n)}
    agents = {k for k, n in plan.nodes.items() if n['kind'] == 'agent'}
    explicit = {k: plan.nodes[k]['config']['access'] for k in agents
                if 'access' in plan.nodes[k]['config']}
    readers = {k for k in models if engine.allows_references(plan.nodes[k])
               and (k not in explicit or _CONTENT.intersection(explicit[k]['tools']))}
    result.update(readers=sorted(readers), workers=sorted(workers), selectable=sorted(selectable),
                  conditional=sorted(conditional & models), blocked=sorted(blocked & models))
    result['passages'], origins = _passages(plan, parents, conditional, blocked, needs)
    policy = policy or {}
    # A checkbox alone is never a runnable query. Older callers inspecting
    # routes without a term count can describe potential access only.
    web = workers if (policy.get('web') and terms != 0) or (design and not policy) else set()
    if research:
        selected = set(research['agents'])
        web = {key for key in workers if public_research.path(key) in selected} if policy.get('web') else set()
    originals = readers if selectable and (reference or design) else set()
    requested = [r for r in requests or () if isinstance(r, dict)]
    kinds = {r.get('kind') for r in requested if isinstance(r.get('kind'), str)}
    deep = any(r.get('depth') == 'deep' for r in requested)
    if kinds - _KINDS or len(requested) != len(requests or ()) or any(type(r.get('kind')) is not str for r in requested):
        add('unknown_source', 'warning', '', 'A source type could not be checked.',
            'Review the source type and how the content will enter the graph.')

    def route(keys, issue, fix):
        live = keys - blocked
        if keys and not live:
            add('route_blocked', 'gap', min(keys), issue, fix)
        elif live and live <= conditional:
            add('route_conditional', 'warning', min(live), 'All eligible steps depend on a condition.',
                'Check the branch choice or add an evidence path on the other branch.')

    # These launch constraints apply even if the scoped Agent would skip.
    scoped = sorted(k for k, access in explicit.items() if access['tools'])
    local = bool(kinds & _LOCAL)
    if local or scoped or reference:
        if not selectable:
            add('no_selection', 'gap', scoped[0] if scoped else '',
                'Dynamic Cycles cannot link originals.' if plan.dynamic else
                'There is no unpinned document input for Local references.',
                'Use a fixed Cycle with an object input wired directly to a Sources check with an empty inventory pin.')
        elif not reference and not design:
            add('select_originals', 'gap', scoped[0] if scoped else '',
                'No originals are selected. Working files belong to this run and cannot open local paths.',
                'Choose Local references on the document input, select the intended originals and review access.')
        if not readers:
            add('no_reader', 'gap' if local else 'warning', scoped[0] if scoped else '',
                'No model step can retrieve passages from originals.',
                'Give the intended Agent read_source or search_sources. Listing names alone supplies no text.')
        elif local or reference:
            route(readers, 'The selected branch skips every original reader.',
                  'Check the Boolean input or connect a reader on the active branch.')
        if reference and local:
            add('verify_selection', 'info', '', 'Selection alone does not verify the requested items.',
                'Compare the selected files and exclusions with the request. Check the resulting citations.')

    if 'search' in kinds:
        if not web:
            add('no_search', 'gap', '', ('No public searches are approved.' if policy.get('web') else 'Public search is off.') if workers else
                'No Agent can use the window’s public search tool.',
                'Review public search for this run. Use only public terms.' if workers else
                'Choose an Agent that can use run tools and review public search before starting.')
        else:
            route(web, 'The chosen branch skips every public search Agent.',
                  'Check the Boolean input or connect a search Agent on the active branch.')
    if 'url' in kinds:
        add('exact_url', 'warning', '', 'Public search cannot guarantee retrieval of an exact page.',
            'Review the exact public HTTPS page in Evidence, or supply the page text and its version.')
    if 'repo' in kinds:
        add('repository', 'warning', '', 'Search hits and working files do not establish repository coverage.',
            'Choose Local Git checkout in Evidence. Confirm the exact ref and exclusions. A folder alone cannot prove the revision.')
    if kinds & {'image', 'pdf'}:
        add('binary', 'warning', '', 'Local references can read supported text files. PDFs and screenshots need a separate check.',
            'In Evidence, select PDF or Screenshot. Compare the extracted text with the page or image. Report any omissions.')

    relevant = bool(requested or scoped or reference)
    for key in sorted(agents):
        config = plan.nodes[key]['config']
        prompt = config['prompt']
        checks = [c for k, target in plan.targets.items()
                  if target == key and plan.nodes[k]['kind'] == 'review' and k not in blocked
                  for c in plan.nodes[k]['config']['criteria']]
        criteria = ' '.join(checks)
        seek = research_request(prompt, checks, plan.nodes[key]['label']) is not None
        text = _RESTRICT.sub(' ', prompt) + '\n' + criteria
        wants_web = bool(_WEB.search(text))
        wants_local = bool(_ORIGINAL.search(text) or _PRIMARY.search(text))
        fixed = bool(_FIXED.search(text)) or any(
            src in parents[key] and port.lower() in ('query', 'queries', 'search', 'terms')
            and plan.nodes[src]['kind'] == 'script' and plan.nodes[src]['config']['op'] == 'template'
            and not parents[src] for src, port, _ in plan.edges[key])
        # Interpreting supplied research is not a request to collect it. Keep
        # direct web/file requests and independently worded review criteria.
        generic = any(_RESEARCH.search(_RESTRICT.sub(' ', s)) and not supplied_only(s)
                      for s in [prompt, *checks])
        needs_tools = seek or wants_web or wants_local or fixed or generic
        if not needs_tools and not (_RESTRICT.search(prompt) and (requested or reference)):
            continue
        relevant = True
        if key in blocked:
            add('skipped', 'info', key, 'This research step is skipped for the current route.',
                'Check its incoming conditions if the result needs this step.')
            continue
        path = {key, *origins[key]}
        sources = path & (web | originals)
        if seek and not design:
            # Explicit actions need the tool on this step. Evidence requirements
            # may also be met by passages or leads from a connected step.
            no_web = wants_web and (key not in web if _DIRECT_WEB.search(prompt) else not path & web)
            no_original = wants_local and not path & originals
            if not sources or no_web or no_original:
                result['missingResearch'].append(key)
                result['researchNeeds'][key] = ('both' if no_web and no_original else 'web' if no_web
                                                else 'original' if no_original else 'either')
        if needs_tools and not sources and key in explicit and key not in workers and not explicit[key]['tools'] and not explicit[key].get('mcp'):
            add('empty_access', 'warning', key, 'Explicit access selects no source tools and replaces window defaults.',
                'Review Agent access, select a reader or connect evidence from an earlier step.')
        if _RESTRICT.search(prompt) and (sources or criteria or requested):
            add('restricted', 'warning', key, 'The instructions may restrict research that the run or review expects.',
                'Align the instructions and criteria with the permitted sources.')
        if fixed:
            add('fixed_query', 'warning', key, 'The instructions may prescribe a fixed search query.',
                'Allow follow-up queries based on missing evidence. Keep private inputs out of public searches.')
        if wants_web and not path & web:
            add('web_path', 'warning', key, 'This step asks for web evidence without an upstream public search path.',
                'Connect an eligible search Agent before this step or supply verified material as input.')
        if wants_local and not path & originals:
            add('reader_path', 'warning', key, 'This step may need originals but has no upstream passage reader.',
                'Connect an original reader and choose Local references, or supply the full text as input.')
        if not sources and not (wants_web or wants_local) and (seek or fixed or generic):
            add('research_path', 'warning', key, 'Research is requested but no built-in evidence path reaches this step.',
                'Check the supplied evidence or connect an original reader. Working files use only the run folder.')
        if sources and all(s in conditional or (s != key and origins[key][s][0]) for s in sources):
            add('conditional_evidence', 'warning', key, 'Evidence may be skipped by an earlier condition.',
                'Check the branch that supplies evidence before relying on this result.')
        deep |= bool(_DEEP.search(text))

    # A model still needs permission and enough attempts when no source
    # was requested. Do not count skipped calls as a setup barrier.
    if models - blocked and (relevant or (not design and budget and not budget.get('used'))):
        if not design and 'inference' not in grants:
            add('inference', 'gap', '', 'The run lacks permission for model steps.',
                'Review model access or use a workflow without model steps.')
        if budget and type(budget.get('maximum')) is int and type(budget.get('used')) is int:
            left = budget['maximum'] - budget['used']
            turns = sum(len(plan.nodes[k]['config']['criteria']) if plan.nodes[k]['kind'] == 'review' else 1
                        for k in models - blocked)
            if turns and left <= 0:
                add('exhausted', 'gap', '', 'No model attempts remain for further research.',
                    'Review the model attempt limit before asking for another step.')
            elif turns and turns > left and not budget['used']:
                add('attempts', 'warning', '', 'The attempt limit may stop the run before all reviews finish.',
                    'Compare the limit with the active steps and each review criterion.')
        if deep:
            if not (originals - blocked):
                add('depth', 'warning', '', 'Search results or summaries alone may not support an in-depth review.',
                    'Supply primary evidence and require citations, coverage and unresolved gaps.')
            elif not any(k not in explicit or 'read_source' in explicit[k]['tools'] for k in originals - blocked):
                add('depth', 'warning', '', 'Only excerpts are available for this in-depth review.',
                    'Allow read_source on the intended Agent or supply full text.')
            if (workers - blocked) & (web | originals) and policy and (
                    policy.get('calls', 12) < 2 or policy.get('kib', 32) < 8):
                add('tool_budget', 'warning', '', 'A small per-attempt tool allowance may limit follow-up reads.',
                    'Review the shared tool call and reply size limits or narrow the scope.')
    return result
