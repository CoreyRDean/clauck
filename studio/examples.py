"""Small, complete cycles. These examples never run at import time."""
from graph import digest, encode, validate


def node(key, label, kind, col, row=160, out='text', **config):
    return dict(id=key, label=label, kind=kind, x=60 + col * 270,
                y=row, out=out, config=config)


def cycle(name, nodes, wires, children=()):
    types = {n['id']: n['out'] for n in nodes}
    edges = [{'from': a, 'to': b, 'port': options[0] if options else a,
              'type': types[a], 'when': options[1] if len(options) > 1 else 'always'}
             for a, b, *options in wires]
    return validate(dict(format=1, version='1.0.0', name=name, nodes=nodes,
                         edges=edges, packages={digest(g): g for g in children}))


def library():
    clean = cycle('Clean text', [
        node('source', 'Raw text', 'input', 0),
        node('trim', 'Trim whitespace', 'script', 1, op='trim', arg=''),
        node('valid', 'Require a title', 'check', 2, op='nonempty', arg=''),
    ], [('source', 'trim'), ('trim', 'valid')])
    card = cycle('Title workshop', [
        node('title', 'Working title', 'input', 0),
        node('clean', 'Clean text', 'cycle', 1, pin=digest(clean)),
        node('headline', 'Make headline', 'script', 2, 60, op='upper', arg=''),
        node('length', 'Count trimmed text', 'script', 2, 290, 'number', op='count', arg=''),
        node('card', 'Compose card', 'script', 3, op='template',
             arg='{headline} · Source length {length}')
    ], [('title', 'clean'), ('clean', 'headline'), ('clean', 'length'),
        ('headline', 'card'), ('length', 'card')], [clean])
    route = cycle('Review router', [
        node('ready', 'Ready to review?', 'input', 0, out='boolean'),
        node('gate', 'Confirm review', 'human', 1, 60, 'boolean', prompt='Confirm this review request.'),
        node('defer', 'Keep draft', 'script', 1, 290, 'boolean', op='identity', arg=''),
        node('decision', 'Decision record', 'script', 2, out='object', op='collect', arg='')
    ], [('ready', 'gate', 'yes', 'true'), ('ready', 'defer', 'no', 'false'),
        ('gate', 'decision'), ('defer', 'decision')])
    seasons = dict(version=1, schema=dict(type='object', properties={
        'season': dict(type='string', enum=['spring','summer','autumn','winter'])
    }, required=['season'], additionalProperties=False))
    cues = dict(version=1, schema=dict(type='object', properties={
        'cue': dict(type='string', enum=['buds','shade','leaves','frost'])
    }, required=['cue'], additionalProperties=False))
    mixed = cycle('Field notes', [
        node('note', 'Observation', 'input', 0),
        node('classify', 'Identify season', 'agent', 1, out='object',
             prompt='Choose spring, summer, autumn or winter from the observation.', fields=['season'], contract=seasons),
        node('valid', 'Validate season', 'check', 2, out='object', op='schema', arg=encode(seasons).decode()),
        node('season', 'Select season', 'script', 3, op='field', arg='season'),
        node('guide', 'Offline reference', 'script', 4, out='object', op='fixture',
             arg='{"spring":{"cue":"buds"},"summer":{"cue":"shade"},"autumn":{"cue":"leaves"},"winter":{"cue":"frost"}}'),
        node('reply', 'Validate cue', 'check', 5, out='object', op='schema', arg=encode(cues).decode()),
        node('draft', 'Write field note', 'agent', 6, out='object',
             prompt='Write one sentence combining the observation and cue. Name the cue verbatim.', fields=['sentence']),
        node('critic', 'Check sources', 'review', 7, out='object', target='draft',
             criteria=['The sentence accurately describes the observation and names the exact cue in the validated reply.']),
        node('accept', 'Review field note', 'human', 8, out='object', target='draft',
             prompt='Check the observation. Approve only the displayed sentence.')
    ], [('note','classify'), ('classify','valid'), ('valid','season'), ('season','guide'), ('note','draft'),
        ('guide','reply'), ('reply','draft'), ('draft','critic'), ('critic','accept')])
    card['version'] = '1.0.1'
    mixed['version'] = '1.1.0'
    return [card, route, mixed, clean, compare()]


def compare():
    def form(*questions):
        return dict(version=1, mode='manual', instructions='', fields=list(questions))

    def question(key, title, kind, required=True, **options):
        q = dict(id=key, label=title, kind=kind, required=required, help='', source='', options=[])
        return dict(q, **options)

    pick = question('pick', 'Which version reads better?', 'choice', options=[
        dict(label='First draft', value='left', detail='', source='/left'),
        dict(label='Second draft', value='right', detail='', source='/right')])
    feedback = question('feedback', 'What would you change?', 'paragraph', False)
    settings = question('includeTitle', 'Include the title?', 'toggle')
    width = question('width', 'Line length', 'number', False, help='Enter a character count or leave blank.')
    return cycle('Compare two drafts', [
        node('left', 'First draft', 'input', 0, 55),
        node('right', 'Second draft', 'input', 0, 275),
        node('choose', 'Compare drafts', 'human', 1, 55, 'object', form=form(pick, feedback),
             prompt='Choose the clearer opening for the next draft.'),
        node('settings', 'Set the format', 'human', 1, 275, 'object', form=form(settings, width),
             prompt='Choose the settings to save with your draft selection.'),
        node('record', 'Decision record', 'script', 2, out='object', op='collect', arg='')
    ], [('left','choose'), ('right','choose'), ('right','settings'),
        ('choose','record'), ('settings','record')])
