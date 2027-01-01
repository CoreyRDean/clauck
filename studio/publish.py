"""Propose one private package by draft PR. Never update an existing ref."""

import base64
import hashlib
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

import graph
import registry as reg
from registry import match, require


RIGHTS = ("I have permission to submit these exact bytes and license to this private repository. "
          "I verified the audience and every embedded package. There are no secrets or private data from other scopes.")
SCOPE = ("Upload two commits, create one branch and open a draft pull request. "
         "This may trigger notifications, repository workflows and storage or CI charges. "
         "Studio runs no nodes, merges nothing and changes no permissions or consumer pins.")
ROLLBACK = ("Before submission, cancel without uploading. After submission, ask the curator to "
            "close the PR and remove its branch. Copies and Git objects may remain.")
RECOVERY = ("Remote material may exist. Check this repository, branch and its pull requests "
            "with the curator before taking further action. Do not resubmit.")
FIELDS = {'namespace', 'login', 'name', 'license', 'graph'}
ACTIONS = {'publish-preview': FIELDS, 'publish-status': {'namespace', 'login', 'review'},
           'publish-submit': FIELDS | {'review', 'authorized_redistribution', 'confirm'}}


def api(path, method='GET', data=None):
    """Use the existing github.com login. Keep bodies out of command arguments."""
    require(not {'GH_TOKEN', 'GITHUB_TOKEN', 'GH_ENTERPRISE_TOKEN',
                 'GITHUB_ENTERPRISE_TOKEN', 'GH_DEBUG'} & os.environ.keys(),
            'Remove token or debug overrides first.')
    args = ['gh', 'api', '--hostname', 'github.com', '--method', method]
    body = b''
    if method == 'POST':
        require(re.fullmatch('repos/' + reg.REPO + r'/(git/(blobs|trees|commits|refs)|pulls)', path))
        args += ['--input', '-']
        body = graph.encode(data)
    else:
        require(method == 'GET' and data is None and
                (path == 'user' or re.fullmatch('repos/' + reg.REPO + r'(/[a-zA-Z0-9_./?=&-]+)?', path))
                and '..' not in path.split('/'))
    try:
        result = subprocess.run(args + [path], input=body, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=30, check=True,
                                env=dict(os.environ, GH_PROMPT_DISABLED='1',
                                         GH_NO_UPDATE_NOTIFIER='1', GH_PAGER='cat'))
    except (OSError, subprocess.SubprocessError):
        raise reg.RegistryError('GitHub request failed. Check existing personal access.') from None
    return reg.decode(result.stdout)


def subscription(root, namespace, login):
    state = reg.decode(reg.read_file(root / (namespace + '.lock.json')))
    reg.validate(state, namespace)
    source = state['source']
    reg.screen(source)
    require(not state['revoked'] and source['login'] == login, 'Check your active subscription.')
    return source


def material(data):
    value = data['graph']
    require(type(value) in (dict, str), 'Supply a Studio definition.')
    raw = graph.encode(value) if type(value) is dict else value.encode()
    digest = hashlib.sha256(raw).hexdigest()
    require(len(raw) <= reg.LIMIT, 'The graph exceeds the catalog size limit.')
    definition = reg.decode(raw)
    require(type(definition) is dict, 'Expected a graph object.')
    item = dict(name=data['name'], version=definition.get('version'), license=data['license'],
                sha256=digest, revoked=False)
    reg.entry(item, staged=True)
    return raw, item, graph.effects(reg.compatible(raw, item['version']))


def append_entry(raw, item, commit):
    # The validated format has one array. Retain all existing bytes and notices.
    offset = raw.rindex(b']')
    entry = dict(item, commit=commit)
    existing = reg.decode(raw)['packages']
    result = raw[:offset] + (b',' if existing else b'') + graph.encode(entry) + raw[offset:]
    require(len(result) <= reg.LIMIT, 'The updated catalog would exceed its size limit.')
    decoded = reg.decode(result)
    reg.catalog(decoded)
    require(decoded['packages'] == existing + [entry])
    return result


