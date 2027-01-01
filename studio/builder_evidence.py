"""Narrow, proposal-only checks. No content reading, execution or authorization."""
import re

import engine
import graph
import intake


# This fixed reminder is the only addition to a repair request. Do not interpolate
# tasks, settings, rejected output, operator text, or validation messages.
GUIDE = ('Check research steps and Boolean routes. Never grant tools, bypass access, or replace a restricted Agent. '
         'Public search uses approved exact terms or lets selected Agents choose queries from an approved topic before seeing private inputs. It cannot open pages, files or repositories. '
         'Use connected owner-supplied evidence where appropriate. Distinguish supplied passages from direct reads. '
         'Keep the requested depth and safeguards. If access or scope needs an owner decision, ask a question with the unchanged graph.')

# Only direct instructions, not descriptions, quotes, fallback instructions or
# permission-dependent language. Broader cues belong in readiness advice.
_OPTIONAL = re.compile(r"\b(?:if|when|unless|where|may|might|could|optional(?:ly)?|otherwise|or|instead|"
                       r"example|sample|simulate|mock|pretend|hypothetically|available|permitted|"
                       r"don['’]t|do not|never|without)\b", re.I)
_START = r'(?:^|[.!?\n])[ \t]*(?:[-*][ \t]+)?(?:you must |always |first,? )?'
_TOOL = re.compile(_START + r'(?:call|invoke|use) (?:the )?(?:tool )?'
                   r'(search_web|read_source|search_sources|list_sources)\b'
                   r'(?=$|[.(,:;!?\n]|\s+(?:to|for|with|on|using|once|before|directly|first|now|and)\b)', re.I)
_WEB = re.compile(_START + r'(?:search the web|run a web search)(?=$|[.,:;!?\n]|\s+(?:for|using|with|to|and|now)\b)', re.I)
_ONLY = re.compile(_START + r'(?:use|run|rely on) (?:only |exclusively )(?:the )?'
                   r'(?:(?:fixed|preset|predefined|approved|public|web|search) )*(?:queries|searches|search_web)\b', re.I)
_OPEN = re.compile(_START + r'(?:(?:use|call|invoke) (?:only )?search_web (?:directly )?to )?'
                   r'(?:open|fetch|download|clone|crawl) (?:the |each |every |all |original |linked |source |full |exact |local )*'
                   r'(?:urls?|links?|pages?|websites?|files?|repositories|repository|repos?|https?://)\b', re.I)
_RESEARCH = re.compile(_START + r'(?:research|investigate|conduct (?:deep |independent )?research)\b', re.I)


def _impossible(g):
    """Necessary branch facts for each step. Never run an expression.

    Required guards must all match. With optional ports the engine accepts any
    live value, so keep only conditions common to every remaining alternative.
    """
    pending = {n['id']: [] for n in g['nodes']}
    for edge in g['edges']:
        pending[edge['to']].append(edge)
    facts, blocked = {}, set()
    while pending:
        ready = [key for key, edges in pending.items() if all(e['from'] in facts for e in edges)]
        if not ready:  # Defensive only. Normal graph validation already checked the DAG.
            break
        for key in ready:
            edges = pending.pop(key)
            required, possible = set(), []
            for edge in edges:
                source, when = edge['from'], edge['when']
                gate = when.startswith('only-')
                branch = set(facts[source])
                if when != 'always':
                    branch.add((source, when in ('true', 'only-true')))
                if source in blocked or any((k, not b) in branch for k, b in branch):
                    if gate:
                        blocked.add(key)
                    continue
                possible.append(branch)
                if gate:
                    required.update(branch)
            if (edges and not possible) or any((k, not b) in required for k, b in required):
                blocked.add(key)
            facts[key] = required | (set.intersection(*possible) if possible else set())
    return blocked


def _directives(prompt):
    if _OPTIONAL.search(prompt) or any(ch in prompt for ch in ('"', '“', '”', chr(96))):
        return set(), False, False
    tools = {m[1].lower() for m in _TOOL.finditer(prompt)}
    if _WEB.search(prompt):
        tools.add('search_web')
    # Search can find leads but cannot perform an explicitly mandated direct
    # open. A fixed query by itself is legitimate for light research.
    search_only = bool(_ONLY.search(prompt) or re.search(
        _START + r'(?:use|call|invoke) search_web (?:directly )?to (?:open|fetch|download|clone|crawl)\b',
        prompt, re.I))
    direct = search_only and bool(_OPEN.search(prompt)) and not re.search(
        r'\b(?:read_source|search_sources|read_file|list_files|local references|working files)\b', prompt, re.I)
    return tools, direct, bool(_RESEARCH.search(prompt))


def conflict(before, draft, retained, root, suggestions=()):
    """Check only the changed visible tasks in the selected edit scope.

    Package internals, retained instructions, unchanged Agents, MCP capabilities
    and the content of future evidence packets are outside this inference.
    """
    prior = {n['id']: n['config']['prompt'] for n in before['nodes'] if n['kind'] == 'agent'}
    impossible = selectable = None
    for node in draft['nodes']:
        key, config = node['id'], node['config']
        if node['kind'] != 'agent' or key in retained or prior.get(key) == config['prompt']:
            continue
        tools, direct, research = _directives(config['prompt'])
        if not (tools or direct or research):
            continue
        if impossible is None:
            impossible = _impossible(draft)
        if key in impossible:
            return key + ' cannot run because its required Boolean routes conflict. Check the branch conditions or ask which route should supply evidence.'
        access = config.get('access')
        if access and access.get('mcp'):
            continue
        if direct:
            return key + ' requires public search alone to open originals. Use supplied evidence or ask how the owner wants to provide the originals.'
        # A matching unresolved tool request is an operator decision. It has
        # no authority and cannot replace a missing source input.
        pending = {s['name'] for s in suggestions if s['node'] == key and s['kind'] == 'tool'}
        if graph.run_tools(access):
            pending.add('search_web')
        if access is not None and tools.difference(access['tools'], pending):
            return key + ' requires a tool outside its selected access. Preserve that access and use supplied evidence or ask for clarification.'
        if tools - {'search_web'}:
            if selectable is None:
                plan = engine._Plan(root)
                try:
                    selectable = not plan.dynamic and '' in intake.collection_inputs(plan).values()
                except ValueError:
                    continue  # An ambiguous inventory belongs to the separate input checks.
            if not selectable:
                return key + ' requires an original reader but the graph cannot select originals. Connect an unpinned document input to a Sources check or ask how evidence should be supplied.'
    return None
