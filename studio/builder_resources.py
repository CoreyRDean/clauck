"""Static capability hints and review-only Builder suggestions. No catalog or run IO."""
import re

import engine
import evidence_readiness
import graph
import intake
import script_readiness


_GUIDE = ('Design only. Actual inputs, budgets, availability, approvals and use are unknown. '
          'Retained settings and catalog details are hidden. Defaults can use selected originals, working files '
          'and approved public search terms at run time. Explicit access replaces defaults. '
          'Skills and instructions only guide. Original tools list_sources, search_sources and read_source '
          'need Local references. Paths and search hits are not reads. Trace upstream evidence through active '
          'wires. Count one attempt per Agent and review criterion, separate from tool calls. '
          'Never set access. Optionally add resourceSuggestions to the graph JSON only, a list of '
          '{node:Agent ID,kind:"tool"|"skill"|"instruction",name:short name,reason:why needed,data:data scope}. '
          'These need local review. No paths, catalog IDs, credentials or actual data.')
_TOPIC = re.compile(r'\b(?:agents?|research|tools?|skills?|permissions?|access|readers?|sources?|'
                    r'originals?|repository|repo|web search|evidence|investigate|public|private|folders?|pdfs?|screenshots?|urls?)\b', re.I)
_ORIGINAL = re.compile(r'\b(?:originals|original(?=\s*(?:$|[.!?,:;]))|original (?:documents?|files?|sources?|references?)|source (?:documents?|files?|reader)|'
                       r'read_source|search_sources|read (?:all |the |each |every )?(?:files?|documents?))\b', re.I)
_RESTRICT = re.compile(r"\b(?:no|without|never use|do not use|don['’]t use) (?:any |external )?"
                       r"(?:tools?|source tools?|source readers?|read_source|search_sources)\b", re.I)
_PRIVATE = re.compile(r"\b(?:private|confidential|local only|no (?:web|public|outside)|do not search the web)\b", re.I)
_INVESTIGATE = re.compile(r'\b(?:independent research|deep(?:er)? research|investigate|search the web|'
                          r'research (?:the|each|all|current|competing|public)|verify (?:claims|sources))\b', re.I)
_CONTENT = {'read_source', 'search_sources'}
_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,63}')
BRANCH = ('A port named only-true or only-false does not gate a step. Set when to the intended condition '
           'on a Boolean wire, or rename the port if it is ordinary data. Preserve other inputs.')


def scoped(g):
    # Do not regain defaults when editing a child of a scoped graph, including
    # a disabled Repeat that the proposal may re-enable.
    return any('access' in n['config'] for n in g['nodes']) or any(scoped(c) for c in g['packages'].values())


def configured(config):
    if 'access' not in config:
        return 'default'
    access = config['access']
    pins = access['instructions']
    guides = sum(p['id'] == 'user/AGENTS.md' for p in pins)
    if not pins and not access.get('mcp') and not access['tools']:
        return 'empty'
    return dict(mode='runTools' if graph.run_tools(access) else 'explicit', tools=access['tools'], skills=len(pins) - guides, instructions=guides,
                connectedTools=sum(len(s['tools']) for s in access.get('mcp', [])))


def context(g, request, nested):
    """Only selected-scope metadata. Never read hidden task text or enumerate other packages."""
    agents = {n['id']: configured(n['config']) for n in g['nodes'] if n['kind'] == 'agent'}
    if not agents and not _TOPIC.search(request):
        return None
    reviews = {n['id']: dict(target=n['config']['target'], criteria=len(n['config']['criteria']))
               for n in g['nodes'] if n['kind'] == 'review'}
    # A nested instance does not know the parent's run input choices.
    documents = 'parent unknown'
    if not nested:
        plan = engine._Plan(g)
        try:
            documents = [] if plan.dynamic else sorted(k for k, pin in intake.collection_inputs(plan).items() if not pin)
        except ValueError:
            documents = 'conflicting inventories'
    guide = _GUIDE
    if any(isinstance(v, dict) and v['mode']=='runTools' for v in agents.values()):
        guide += ' runTools includes separately approved working files and web search.'
    return dict(configuredAgents=agents, reviews=reviews, possibleDocumentInputs=documents, guide=guide)


