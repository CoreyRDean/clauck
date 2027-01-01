"""Freeze a source directory against a separately held inventory digest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import unicodedata


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def identity(st):
    # Reading a file can advance its access time.
    return (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _filename(name):
    return (type(name) is str and name.isprintable() and len(name.encode())<=255
            and Path(name).name==name and '\\' not in name
            and Path(name).suffix.lower() in ('.md','.txt'))


def _names(names):
    # Preserve source spelling and bytes, but require distinct names on
    # case-insensitive filesystems that compare canonically equivalent names.
    seen = set()
    for name in names:
        if not _filename(name):
            raise ValueError('Unexpected entry or invalid filename')
        key = unicodedata.normalize('NFD', unicodedata.normalize('NFD', name).casefold())
        if key in seen:
            raise ValueError('Use distinct filenames')
        seen.add(key)


def scan(folder):
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Select a real directory")
    manifest, units = {}, []
    names = sorted(os.listdir(folder))
    if not 1 <= len(names) <= 256:
        raise ValueError("Expected 1 to 256 documents")
    _names(names)
    stamps = {}
    remaining = 2_000_000
    for name in names:
        path = folder / name
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("Unexpected entry " + name)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            before = os.fstat(f.fileno())
            data = f.read(remaining + 1)
            if (identity(before) != identity(os.fstat(f.fileno()))
                    or identity(before) != identity(path.lstat()) or not stat.S_ISREG(before.st_mode)):
                raise ValueError("Changed during capture " + name)
        stamps[name] = identity(before)
        remaining -= len(data)
        if remaining < 0 or not data or b'\0' in data:
            raise ValueError("Empty, binary or oversized source " + name)
        manifest[name] = dict(bytes=len(data), sha256=sha(data), mode='%04o' % stat.S_IMODE(before.st_mode))
        units.append(dict(name=name, text=data.decode('utf8'), sha256=sha(data)))
    if (sorted(os.listdir(folder)) != names or
            any(identity((folder / n).lstat()) != stamps[n] for n in names)):
        raise ValueError("Directory changed during capture")
    return manifest, units


def capture(directory, inventory_path, expected_sha256):
    with os.fdopen(os.open(inventory_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Expected a regular inventory file")
        data = handle.read(262145)
    if len(data) > 262144:
        raise ValueError("Inventory too large")
    if sha(data) != expected_sha256:
        raise ValueError("Inventory changed")
    expected = json.loads(data, object_pairs_hook=unique)
    actual, units = scan(directory)
    if type(expected) is not dict:
        raise ValueError("Invalid inventory")
    problems = []
    for name in sorted(set(expected) | set(actual)):
        if name not in actual:
            problems.append('missing ' + name)
        elif name not in expected:
            problems.append('unexpected ' + name)
        elif json.dumps(expected[name], sort_keys=True) != json.dumps(actual[name], sort_keys=True):
            problems.append('changed ' + name)
    if problems:
        raise ValueError(', '.join(problems))
    return units


def collection_inputs(plan):
    """Offer capture only when an unmodified source reaches an inventory check."""
    roots = {}
    for key, node in plan.nodes.items():
        if node['kind'] != 'check' or node['config']['op'] != 'sources':
            continue
        source = plan.edges[key][0][0]
        while '/' in source and plan.nodes[source]['kind']=='input':
            source = plan.edges[source][0][0]
        if '/' not in source and plan.nodes[source]['kind']=='input':
            roots.setdefault(source,[]).append(node['config']['arg'])
    for pins in roots.values():
        if len(set(pins) - {''}) > 1:
            raise ValueError('One input has conflicting inventory digests')
    return {key:next((pin for pin in pins if pin),'') for key,pins in roots.items()}


def check_sources(value, pin=''):
    """Verify a portable text collection against the exact external inventory."""
    _material(value, pin)
    if 'control' in value or 'expectedInventorySHA' in value:
        # Replay the control. An assertion supplied by a prepared JSON file
        # cannot replace a verified mutation of these exact original bytes.
        expected = _probe(value, pin)
        if json.dumps(value.get('control'), sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError('Clipping control differs from the checked sources')
    return value


def _material(value, pin):
    if type(value) is not dict or not {'inventoryText', 'inventorySHA', 'units', 'ownerRequest'} <= value.keys():
        raise ValueError('Supply inventoryText, inventorySHA, units and ownerRequest')
    if not isinstance(value['ownerRequest'], str) or not value['ownerRequest'].strip():
        raise ValueError('Missing owner request')
    text = value['inventoryText']
    if not isinstance(text, str) or len(text.encode()) > 262144:
        raise ValueError('Invalid inventory text')
    actual = sha(text.encode())
    if actual != value['inventorySHA'] or (pin and actual != pin):
        raise ValueError('Inventory does not match its digest')
    if 'expectedInventorySHA' in value and value['expectedInventorySHA'] != actual:
        raise ValueError('The recorded inventory digest differs from the measured value')
    manifest = json.loads(text, object_pairs_hook=unique)
    units = value['units']
    if (type(manifest) is not dict or type(units) is not list
            or not 1 <= len(units) == len(manifest) <= 256):
        raise ValueError('Unexpected number of sources')
    _names(manifest)
    for name, unit in zip(sorted(manifest), units):
        if (type(unit) is not dict or set(unit) != {'name', 'text', 'sha256'}
                or unit['name'] != name or type(unit['text']) is not str
                or not unit['text'] or '\0' in unit['text']):
            raise ValueError('Unexpected source or empty file')
        data = unit['text'].encode()
        item = manifest[name]
        if (type(item) is not dict or set(item) != {'bytes','sha256','mode'}
                or type(item['bytes']) is not int or len(data) != item['bytes']
                or type(item['mode']) is not str or len(item['mode']) != 4 or set(item['mode']) - set('01234567')
                or sha(data) != item['sha256'] or item['sha256'] != unit['sha256']):
            raise ValueError('Source changed ' + name)
    if len(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()) > 2_000_000:
        raise ValueError('Review copy exceeds 2 MB')
    return value


def selected(files, question, *, comparison=None):
    """Package explicitly selected bytes. Do not infer the contents of a directory."""
    if type(files) is not list or not 1 <= len(files) <= 256:
        raise ValueError('Select 1 to 256 source files')
    manifest, units = {}, []
    _names(item.get("name") if type(item) is dict else None for item in files)
    for item in files:
        if type(item) is not dict or item.keys() != {'name','text','sha256'}:
            raise ValueError('Invalid selection')
        name, text = item['name'], item['text']
        if type(text) is not str:
            raise ValueError('Use readable text files')
        raw = text.encode()
        if sha(raw) != item['sha256']:
            raise ValueError('Source bytes changed during import')
        # The mode describes the private snapshot, not the unseen source file.
        manifest[name] = dict(bytes=len(raw),sha256=sha(raw),mode='0600')
        units.append(dict(item))
    inventory = json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':'))
    result = dict(inventoryText=inventory, inventorySHA=sha(inventory.encode()),
                  units=sorted(units,key=lambda v:v['name']),ownerRequest=question,
                  scope='Only the selected files. Mode 0600 describes the private copy.')
    if comparison is not None:
        if type(comparison) is not dict or comparison.keys() != {'text', 'expected'}:
            raise ValueError('Supply the inventory file and its separately retained SHA-256')
        text, expected = comparison['text'], comparison['expected']
        if type(text) is not str or not 0 < len(text.encode()) <= 262144:
            raise ValueError('Select a UTF-8 inventory up to 256 KiB')
        if type(expected) is not str or sha(text.encode()) != expected:
            raise ValueError('The selected inventory does not match the expected SHA-256')
        try:
            original = json.loads(text, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise ValueError('Select a valid Studio inventory without duplicate entries') from None
        if type(original) is not dict or not 1 <= len(original) <= 256:
            raise ValueError('Use an inventory of 1 to 256 files')
        _names(original)
        differences = []
        for name in sorted(set(original) | set(manifest)):
            if name not in manifest:
                differences.append('Missing ' + name)
            elif name not in original:
                differences.append('Unexpected ' + name)
            elif (type(original[name]) is not dict or
                  any(original[name].get(k) != manifest[name][k] for k in ('bytes','sha256'))):
                differences.append('Changed ' + name)
        if differences:
            raise ValueError(' · '.join(differences[:5]))
        result.update(inventoryText=text, inventorySHA=sha(text.encode()), expectedInventorySHA=expected,
                      scope='Selected names and bytes match the supplied inventory. '
                            'Permissions came from the inventory and were not observed.')
    _control(result)
    return result


def prepare(directory, inventory, pin, question):
    units = capture(directory, inventory, pin)
    result = dict(inventoryText=Path(inventory).read_bytes().decode(), inventorySHA=pin,
                  units=units, ownerRequest=question)
    _control(result, pin)
    if capture(directory, inventory, pin) != units:
        raise ValueError('Changed before writing the review copy')
    return result


def _probe(result, pin):
    # The control changes bytes but retains the last line of a multi-line source.
    from copy import deepcopy
    corrupt = deepcopy(result)
    unit = max(corrupt['units'], key=lambda u: len(u['text']))
    value = unit['text']
    last = value.rstrip('\r\n').rfind('\n')
    index = max(0, last // 2) if last > 0 else len(value) // 2
    unit['text'] = value[:index] + value[index + 1:]
    try:
        _material(corrupt, pin)
    except ValueError:
        return dict(removedAt=index, file=unit['name'], rejected=True,
                    retainedLastLine=last > 0 and index < last)
    raise ValueError('Clipping control failed')


def _control(result, pin=''):
    _material(result, pin)
    result['control'] = _probe(result, pin)
    check_sources(result, pin)


def write_packet(directory, inventory, pin, question, output):
    packet = prepare(directory, inventory, pin, question)
    raw = json.dumps(packet, ensure_ascii=False, indent=2).encode()
    if len(raw) > 2_000_000:
        raise ValueError('Review copy exceeds 2 MB')
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as handle:
        handle.write(raw)
    if Path(output).read_bytes() != raw:
        raise ValueError('Review copy changed during write')
    print('Private input SHA-256', sha(raw))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    parser.add_argument('inventory')
    parser.add_argument('--verify', metavar='SHA256')
    parser.add_argument('--request-file', type=Path, help='UTF-8 file with the task, scope and decisions')
    parser.add_argument('--output', type=Path, help='Write a new private JSON input including every source')
    args = parser.parse_args()
    if (args.output is None) != (args.request_file is None) or (args.output and not args.verify):
        parser.error('Use --request-file and --output together with --verify')
    if args.verify is not None:
        if len(args.verify) != 64 or set(args.verify) - set('0123456789abcdef'):
            parser.error('Provide a lowercase SHA-256 digest')
        units = capture(args.directory, args.inventory, args.verify)
        print("Verified", len(units), "documents against", args.verify)
        if args.output:
            if args.request_file.is_symlink() or not args.request_file.is_file():
                parser.error('Select a regular request file')
            request = args.request_file.read_bytes()
            if len(request) > 64000:
                parser.error('Use a request file up to 64 KB')
            write_packet(args.directory, args.inventory, args.verify, request.decode(), args.output)
    else:
        inventory, _ = scan(args.directory)
        raw = (json.dumps(inventory, indent=2) + '\n').encode()
        with os.fdopen(os.open(args.inventory, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as output:
            output.write(raw)
        print(sha(raw))
