"""Explicitly authorized Script steps. The caller owns permission and evidence.

A clean working directory and environment reduce accidental inheritance. Code
runs as the user, with access to their files and network. This is no sandbox.
"""
import errno
import json
import os
import re
import selectors
import signal
import subprocess
import tempfile
import time


MAX_TIMEOUT = (1 << 53) - 1  # Last safe integer in the window's JSON transport.
MAX_BYTES = MAX_SOURCE = 2_000_000
_STDERR_BYTES = 65536
_TYPES = {str: 'text', dict: 'object', list: 'array', bool: 'boolean', int: 'number', float: 'number'}
_INTERPRETERS = {'bash': ('/bin/bash', '--noprofile', '--norc'),
                 'python': ('/usr/bin/python3', '-I', '-B', '-X', 'utf8')}
_FIELDS = {'language', 'source', 'stdin', 'argv', 'timeout', 'maxBytes'}


def _require(ok, message):
    if not ok:
        raise ValueError('Script · ' + message)


def _utf8(value):
    try:
        return value.encode('utf-8')
    except UnicodeError:
        raise ValueError('Script · Use valid UTF-8 text.') from None


def validate(node, ports):
    """Check a graph or a visual edit without opening files or invoking code."""
    _require(type(node) is dict and node.get('kind') == 'program' and
             node.get('out') in _TYPES.values(), 'Choose a Script output type.')
    config = node.get('config')
    _require(type(config) is dict and config.keys() == _FIELDS,
             'Set language, source, stdin, argv, timeout and maxBytes.')
    _require(type(config['language']) is str and config['language'] in _INTERPRETERS,
             'Choose Bash or Python.')
    source = config['source']
    _require(type(source) is str and source.strip() and '\0' not in source
             and len(_utf8(source)) <= MAX_SOURCE, 'Enter code up to 2 MB without null bytes.')
    _require(type(ports) is dict and all(type(k) is str and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,47}', k)
             and k not in ('constructor', 'prototype', 'toString', 'hasOwnProperty')
             and v in _TYPES.values() for k, v in ports.items()), 'Check connected input names and types.')
    stdin = config['stdin']
    _require(type(stdin) is str and (stdin in ('@none', '@all') or stdin in ports),
             'Choose all inputs, no input or a connected input for stdin.')
    _require(type(config['argv']) is list and all(type(k) is str and k in ports for k in config['argv']),
             'Choose a connected input for each argument.')
    _require(type(config['timeout']) is int and 1 <= config['timeout'] <= MAX_TIMEOUT,
             'Choose a positive whole number of seconds for the timeout.')
    _require(type(config['maxBytes']) is int and 1 <= config['maxBytes'] <= MAX_BYTES,
             'Choose a stdout limit from 1 to 2,000,000 bytes.')


def _json(value):
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError('Script · Use finite, valid JSON values.') from None


def argument_limit():
    return os.sysconf('SC_ARG_MAX')


def _parameters(config, inputs, limit=None):
    def value(key):
        item = inputs[key]
        return item if type(item) is str else _json(item)

    joint = _json(inputs)
    _require(len(_utf8(joint)) <= MAX_BYTES, 'Combined inputs exceed 2 MB.')
    port = config['stdin']
    data = '' if port == '@none' else joint if port == '@all' else value(port)
    args = []
    remaining = argument_limit() if limit is None else limit
    for key in config['argv']:
        arg = value(key)
        _require('\0' not in arg, 'An argument contains a null byte. Send it through stdin.')
        remaining -= len(_utf8(arg)) + 1
        _require(remaining >= 0, 'Arguments exceed the system limit. Send large inputs through stdin.')
        args.append(arg)
    return _utf8(data), args


def _parse(raw, kind):
    try:
        text = raw.decode('utf-8')
    except UnicodeError:
        raise ValueError('Script · Write valid UTF-8 to stdout.') from None
    if kind == 'text':
        return text

    def unique(pairs):
        fields = dict(pairs)
        _require(len(pairs) == len(fields), 'Duplicate JSON key.')
        return fields

    try:
        result = json.loads(text, object_pairs_hook=unique)
        # Reject NaN, infinity, overflow and lone surrogate escapes at any depth.
        _utf8(_json(result))
    except (ValueError, RecursionError, OverflowError):
        raise ValueError('Script · Write one valid JSON ' + kind + ' to stdout. Use stderr for logs.') from None
    _require(_TYPES.get(type(result)) == kind, 'Expected a JSON ' + kind + ' on stdout.')
    return result