def suggestions(raw, agents, question):
    """Bind to node objects before reserved-ID normalization. Never copy into config."""
    graph.require(type(raw) is list and len(raw) <= 256 and not (question and raw),
                  'Use a list of resource suggestions only for a proposal.')
    seen, result = set(), []
    for row in raw:
        graph.shape(row, 'node kind name reason data', 'Resource suggestion')
        graph.require(all(graph.string(v) and v.strip() == v and len(v) <= 512
                          and v.isprintable() for v in row.values())
                      and row['kind'] in ('tool', 'skill', 'instruction')
                      and _NAME.fullmatch(row['name']) and row['node'] in agents,
                      'Choose an Agent in this proposal, a short resource name, a reason and a data scope.')
        ident = row['node'], row['kind'], row['name'].casefold()
        graph.require(ident not in seen, 'Remove duplicate resource suggestions.')
        seen.add(ident)
        result.append(dict(row, node=agents[row['node']]['id']))
    return result


def misleading(g):
    return [e for e in g['edges'] if e['type'] == 'boolean' and e['port'] in ('only-true','only-false')
            and e['when'] != e['port']]


def changed_branch(before, draft):
    original = misleading(before)
    return next((e['to'] for e in misleading(draft) if e not in original), None)


def _reviewer(g, key):
    for n in g['nodes']:
        if n['kind'] == 'review' and n['config']['target'] == key:
            for index, text in enumerate(n['config']['criteria']):
                if _ORIGINAL.search(text):
                    return n['id'], index
    return None


def _wires(g, key):
    return sorted(graph.encode(e) for e in g['edges'] if e['to'] == key)


