"""Isolated catalog transport. Instantiate Fake() for each independent test."""
import base64
import hashlib
import json
import re
from copy import deepcopy
from urllib.parse import unquote


class TransportError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def check(ok, status=422, message='Invalid request'):
    if not ok:
        raise TransportError(status, message)


def oid(kind, raw):
    return hashlib.sha1(('%s %d\0' % (kind, len(raw))).encode() + raw).hexdigest()


def valid_path(path):
    return isinstance(path, str) and all(re.fullmatch(r'[A-Za-z0-9_.-]+', p)
        and p not in ('.', '..', '.git') for p in path.split('/'))


class Fake:
    def __init__(self, repo='example/private', repo_id=23, login='reader'):
        check(type(repo_id) is int and repo_id > 0)
        check(isinstance(repo, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}', repo))
        check(isinstance(login, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}', login))
        self.user = dict(id=17, login=login, type='User')
        self.repo = dict(id=repo_id, full_name=repo, private=True, visibility='private', default_branch='main')
        self.calls, self.pulls, self.history = [], [], []
        self.blobs, self.trees, self.commits, self.refs = {}, {}, {}, {}
        self.conflicts = set()
        self.before = None
        raw = b'{"format":"registry-v1","packages":[]}'
        tree = self.tree({'registry.json': self.blob(raw)})
        self.refs['main'] = self.commit(tree, [], 'Initial catalog')

    @property
    def head(self):
        return self.refs[self.repo['default_branch']]

    def visibility(self, private):
        check(type(private) is bool)
        self.repo.update(private=private, visibility='private' if private else 'public')

    def blob(self, raw):
        check(type(raw) is bytes)
        sha = oid('blob', raw)
        self.blobs[sha] = raw
        return sha

    def tree(self, files):
        check(type(files) is dict)
        for path, sha in files.items():
            check(valid_path(path) and isinstance(sha, str) and sha in self.blobs)
            check(not any(path.startswith(p + '/') for p in files), 409, 'Path conflict')
        sha = oid('tree', json.dumps(files, sort_keys=True).encode())
        self.trees[sha] = files.copy()
        return sha

    def commit(self, tree, parents, message):
        check(isinstance(tree, str) and tree in self.trees and type(parents) is list)
        check(all(isinstance(p, str) and p in self.commits for p in parents))
        check(isinstance(message, str) and message.strip())
        sha = oid('commit', json.dumps([tree, parents, message]).encode())
        self.commits[sha] = dict(sha=sha, tree=dict(sha=tree), message=message,
                                 parents=[dict(sha=p) for p in parents])
        if sha not in self.history:
            self.history.append(sha)
        return sha

    def advance(self, files, branch='main', message='Update catalog'):
        check(branch in self.refs and type(files) is dict)
        parent = self.refs[branch]
        snapshot = self.trees[self.commits[parent]['tree']['sha']].copy()
        snapshot.update({p: self.blob(raw) for p, raw in files.items()})
        self.refs[branch] = self.commit(self.tree(snapshot), [parent], message)
        return self.refs[branch]

    def __call__(self, path, method='GET', data=None):
        self.calls.append((path, method, deepcopy(data)))
        if self.before is not None:
            self.before(self, path, method, deepcopy(data))
        check(isinstance(path, str) and not path.startswith('/') and '#' not in path)
        check(method in ('GET', 'POST', 'PATCH'))
        check(data is None if method == 'GET' else type(data) is dict)
        if path == 'user' and method == 'GET':
            return deepcopy(self.user)
        prefix = 'repos/' + self.repo['full_name']
        if path == prefix and method == 'GET':
            return deepcopy(self.repo)
        check(path.startswith(prefix + '/'), 404, 'Unknown repository')
        route = path[len(prefix) + 1:]
        if method == 'GET':
            return deepcopy(self.read(route))
        return deepcopy(self.write(route, method, data))

    def read(self, route):
        if route == 'commits?per_page=1':
            return [self.commits[self.head]]
        if route == 'pulls':
            return self.pulls
        match = re.fullmatch(r'git/refs?/heads/(.+)', route)
        if match:
            branch = unquote(match[1])
            check(branch in self.refs, 404, 'Unknown ref')
            return dict(ref='refs/heads/' + branch, object=dict(type='commit', sha=self.refs[branch]))
        match = re.fullmatch(r'git/(commits|trees|blobs)/([0-9a-f]{40})(\?recursive=1)?', route)
        if match:
            kind, sha, query = match.groups()
            check(not query or kind == 'trees')
            check(sha in getattr(self, kind), 404, 'Unknown object')
            if kind == 'commits':
                return self.commits[sha]
            if kind == 'trees':
                return dict(sha=sha, truncated=False, tree=[dict(path=p, mode='100644', type='blob', sha=s) for p, s in sorted(self.trees[sha].items())])
            raw = self.blobs[sha]
            return dict(sha=sha, size=len(raw), encoding='base64', content=base64.b64encode(raw).decode())
        match = re.fullmatch(r'contents/([^?]+)\?ref=([^?&]+)', route)
        check(match, 404, 'Unknown endpoint')
        path, ref = map(unquote, match.groups())
        check(valid_path(path))
        commit = self.refs.get(ref, ref)
        check(commit in self.commits, 404, 'Unknown revision')
        files = self.trees[self.commits[commit]['tree']['sha']]
        check(path in files, 404, 'Missing file')
        return dict(self.read('git/blobs/' + files[path]), type='file', path=path, name=path.split('/')[-1])

    def write(self, route, method, d):
        if method == 'POST' and route == 'git/blobs':
            check(set(d) == {'content', 'encoding'} and d['encoding'] == 'base64' and isinstance(d['content'], str))
            return dict(sha=self.blob(base64.b64decode(d['content'], validate=True)))
        if method == 'POST' and route == 'git/trees':
            check(set(d) == {'base_tree', 'tree'} and isinstance(d['base_tree'], str) and d['base_tree'] in self.trees and type(d['tree']) is list and d['tree'])
            files, seen = self.trees[d['base_tree']].copy(), set()
            for item in d['tree']:
                check(type(item) is dict and set(item) == {'path', 'mode', 'type', 'sha'} and item['mode'] == '100644' and item['type'] == 'blob')
                p = item['path']
                check(valid_path(p) and p not in seen)
                check(p not in self.conflicts, 409, 'Path conflict')
                seen.add(p)
                files[p] = item['sha']
            return self.read('git/trees/' + self.tree(files))
        if method == 'POST' and route == 'git/commits':
            check(set(d) == {'tree', 'parents', 'message'} and type(d['parents']) is list and len(d['parents']) == 1)
            return self.commits[self.commit(**d)]
        if method == 'POST' and route == 'pulls':
            check({'title', 'head', 'base'} <= set(d) <= {'title', 'head', 'base', 'body', 'draft'})
            check(all(isinstance(d[k], str) and d[k].strip() for k in ('title', 'head', 'base')) and isinstance(d.get('body', ''), str) and type(d.get('draft', False)) is bool)
            h, b = d['head'], d['base']
            check(h in self.refs and b in self.refs and self.refs[h] != self.refs[b])
            check(not any(p['head']['ref'] == h and p['base']['ref'] == b for p in self.pulls), 409, 'Duplicate pull')
            self.pulls.append(dict(d, number=len(self.pulls)+1, state='open', head=dict(ref=h, sha=self.refs[h]), base=dict(ref=b, sha=self.refs[b])))
            return self.pulls[-1]
        create = method == 'POST' and route == 'git/refs'
        check(create or (method == 'PATCH' and route.startswith('git/refs/heads/')), 404, 'Unknown endpoint')
        check(set(d) == {'ref', 'sha'} if create else set(d) in ({'sha'}, {'sha', 'force'}))
        ref = d['ref'] if create else unquote(route[4:])
        check(isinstance(ref, str) and ref.startswith('refs/heads/') and valid_path(ref[11:]) and '..' not in ref and not ref.endswith(('.', '.lock')))
        branch, sha = ref[11:], d['sha']
        check(isinstance(sha, str) and sha in self.commits and type(d.get('force', False)) is bool)
        check(branch not in self.conflicts and (branch not in self.refs) == create, 409, 'Target conflict')
        if not create and not d.get('force'):
            pending, seen = [sha], set()
            while pending:
                current = pending.pop()
                seen.add(current)
                pending.extend(p['sha'] for p in self.commits[current]['parents'] if p['sha'] not in seen)
            check(self.refs[branch] in seen, 409, 'Non-fast-forward')
        self.refs[branch] = sha
        return self.read('git/ref/heads/' + branch)


fake = Fake()