def blob_id(raw):
    return hashlib.sha1(('blob %d\0' % len(raw)).encode() + raw).hexdigest()


class Destination:
    def __init__(self, source, transport):
        self.source = source
        self.transport = transport
        self.prefix = 'repos/' + source['repo'] + '/'

    def get(self, path):
        return self.transport(self.prefix + path)

    def check(self):
        src = self.source
        user = self.transport('user')
        require(reg.identity(user, 'login', reg.LOGIN) == (src['login'], src['user_id'])
                and user.get('type') == 'User', 'Personal account changed.')
        repo = self.transport(self.prefix[:-1])
        require(reg.identity(repo, 'full_name', reg.REPO) == (src['repo'], src['repo_id'])
                and repo.get('private') is True and repo.get('visibility') == 'private'
                and repo.get('permissions', {}).get('push') is True
                and not repo.get('archived') and not repo.get('disabled'),
                'Check private repository identity and write access.')
        base = match(r'[a-zA-Z0-9_-][a-zA-Z0-9_./-]{0,199}', repo['default_branch'])
        require(all(part not in ('', '.', '..') for part in base.split('/')))
        return base, self.ref(base)

    def ref(self, branch):
        value = self.get('git/ref/heads/' + branch)
        require(value['ref'] == 'refs/heads/' + branch and value['object']['type'] == 'commit')
        return match(reg.COMMIT, value['object']['sha'])

    def snapshot(self, commit, parent=None):
        info = self.get('git/commits/' + commit)
        require(info['sha'] == commit)
        if parent:
            require([p['sha'] for p in info['parents']] == [parent], 'Unexpected commit parent.')
        tree = match(reg.COMMIT, info['tree']['sha'])
        result = self.get('git/trees/' + tree + '?recursive=1')
        require(result['sha'] == tree and result['truncated'] is False,
                'Cannot verify the complete repository tree.')
        files = {}
        for node in result['tree']:
            if node['type'] != 'tree':
                path = node['path']
                require(path not in files)
                files[path] = (node['mode'], node['type'], match(reg.COMMIT, node['sha']))
        return tree, files

    def read(self, files, path):
        mode, kind, sha = files[path]
        require((mode, kind) == ('100644', 'blob'), 'Expected a regular catalog file.')
        result = self.get('git/blobs/' + sha)
        require(result['encoding'] == 'base64' and result['sha'] == sha
                and type(result['size']) is int and 0 < result['size'] <= reg.LIMIT)
        raw = base64.b64decode(result['content'].replace('\n', ''), validate=True)
        require(len(raw) == result['size'] and blob_id(raw) == sha, 'Git blob mismatch.')
        return raw


def prepare(dest, namespace, item, effects, nonce, expires):
    base, head = dest.check()
    tree, files = dest.snapshot(head)
    catalog = dest.read(files, 'registry.json')
    entries = reg.catalog(reg.decode(catalog))
    name, version = item['name'], item['version']
    path = 'packages/%s/%s.json' % (name, version)
    branch = 'clauck/%s/%s' % (name, version)
    require(branch != base and (name, version) not in entries, 'Choose a new package version.')
    require(not any(p.lower() in ('packages', 'packages/' + name, path)
                    or p.lower().startswith(path + '/') for p in files),
            'The package path is already in use.')
    append_entry(catalog, item, '0' * 40)
    require(dest.check() == (base, head), 'Catalog changed. Preview again.')
    repo = dest.source['repo']
    pull = dict(title='Propose %s %s' % (name, version), base=base, head=branch, draft=True,
                body='Review the package and its license. Preserve the graph commit when merging.')
    view = dict(namespace=namespace, source=dest.source, visibility='private', base=base,
                head=head, branch=branch, entry=item, effects=effects, untrusted=True,
                changes=[path, 'registry.json'], scope=SCOPE, rollback=ROLLBACK, rights=RIGHTS,
                audience='People and integrations with access to ' + repo,
                confirm='Submit to ' + repo, pull=pull, expires=expires,
                catalog_sha256=hashlib.sha256(catalog).hexdigest())
    view['review'] = graph.digest([nonce, view])
    return view, tree, files, catalog


