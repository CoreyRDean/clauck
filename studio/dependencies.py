"""Pure analysis of proposed tasks. This module cannot start or approve work."""
import re

from graph import digest, require, slug, string


REFERENCE = r'[A-Za-z][A-Za-z0-9_.+-]{0,63}'


def repair(value, field):
    """Preview a lossless format correction. No journal access or generated evidence."""
    from copy import deepcopy
    if (type(value) is not dict or type(value.get(field)) is not list
            or type(value.get('roadmap')) is not str or field == 'roadmap'):
        return
    result = deepcopy(value)
    changes = []
    for task in result[field]:
        if type(task) is not dict or not slug(task.get('id')):
            return
        key = task['id']
        for name in ('requirements', 'tests'):
            refs = task.get(name)
            if type(refs) is not list or not all(string(v) for v in refs) or len(set(refs)) != len(refs):
                return
            for i, raw in enumerate(refs):
                if re.fullmatch(REFERENCE, raw):
                    continue
                pair = re.fullmatch('('+REFERENCE+r')\s+(?:—|–|-)\s+(.+)', raw, re.DOTALL)
                if pair and pair[2].strip():
                    ref = pair[1]
                elif name == 'tests' and len(raw.strip().split()) >= 2:
                    # A description with no explicit ID receives a clearly identified
                    # local label. No claim of execution or external ID is implied.
                    ref = 'Test.' + key + '.' + str(i+1)
                else:
                    return
                refs[i] = ref
                changes.append(dict(task=key, field=name, ref=ref, original=raw, local=not pair))
    if not changes:
        return
    text = ['## Task reference descriptions']
    if any(row['local'] for row in changes):
        text.append('Test.* labels identify proposed tests in this plan only. They do not show that a test ran.')
    text.extend('- {task} · {field} · {ref} — {original}'.format(**row) for row in changes)
    result['roadmap'] += '\n\n' + '\n'.join(text)
    analyze(result, field)
    return result, changes


def validate(tasks):
    require(type(tasks) is list and 1 <= len(tasks) <= 128, 'Supply 1 to 128 tasks')
    by_id = {}
    for task in tasks:
        require(type(task) is dict and task.keys()=={
            'id','owner','needs','points','requirements','tests','output','done','risk','rollback'},
            'Each proposed task needs exactly id, owner, needs, points, requirements, '
            'tests, output, done, risk and rollback')
        key = task['id']
        require(slug(key) and key not in by_id, 'Use distinct task IDs starting with a letter')
        require(type(task['points']) is int and task['points'] in (1,2,3,5,8),
                key + ' needs an integer estimate of 1, 2, 3, 5 or 8')
        for name in ('owner','output','done','risk','rollback'):
            require(string(task[name]),key + ' needs a nonblank ' + name)
        require(len(task['owner'])<=120, key + ' has a long owner name')
        for name in ('needs','requirements','tests'):
            values = task[name]
            minimum = 0 if name=='needs' else 1
            require(type(values) is list and minimum<=len(values)<=128
                    and all(slug(v) if name=='needs' else type(v) is str and
                            re.fullmatch(REFERENCE,v) for v in values)
                    and len(values)==len(set(values)),
                    key + ' needs distinct ' + name + ' references. ' +
                    ('Use prerequisite task IDs.' if name == 'needs' else
                     'Enter each ID once. Keep descriptions in the roadmap.'))
        by_id[key] = task
    for key, t in by_id.items():
        require(all(dep in by_id for dep in t['needs']), key + ' refers to an unknown prerequisite')
    return by_id


def project(tasks, delay=None):
    by_id = validate(tasks)
    pending = set(by_id)
    end, paths, available, rows = {}, {}, {}, []
    while pending:
        ready = sorted(key for key in pending if set(by_id[key]['needs']) <= end.keys())
        require(ready, 'Circular task dependencies')
        for key in ready:
            task = by_id[key]
            last = max(sorted(task['needs']),key=end.get,default=None)
            start = end.get(last,0)
            end[key] = start + task['points']
            paths[key] = paths.get(last,[]) + [key]
            pending.remove(key)
    # List scheduling with one slot per normalized owner. Advance the clock
    # to the next completion only when no eligible task can start.
    pending, completed, active, time = set(by_id), set(), {}, 0
    while pending or active:
        for key in sorted(list(active)):
            if active[key] == time:
                completed.add(key)
                del active[key]
        for key in sorted(list(pending)):
            task = by_id[key]
            owner = ' '.join(task['owner'].casefold().split())
            if key==delay and time==0:
                continue
            if available.get(owner,0)>time or not set(task['needs'])<=completed:
                continue
            pending.remove(key)
            active[key] = available[owner] = time + task['points']
            rows.append(dict(id=key,owner=task['owner'],start=time,end=active[key]))
        if delay and time==0:
            time = 1
        else:
            require(active or not pending, 'No work can be scheduled')
            if active:
                time = min(active.values())
    last = max(sorted(end),key=end.get)
    return dict(criticalPath=paths[last], lowerBound=end[last], scheduledSpan=time, schedule=rows)


def analyze(value, field):
    require(type(value) is dict and field in value, 'Missing task list ' + field)
    tasks = value[field]
    result = project(tasks)
    by_id = validate(tasks)
    first = result['criticalPath'][0]
    invalid = next('absent'+str(i) for i in range(129) if 'absent'+str(i) not in by_id)
    rejected = []
    for reason, patch in (
            ('missing prerequisite',dict(needs=[invalid])),
            ('cycle',dict(needs=[first])),
            ('duplicate prerequisite',dict(needs=[first,first])),
            ('unsupported completion',dict(completed=True)),
            ('boolean estimate',dict(points=True)),
            ('missing test',dict(tests=[]))):
        if reason=='duplicate prerequisite':
            # Two different tasks isolate duplicate detection from cycles, even
            # when the submitted plan has a single leaf or is already at the cap.
            fixture=[by_id[first],dict(by_id[first],id=invalid,**patch)]
        else:
            fixture=[dict(t,**patch) if t['id']==first else t for t in tasks]
        try:
            project(fixture)
        except ValueError:
            rejected.append(reason)
        else:
            raise ValueError('Dependency control failed. Check ' + reason)

    held = {first}
    while True:
        affected = held | {k for k,t in by_id.items() if set(t['needs']) & held}
        if held==affected:
            break
        held = affected

    def eligible(done,blocked):
        return sorted(k for k,t in by_id.items() if k not in done|blocked and set(t['needs'])<=done)
    delay = project(tasks, delay=first)['scheduledSpan']
    return dict(result,version=1,source=digest(value),tasks=len(tasks),units='relative points',
                total=sum(t['points'] for t in tasks), rejected=rejected, initiallyReady=eligible(set(),set()),
                simulation=dict(held=first,affected=sorted(held),independent=sorted(by_id.keys()-held),
                                readyWithHold=eligible(set(),held),readyAfterConfirmedCompletion=eligible({first},set()),
                                spanWithOnePointDelay=delay),
                limits='Proposed work only. One slot per normalized owner. Sorted IDs break ties. '
                       'The schedule is feasible under these assumptions, with no guarantee of optimality or a deadline. '
                       'A hold models denial or uncertainty. No external effect or permission was tested.')