def report(result, before, draft, path):
    """Local review after assembly. IDs in repeated Cycles refer to their definition."""
    prefix = '/'.join(path) + '/' if path else ''
    rows = result.get('resourceSuggestions', [])
    for row in rows:
        row['node'] = prefix + row['node']
    findings = []

    def add(key, code, message, fix, level='warning', review=None):
        which = dict(review=prefix + review[0], criterion=review[1]) if review else {}
        findings.append(dict(node=prefix + key, code=code, level=level, message=message, fix=fix, **which))

    prior = {n['id']: n for n in before['nodes'] if n['kind'] == 'agent'}
    current = {n['id']: n for n in draft['nodes'] if n['kind'] == 'agent'}
    programs = any(n['kind'] == 'program' for n in draft['nodes'])
    if current or programs:
        plan = engine._Plan(result['graph'])
    if programs:
        # Match each expanded occurrence to its definition. One mandatory
        # occurrence is enough to prevent this assembled plan from starting.
        issues = {}
        for row in script_readiness.destinations(plan):
            key = re.sub(r':\d+/', '/', row['node'])
            if key.startswith(prefix) and '/' not in key[len(prefix):]:
                if row['blocked'] or key not in issues:
                    issues[key] = row
        for key, issue in issues.items():
            add(key[len(prefix):], issue['code'], issue['message'], issue['fix'],
                'blocked' if issue['blocked'] else 'warning')
    for edge in misleading(draft):
        add(edge['to'], 'branch_port', 'The Boolean port name does not match the condition that controls this step.', BRANCH)
    for key in sorted(prior.keys() - current.keys()):
        add(key, 'removed_agent', 'This earlier Agent is absent. Its access does not follow a replacement ID.',
            'Compare recipients and review the replacement independently.')
    if current:
        try:
            possible = not plan.dynamic and '' in intake.collection_inputs(plan).values()
        except ValueError:
            possible = False
    for key, node in current.items():
        config = node['config']
        access = config.get('access')
        prompt = config['prompt']
        if key in prior and (config != prior[key]['config'] or _wires(before, key) != _wires(draft, key)):
            add(key, 'changed_task', 'The task or its inputs changed. This Agent still uses ' +
                ('the same explicit selection.' if access is not None else 'run defaults.'),
                'Compare the old and new task and recipients. Review access for the new purpose before starting.')
        elif key not in prior and access is not None:
            add(key, 'new_agent', 'This new Agent has a task prompt. Check its tools and extra guidance separately.',
                'Review its task and select only the resources it needs, or keep it tool-free.', 'info')
        pending = [r for r in rows if r['node'] == prefix + key and r['kind'] == 'tool']
        if access is not None and any(
                r['name'] not in access['tools'] and not (
                    graph.run_tools(access) and r['name'] in ('search_web','list_files','read_file','write_file','search_files'))
                for r in pending):
            add(key, 'proposed_tool', 'A suggested tool is outside the current selection. Nothing has been granted.',
                'Check the data scope and task. Resolve the request locally or use approved input instead.')
        if access and access['instructions']:
            add(key, 'unverified_guidance', 'Pinned guidance may be unavailable or out of date.',
                'Check the local catalog and review the pinned version. Guidance grants no tools.', 'info')
        if access and access['tools'] and not possible:
            add(key, 'no_input', 'The selected original tools need an unpinned document input in a fixed workflow.',
                'Connect an object input to a Sources check with an empty inventory pin, or review access.', 'gap')
        if access and access['tools'] == ['read_source'] and possible:
            add(key, 'source_ids', 'Read files needs an exact ID. The reference index gives a count only.',
                'Check for IDs in the inputs or add List files or Search text to find them.', 'info')
        checks = [(n['id'], i, c) for n in draft['nodes']
                  if n['kind'] == 'review' and n['config']['target'] == key
                  for i, c in enumerate(n['config']['criteria'])]
        requested = evidence_readiness.research_request(prompt, [r[2] for r in checks], node['label'])
        limited = evidence_readiness.supplied_only(prompt)
        if limited:
            if access is not None or not _PRIVATE.search(prompt):
                add(key, 'supplied_only', 'The task may limit evidence to supplied material.',
                    'Keep private material local. Check that the inputs meet the review criteria.', 'info')
        elif requested is not None:
            add(key, 'research_setup', 'This step may need to find evidence. ' + (
                'It inherits run tools. Approve a public topic or exact searches in Run.' if graph.run_tools(access) else
                'Its explicit selection replaces run tools, including Exa. Check any connected tools separately.'),
                ('Check supplied passages or select originals in Run.' if possible else
                 'No Local references input. Supply passages or add an input and a Sources check.') +
                ' Search results are leads. Open decisive sources separately.',
                review=checks[requested][:2] if requested >= 0 else None)
        review = _reviewer(draft, key)
        if review or _ORIGINAL.search(prompt):
            if not possible:
                add(key, 'original_input', 'This task or review mentions originals. Local references cannot be selected here.',
                    'Confirm that supplied evidence suffices, or add an unpinned document input and Sources check.', review=review)
            elif access is not None and not _CONTENT.intersection(access['tools']):
                add(key, 'reader', 'This task or review mentions originals. The Agent cannot retrieve passages with its selected source tools.',
                    'Check verified upstream excerpts first. For a direct read, review Search text or Read files here.', review=review)
        elif (not limited and _INVESTIGATE.search(prompt) and not graph.run_tools(access) and not access.get('mcp')
              and not (possible and _CONTENT.intersection(access['tools']))):
            add(key, 'research_path', 'This task asks for research but cannot retrieve primary material with its built-in tools.',
                'Check the upstream evidence or approved passages. If insufficient, review the input and access together.')
        if access and (access['tools'] or access.get('mcp') or graph.run_tools(access)) and _RESTRICT.search(prompt):
            add(key, 'restricted', 'The task may forbid tools that are selected.',
                'Review the selected tools and instructions together. Keep any deliberate restriction.')
        if graph.run_tools(access) and _PRIVATE.search(prompt) and limited:
            add(key, 'private_default', 'This task may be private. It inherits run defaults that can include public search.',
                'Check public search terms and recipients or turn off run tools for this Agent.')
    if findings:
        result['resourceFindings'] = findings