def submit(dest, root, receipt, record, view, raw, tree, files, catalog):
    base, head = view['base'], view['head']
    path, branch = view['changes'][0], view['branch']
    # Multiple previews of the same version must not permit duplicate writes.
    key = graph.digest([dest.source['repo_id'], path])
    attempt = receipt.parent / ('attempt-' + key + '.json')
    require(not os.path.lexists(attempt), 'Submission already attempted for this version. Check its receipt.')
    require(dest.get('commits?sha=' + head + '&path=' + path + '&per_page=1') == [],
            'This package path has history. Choose a new version.')
    require(dest.get('git/matching-refs/heads/' + branch) == [],
            'The proposal branch is in use. Ask the curator to check it.')

    def check():
        require(dest.check() == (base, head), 'Catalog changed. Preview again.')
        require(subscription(root, view['namespace'], dest.source['login']) == dest.source,
                'Subscription changed. Preview again.')

    def post(phase, route, payload):
        check()
        if route == 'pulls':
            require(dest.ref(branch) == record['catalog_commit'], 'Proposal branch changed.')
        # A crash or lost response leaves the pending write visible and blocks replay.
        if record['state'] == 'preview':
            require(view['expires'] > time.time(), 'Review expired. Preview again.')
            record.update(authorized_redistribution=True, confirmed_at=int(time.time()))
            reg.save(attempt, dict(review=view['review']))
        record.update(state='uncertain', phase=phase, recovery=RECOVERY)
        reg.save(receipt, record)
        result = dest.transport(dest.prefix + route, 'POST', payload)
        record['acknowledged'].append(phase)
        record['last_response_at'] = int(time.time())
        return result

    def commit(label, filename, content, parent, base_tree, previous):
        sha = post(label + ' blob', 'git/blobs',
                   dict(content=base64.b64encode(content).decode(), encoding='base64'))['sha']
        require(sha == blob_id(content))
        record[label + '_blob'] = sha
        change = dict(path=filename, mode='100644', type='blob', sha=sha)
        new_tree = match(reg.COMMIT, post(label + ' tree', 'git/trees',
                                          dict(tree=[change], base_tree=base_tree))['sha'])
        record[label + '_tree'] = new_tree
        info = post(label + ' commit', 'git/commits',
                    dict(message='Add ' + filename, parents=[parent], tree=new_tree))
        revision = match(reg.COMMIT, info['sha'])
        record[label + '_commit'] = revision
        actual_tree, updated = dest.snapshot(revision, parent)
        expected = previous.copy()
        expected[filename] = ('100644', 'blob', sha)
        require(new_tree == actual_tree and updated == expected, 'Unexpected changes in proposal.')
        require(dest.read(updated, filename) == content, 'Stored bytes differ.')
        record['verified'] = label + ' commit'
        return revision, new_tree, updated

    try:
        graph_commit, tree, files = commit('graph', path, raw, head, tree, files)
        updated = append_entry(catalog, view['entry'], graph_commit)
        tip, _, _ = commit('catalog', 'registry.json', updated, graph_commit, tree, files)
        post('branch', 'git/refs', dict(ref='refs/heads/' + branch, sha=tip))
        require(dest.ref(branch) == tip)
        record['verified'] = 'branch'
        pull = post('draft PR', 'pulls', view['pull'])
        number = pull['number']
        require(type(number) is int and number > 0)
        record.update(number=number, url='https://github.com/%s/pull/%d' % (dest.source['repo'], number))
        # Preserve the draft location if readback fails or the process stops.
        reg.save(receipt, record)

        def verify_draft(value):
            require(type(value['number']) is int and value['number'] == number
                    and value['state'] == 'open' and value['draft'] is True
                    and value['title'] == view['pull']['title'] and value['body'] == view['pull']['body']
                    and value['head']['ref'] == branch and value['head']['sha'] == tip
                    and value['base']['ref'] == base and value['base']['sha'] == head)

        verify_draft(pull)
        stored = dest.get('pulls/%d' % number)
        verify_draft(stored)
        src = dest.source
        require(reg.identity(stored['user'], 'login', reg.LOGIN) == (src['login'], src['user_id']))
        for side in ('base', 'head'):
            repo = stored[side]['repo']
            require(reg.identity(repo, 'full_name', reg.REPO) == (src['repo'], src['repo_id'])
                    and repo['private'] is True)
        check()
        require(dest.ref(branch) == tip)
        record.update(state='submitted', verified='draft PR')
        record.pop('recovery')
        reg.save(receipt, record)
    except Exception:
        if record['state'] == 'preview':
            raise
        record.update(state='uncertain', recovery=RECOVERY)
        try:
            reg.save(receipt, record)
        except Exception:
            record['storage_warning'] = 'The local receipt may be incomplete.'
    return record