def _error(reason, stderr):
    detail = ' '.join(stderr[-1024:].decode('utf-8', errors='replace').split())
    detail = ''.join(ch for ch in detail if ch.isprintable())[-150:]
    return ValueError('Script · ' + reason + (' · stderr · ' + detail if detail else ''))


def _exchange(proc, data, config, cancelled):
    """Pump all three pipes without blocking on a full pipe or accumulating unbounded logs."""
    deadline = time.monotonic() + config['timeout']
    output, errors = bytearray(), bytearray()
    pending = memoryview(data)
    with selectors.DefaultSelector() as pipes:
        for stream in (proc.stdout, proc.stderr, proc.stdin):
            os.set_blocking(stream.fileno(), False)
            if stream is proc.stdin and not pending:
                stream.close()
            else:
                pipes.register(stream, selectors.EVENT_WRITE if stream is proc.stdin else selectors.EVENT_READ)
        while True:
            _require(not cancelled(), 'Cancelled.')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _error('Timed out after ' + str(config['timeout']) + ' seconds.', errors)
            if not pipes.get_map():
                try:
                    code = proc.wait(timeout=min(remaining, 0.05))
                except subprocess.TimeoutExpired:
                    continue
                if code != 0:
                    reason = 'Exited with status ' + str(code) if code > 0 else 'Stopped by signal ' + str(-code)
                    raise _error(reason, errors)
                return output, errors
            for key, _ in pipes.select(min(remaining, 0.05)):
                stream = key.fileobj
                try:
                    if stream is proc.stdin:
                        pending = pending[os.write(key.fd, pending[:16384]):]
                        if pending:
                            continue
                    else:
                        chunk = os.read(key.fd, 16384)
                        if chunk:
                            if stream is proc.stdout:
                                output.extend(chunk)
                                if len(output) > config['maxBytes']:
                                    raise _error('stdout exceeded ' + str(config['maxBytes']) + ' bytes.', errors)
                            else:
                                errors.extend(chunk)
                                if len(errors) > _STDERR_BYTES:
                                    raise _error('stderr exceeded 65,536 bytes.', errors)
                            continue
                except BlockingIOError:
                    continue
                except BrokenPipeError:
                    pass  # Code may finish without consuming all of stdin.
                pipes.unregister(stream)
                stream.close()


def _stop(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        if proc.poll() is None:
            proc.kill()
    finally:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            raise ValueError('Script · Could not confirm process cleanup. Check running processes.') from None


def invoke(node, inputs, cancelled=lambda: False):
    """Run once. Bind input values as bytes and literal argv entries, never as source."""
    _require(type(inputs) is dict, 'Provide named inputs.')
    validate(node, {k: _TYPES.get(type(v)) for k, v in inputs.items()})
    config = node['config']
    data, args = _parameters(config, inputs)
    command = _INTERPRETERS[config['language']]
    try:
        with tempfile.TemporaryDirectory(prefix='studio-script-') as folder:
            path = os.path.join(folder, 'step.py' if config['language'] == 'python' else 'step.sh')
            with open(path, 'xb') as script:
                script.write(_utf8(config['source']))
            env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin', HOME=folder, TMPDIR=folder, LANG='en_US.UTF-8')
            _require(not cancelled(), 'Cancelled.')
            proc = subprocess.Popen([*command, path, *args], cwd=folder, env=env, start_new_session=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    bufsize=0)
            try:
                raw, errors = _exchange(proc, data, config, cancelled)
            finally:
                _stop(proc)
    except OSError as exc:
        if exc.errno == errno.E2BIG:
            raise ValueError('Script · Arguments exceed the system limit. Send large inputs through stdin.') from None
        raise ValueError('Script · Check the system interpreter and temporary folder. ' +
                         (exc.strerror or 'Process error.')) from None
    try:
        return _parse(raw, node['out'])
    except ValueError as exc:
        raise _error(str(exc).removeprefix('Script · '), errors) from None
