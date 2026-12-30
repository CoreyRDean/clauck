"""Complete the manual fixture entirely offline, before the read-only UI opens."""
ANSWERS = dict(selected_activities=['workshop_2', 'reading_1'], sign_text='Welcome <b>readers</b> & friends!',
               attendees=0, publish=False, note=None)


def seed(app, studio, fields):
    fields = fields + [
        dict(id='publish', label='Publish now?', kind='toggle', required=True, source='', help='', options=[]),
        dict(id='note', label='Extra note', kind='text', required=False, source='', help='', options=[]),
    ]
    form = dict(version=1, mode='manual', fields=fields, instructions='')
    node = app.examples.node
    cycle = app.examples.cycle('Workshop results', [
        node('card', 'Greeting', 'input', 0),
        node('gate', 'Plan an event', 'human', 1, out='object', prompt='Check the sign.', form=form),
        node('group', 'Collect answers', 'script', 2, out='object', op='collect', arg=''),
        node('literal', 'Format answers', 'script', 2, 410, op='template', arg='{reply}')
    ], [('card', 'gate'), ('gate', 'group', 'reply'), ('gate', 'literal', 'reply')])
    if app.graph.effects(cycle):
        raise ValueError('Result check must stay offline')
    engine = studio.engine
    key = engine.create(cycle, dict(card='Welcome to River Library!'), [])
    gate = engine.advance(key)['states']['gate']
    if gate['status'] != 'waiting':
        raise ValueError('Expected the manual decision')
    engine.action(key, 'respond', 'gate', gate['token'], candidate=app.graph.digest(gate['candidate']),
                  answers=ANSWERS)
    done = engine.advance(key)
    if done['status'] != 'completed':
        raise ValueError('The offline result did not finish')
    return key, app.graph.digest(done)


def verify(app, studio, result, pending):
    key, digest = pending
    current = studio.engine.peek(key)
    recorded = {'id': key, 'gate': ANSWERS, 'group': {'reply': ANSWERS},
                'literal': app.graph.encode(ANSWERS).decode(),
                'events': sorted((event['seq'] for event in current['events'] if event['node'] == 'gate'),
                                 reverse=True)}
    if digest != app.graph.digest(current) or app.graph.encode(result) != app.graph.encode(recorded):
        raise ValueError('Result or evidence differs from the recorded response')