def _transport(*args):
    return api(*args)


def request(action, data, *, root=None, api=None):
    """Preview online, submit once, or inspect a local receipt without connecting."""
    try:
        require(action in ACTIONS and type(data) is dict and set(data) == ACTIONS[action],
                'Check the publication request fields.')
        namespace = match(reg.NAME, data['namespace'])
        # Older registry clients can create a lock under Studio's bundled source name.
        require(namespace != 'public' or action == 'publish-status',
                'Choose a private catalog. Public starters are read-only.')
        login = match(reg.LOGIN, data['login']).lower()
        root = Path(root) if root is not None else Path.home() / '.clauck-registries'
        reg.private_dir(root)
        directory = root / 'submissions'
        with reg.locked(directory):
            if action != 'publish-preview':
                review = match(reg.DIGEST, data['review'])
                receipt = directory / (review + '.json')
                record = reg.decode(reg.read_file(receipt))
                require(record['review'] == review and record['namespace'] == namespace
                        and record['source']['login'] == login, 'Wrong submission receipt.')
                if action == 'publish-status':
                    return record
                require(record['state'] == 'preview', 'Already attempted. Check the local receipt.')
                require(data['authorized_redistribution'] is True and data['confirm'] == record['confirm'],
                        'Confirm redistribution rights and the exact destination.')
            source = subscription(root, namespace, login)
            dest = Destination(source, api or _transport)
            raw, item, effects = material(data)
            if action == 'publish-preview':
                nonce, expires = secrets.token_hex(16), int(time.time()) + 1800
            else:
                require(item == record['entry'], 'The package changed. Preview again.')
                nonce, expires = record['nonce'], record['expires']
                require(source == record['source'] and expires > time.time(),
                        'Review expired or destination changed. Preview again.')
            view, tree, files, catalog = prepare(dest, namespace, item, effects, nonce, expires)
            if action == 'publish-preview':
                record = dict(view, state='preview', phase='preview', verified='preview',
                              nonce=nonce, acknowledged=[])
                reg.save(directory / (view['review'] + '.json'), record)
                return dict(view, text=raw.decode())
            require(view['review'] == review and data['confirm'] == view['confirm']
                    and expires > time.time(), 'The review changed or expired. Preview again.')
            require(all(record.get(k) == v for k, v in view.items()), 'Receipt changed. Preview again.')
            return submit(dest, root, receipt, record, view, raw, tree, files, catalog)
    except reg.RegistryError as exc:
        raise ValueError(str(exc)) from None
    except Exception:
        raise ValueError('Cannot verify the private catalog, package or receipt. Check access and retry.') from None
