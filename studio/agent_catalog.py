"""Explicit local discovery only. No imports from skills, execution or MCP connections."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

import privacy

_LIMIT = 65536
_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_CHANGED = 'Instruction unavailable or changed. Reload the catalog and review it again.'
_SKIPPED = 'Some instructions were unsafe, unreadable or too large and were skipped.'
_CONFIG = 'Cannot safely list registrations from this Codex configuration.'
_SOURCES = {'studio': 'Studio', 'codex': 'Codex', 'agents': 'User skills',
            'system': 'Codex system', 'user': 'User instructions'}


def _require(ok, message=_CHANGED):
    if not ok:
        raise ValueError(message)


def _roots(home):
    user = Path.home()
    codex = user / '.codex'
    return dict(studio=Path(home) / 'agent-skills', codex=codex / 'skills',
                agents=user / '.agents' / 'skills', system=codex / 'skills' / '.system', user=codex)


def _name(value):
    _require(type(value) is str and _NAME.fullmatch(value),
             'Use 1–64 letters, digits, dots, hyphens or underscores. Start with a letter or digit.')
    privacy.screen(value)
    return value


def _server_name(name):
    _require(type(name) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,63}',name)
             and name == name.strip(), 'Choose an installed server by its registered name.')
    privacy.screen(name)
    return name


def _text(text):
    _require(type(text) is str and 0 < len(text) <= _LIMIT and text.strip()
             and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]', text)
             and len(text.encode()) <= _LIMIT, 'Choose nonempty UTF-8 instructions up to 64 KiB.')
    privacy.screen(text)
    return text


def _safe(info, private):
    _require(info.st_uid == os.getuid() and not info.st_mode & (0o077 if private else 0o022))


@contextmanager
def _directory(path, private=False):
    # Walk from / without resolving links. The selected root and (for snapshots) its parent
    # must belong to the operator. Higher ancestors may be system directories.
    _require(path.is_absolute() and path.anchor == '/' and '..' not in path.parts and len(path.parts) >= 3)
    with ExitStack() as stack:
        fd = None
        links = []
        for index, part in enumerate(path.parts):
            child = os.open(part, _FLAGS | os.O_DIRECTORY, dir_fd=fd)
            stack.callback(os.close, child)
            st = os.fstat(child)
            if index == len(path.parts) - 1 or (private and index == len(path.parts) - 2):
                _safe(st, private)
            else:
                _require(st.st_uid in (0, os.getuid()) and
                         (not st.st_mode & 0o022 or (st.st_uid == 0 and st.st_mode & stat.S_ISVTX)))
            links.append((fd, part, st))
            fd = child
        yield fd
        for parent, part, before in links:
            after = os.stat(part, dir_fd=parent, follow_symlinks=False)
            _require(os.path.samestat(before, after) and before.st_mode == after.st_mode
                     and before.st_uid == after.st_uid)


def _read(folder, filename, private=False, limit=_LIMIT):
    def check(info):
        _safe(info, private)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit)
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    with _directory(folder, private) as parent:
        def identity():
            return check(os.stat(filename, dir_fd=parent, follow_symlinks=False))
        before = identity()
        with os.fdopen(os.open(filename, _FLAGS, dir_fd=parent), 'rb') as stream:
            _require(check(os.fstat(stream.fileno())) == before)
            data = stream.read(limit + 1)
            _require(len(data) == before[2] and check(os.fstat(stream.fileno())) == before == identity())
    return data.decode('utf-8')


def _instruction(root, source, name):
    _name(name)
    if source == 'user':
        _require(name == 'AGENTS.md')
        text = _read(root, name)
    elif source == 'studio':
        text = _read(root, name + '.md', private=True)
    else:
        text = _read(root / name, 'SKILL.md')
    digest = hashlib.sha256(_text(text).encode()).hexdigest()
    return dict(id=source + '/' + name, name=name, kind='agents' if source == 'user' else 'skill',
                source=_SOURCES[source], digest=digest), text


def _version(home, name, digest):
    """Read exactly one retained Studio revision. Never substitute by name."""
    _name(name)
    _require(type(digest) is str and re.fullmatch(r'[a-f0-9]{64}', digest))
    text = _read(Path(home) / 'skill-versions', name + '@' + digest + '.md', private=True)
    _require(hashlib.sha256(_text(text).encode()).hexdigest() == digest)
    return dict(id='studio/' + name, name=name, kind='skill',
                source='Studio snapshot · ' + digest[:12], digest=digest), text


def _versions(home, instructions, warnings):
    seen = {(row['id'], row['digest']) for row in instructions}
    try:
        with _directory(Path(home) / 'skill-versions', private=True) as fd, os.scandir(fd) as listing:
            for index, item in enumerate(listing):
                if index >= 512 or len(instructions) >= 256:
                    warnings.add('Some Studio snapshots could not be listed. Existing pins resolve independently.')
                    break
                if item.name.startswith('.'):
                    continue
                try:
                    _require(item.name.endswith('.md'))
                    name, digest = item.name[:-3].split('@', 1)
                    if ('studio/' + name, digest) not in seen:
                        row, _ = _version(home, name, digest)
                        instructions.append(row)
                except (OSError, ValueError):
                    warnings.add(_SKIPPED)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        warnings.add(_SKIPPED)


def preview(home, id, digest):
    """Reopen only the selected entry, also at dispatch. Never use an arbitrary path."""
    try:
        _require(type(id) is str and len(id) <= 80 and type(digest) is str)
        source, name = id.split('/', 1)
        if source == 'studio':
            try:
                row, text = _version(home, name, digest)
            except FileNotFoundError:
                pass
            else:
                return dict(row, text=text)
        row, text = _instruction(_roots(home)[source], source, name)
        _require(row['digest'] == digest)
        return dict(row, text=text)
    except (OSError, KeyError, ValueError):
        raise ValueError(_CHANGED) from None


def _write_skill(folder, filename, data):
    with _directory(folder.parent) as parent:
        _safe(os.fstat(parent), True)
        try:
            os.mkdir(folder.name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
    with _directory(folder, private=True) as fd:
        tmp = '.' + secrets.token_hex(16)
        handle = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, 'wb') as stream:
                _require(stream.write(data) == len(data))
                stream.flush()
                os.fsync(stream.fileno())
            os.link(tmp, filename, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(tmp, dir_fd=fd)
        os.fsync(fd)


def keep_version(home, id, digest, text):
    """Store a reviewed public skill in its own slot without changing local skills."""
    _require(type(id) is str and id.startswith('studio/'))
    name = id.split('/', 1)[1]
    _name(name)
    data = _text(text).encode()
    _require(hashlib.sha256(data).hexdigest() == digest)
    try:
        try:
            _write_skill(Path(home) / 'skill-versions', name + '@' + digest + '.md', data)
        except FileExistsError:
            pass  # An earlier save may already be complete. Always verify its bytes.
        row, saved = _version(home, name, digest)
        _require(saved == text)
        return row
    except OSError:
        raise ValueError('Cannot verify the saved Studio skill. Check the selected version.') from None


def add(home, name, text):
    """Publish a complete private snapshot without overwriting a previous selection."""
    _name(name)
    data = _text(text).encode()
    folder = _roots(home)['studio']
    try:
        _write_skill(folder, name + '.md', data)
        row, saved = _instruction(folder, 'studio', name)
        _require(saved == text)
        return row
    except FileExistsError:
        raise ValueError('This Studio skill already exists. Choose another name.') from None
    except OSError:
        raise ValueError('Cannot save the skill in this private Studio workspace.') from None



_KEY = re.compile(r'(?:[A-Za-z0-9_-]+|"[^"\\]+"|\x27[^\x27]+\x27)')
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"|\x27[^\x27]*\x27')


def _fields(raw):
    # A quoted project path or server name can itself contain periods.
    result = []
    pos = 0
    while True:
        token = _KEY.match(raw, pos)
        _require(token)
        result.append(token[0].strip('"\x27'))
        end = token.end()
        if end == len(raw):
            return tuple(result)
        _require(raw[end] == '.')
        pos = end + 1


def _strings(raw, lines):
    """Read only an array of quoted names or arguments, including comments."""
    values, need_value = [], True
    pos = 1
    while True:
        if pos == len(raw) or raw[pos] == '#':
            raw = next(lines, None)
            _require(raw is not None)
            pos = 0
        elif raw[pos] in ' \t\r':
            pos += 1
        elif raw[pos] == ']':
            return values, raw[pos + 1:]
        elif need_value:
            token = _STRING.match(raw, pos)
            _require(token)
            values.append(json.loads(token[0]) if token[0][0] == '"' else token[0][1:-1])
            need_value, pos = False, token.end()
        else:
            _require(raw[pos] == ',')
            need_value, pos = True, pos + 1


def _simple_tables(text):
    """Python 3.9 fallback for simple TOML tables. Reject ambiguous multiline constructs."""
    _require('"""' not in text and "'''" not in text)
    tables = {}
    current = {}
    lines = iter(text.split('\n'))
    for line in lines:
        line = line.strip(' \r\t')
        if not line or line.startswith('#'):
            continue
        if line.startswith('[['):
            # Codex uses arrays of tables outside the registration tree. Parse
            # each as a separate record, never as a source of launch settings.
            header = re.fullmatch(r'\[\[([^\[\]#]+)\]\]\s*(?:#.*)?', line)
            _require(header and _fields(header[1].strip())[0] != 'mcp_servers')
            current = {}
            continue
        if line.startswith('['):
            header = re.fullmatch(r'\[([^\[\]#]+)\]\s*(?:#.*)?', line)
            _require(header)
            path = _fields(header[1].strip())
            _require(path not in tables)
            tables[path] = current = {}
            continue
        key, sep, raw = line.partition('=')
        key = key.strip()
        _require(sep and _KEY.fullmatch(key))
        key = _fields(key)[0]
        _require(key not in current)
        raw = raw.lstrip()
        if raw.startswith('['):
            value, tail = _strings(raw, lines)
        elif raw.startswith("'"):
            value, end, tail = raw[1:].partition("'")
            _require(end)
        else:
            value, end = json.JSONDecoder().raw_decode(raw)
            tail = raw[end:]
        _require(tail.strip() == '' or tail.lstrip().startswith('#'))
        current[key] = value
    return {p[1]: v for p, v in tables.items() if len(p) == 2 and p[0] == 'mcp_servers'}


