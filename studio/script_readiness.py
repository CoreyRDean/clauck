"""Recognize a required pre-existing directory in a fresh Script home.

This is a diagnostic for a specific source pattern. Never import, evaluate,
compile or run supplied code, inspect host paths, or infer that other code works.
"""
from io import StringIO
import re
import tokenize

_MESSAGE = ('This Script requires an existing folder under Path.home(). '
            'Studio gives each attempt a new temporary HOME. A folder you create in your Mac home cannot satisfy that check.')
_FIX = ('Keep the result as a connected output or stop before the writer. '
        'Use a separate approved delivery method for a persistent destination.')
_LITERAL = re.compile(r"""(['"])[^/\\.'"\x00\r\n][^/\\'"\x00\r\n]*\1""")
_MUTATION = frozenset('mkdir makedirs mkdirs rename replace symlink_to symlink copytree '
                      'environ putenv setattr __import__ exec eval monkeypatch open touch '
                      'write_text write_bytes link hardlink_to'.split())


def _lines(text):
    """Logical lines. Ignore comments, embedded examples and continued strings."""
    depth = start = 0
    line = []
    for token in tokenize.generate_tokens(StringIO(text).readline):
        if token.type == tokenize.INDENT:
            depth += 1
        elif token.type == tokenize.DEDENT:
            depth -= 1
        elif token.type == tokenize.NEWLINE:
            if line:
                yield depth, start, line
                line = []
        elif token.type not in (tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER):
            if not line:
                start = token.start[0]
            line.append(token.string)


def _path(words):
    if len(words) < 9 or words[1] != '=' or not words[0].isidentifier():
        return
    value = words[2:]
    if value[0] == '(' and value[-1] == ')':
        value = value[1:-1]
    if len(value) not in (7, 9) or not _LITERAL.fullmatch(value[-1]):
        return
    # The runner itself creates step.py before executing the source.
    if value[-1][1:-1].casefold() == 'step.py':
        return
    if value[-6:-1] == ['.', 'home', '(', ')', '/']:
        return words[0], ''.join(value[:-6])


def _guard(words, name):
    if words[0] != 'if' or ':' not in words:
        return
    end = words.index(':')
    expr = words[1:end]
    symlink = [name, '.', 'is_symlink', '(', ')']
    for op in ('is_dir', 'exists'):
        required = ['not', name, '.', op, '(', ')']
        if expr in (required, required+['or']+symlink, symlink+['or']+required):
            return words[end+1:]


def _line(source):
    if 'home' not in source or 'pathlib' not in source:
        return
    paths = set()
    pending = failure = None
    for depth, start, words in _lines(source):
        if failure:
            return failure if depth == 1 and words[0] == 'raise' else None
        if _MUTATION.intersection(words):
            return
        if depth:
            continue
        if pending:
            tail = _guard(words, pending)
            if tail is not None:
                if tail:
                    return start if tail[0] == 'raise' else None
                failure = start
                continue
            pending = None
        if words[:4] == ['from', 'pathlib', 'import', 'Path']:
            if len(words) == 4 or len(words) == 6 and words[4] == 'as':
                paths.add(words[-1])
        elif words[:2] == ['import', 'pathlib']:
            if len(words) == 2 or len(words) == 4 and words[2] == 'as':
                paths.add(words[-1]+'.Path')
        elif paths:
            pair = _path(words)
            if pair and pair[1] in paths:
                pending = pair[0]
            elif any(p.split('.')[0] in words for p in paths) or words[-2:] == ['import', '*']:
                # A local class, function or alias can change what Path means.
                return


def problem(node):
    c = node['config']
    if node['kind'] != 'program' or c['language'] != 'python':
        return
    try:
        line = _line(c['source'])
    except (SyntaxError, tokenize.TokenError, ValueError, OverflowError, RecursionError):
        return
    if line:
        return dict(code='temporary_home', line=line, message=_MESSAGE, fix=_FIX)


def _optional(plan, key):
    pending, seen = [key], set()
    while pending:
        here = pending.pop()
        if here in seen:
            continue
        seen.add(here)
        if here in plan.continue_if_unmatched:
            return True
        if here in plan.guard:
            pending.append(plan.guard[here])
        for prior, _, when in plan.edges[here]:
            if when != 'always':
                return True
            pending.append(prior)
    return False


def _milestone(plan, key):
    """Only offer a top-level source, never the destination confirmation itself."""
    if '/' in key or len(plan.edges[key]) != 1:
        return {}
    prior, port, when = plan.edges[key][0]
    if when != 'always' or plan.nodes[key]['config']['stdin'] != port or '/' in prior:
        return {}
    offer = {}
    gate = plan.nodes[prior]
    if gate['kind'] == 'human':
        if 'form' in gate['config'] or len(plan.edges[prior]) != 1:
            return {}
        offer['approval'] = prior
        prior, _, when = plan.edges[prior][0]
    if '/' in prior or when != 'always' or plan.nodes[prior]['out'] != 'text':
        return {}
    if plan.nodes[prior]['kind'] not in ('check', 'script'):
        return {}
    return dict(offer, source=prior)


def destinations(plan):
    rows, seen = [], {}
    for key, node in plan.nodes.items():
        if node['kind'] != 'program':
            continue
        ref = id(node['config'])
        if ref not in seen:
            seen[ref] = problem(node)
        issue = seen[ref]
        if issue:
            optional = _optional(plan, key)
            rows.append(dict(issue, node=key, blocked=not optional,
                             **({} if optional else _milestone(plan, key))))
    return rows


def check_start(g):
    """Fresh occurrences only. A route that may skip this Script stays available."""
    import graph
    if graph.has_program(g):
        from engine import _Plan
        for row in destinations(_Plan(g)):
            if row['blocked']:
                target = row.get('source')
                raise ValueError(row['node']+' · '+row['message']+' '+
                                 ('Review Run to here at '+target+' for source text only.' if target else row['fix']))