def _servers(root, *, hints=False):
    text = _read(root, 'config.toml', limit=512 * 1024)
    try:
        import tomllib
    except ImportError:
        registrations = _simple_tables(text)
    else:
        registrations = tomllib.loads(text).get('mcp_servers', {})
    _require(type(registrations) is dict and len(registrations) <= 128)
    result = []
    for name, entry in sorted(registrations.items()):
        _require(type(entry) is dict and type(entry.get('enabled', True)) is bool)
        if not entry.get('enabled', True):
            continue
        enabled, disabled = entry.get('enabled_tools', []), entry.get('disabled_tools', [])
        for names in (enabled, disabled):
            _require(type(names) is list and len(names) <= 128)
            for item in names:
                _name(item)
        item = dict(name=_server_name(name), tools=sorted(set(enabled) - set(disabled)))
        if hints:
            # These are discovery hints. Only the separate launch review reads
            # the selected registration and checks the full effective policy.
            remote = 'url' in entry
            item['transport'] = 'https' if remote else 'stdio'
            keys = {'enabled', 'enabled_tools', 'disabled_tools'} | ({'url'} if remote else {'command','args'})
            if set(entry)-keys:
                item['notice'] = ('Includes authentication or other settings Studio cannot import.'
                                  if remote else 'This configuration requires additional server settings.')
            elif not remote and entry.get('command') in ('npx','npm','uvx','uv','yarn','pnpx','pnpm','bunx'):
                item['notice'] = 'Register the installed command in Codex to avoid package installation.'
        result.append(item)
    return result


def catalog(home, *, hints=False):
    """Metadata only. Registration and explicit tool names do not establish connectivity."""
    roots = _roots(home)
    instructions, servers, warnings = [], [], set()
    for source, root in roots.items():
        try:
            names = []
            if source == 'user':
                names.append('AGENTS.md')
            else:
                with _directory(root, private=source == 'studio') as fd, os.scandir(fd) as listing:
                    for index, item in enumerate(listing):
                        if index >= 512:
                            warnings.add('Only the first 512 directory entries were checked per source.')
                            break
                        if source == 'studio':
                            if item.name.endswith('.md'):
                                names.append(item.name[:-3])
                        elif item.name != '.system' and not item.name.startswith('.'):
                            names.append(item.name)
            for name in sorted(names):
                if len(instructions) >= 256:
                    warnings.add('Only 256 instructions are shown.')
                    break
                try:
                    row, _ = _instruction(root, source, name)
                    instructions.append(row)
                except FileNotFoundError:
                    continue
                except (OSError, ValueError):
                    warnings.add(_SKIPPED)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            warnings.add(_SKIPPED)
    _versions(home, instructions, warnings)
    try:
        servers = _servers(roots['user'], hints=hints)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError, OverflowError):
        warnings.add(_CONFIG)
    return dict(instructions=instructions, servers=servers, warnings=sorted(warnings))
