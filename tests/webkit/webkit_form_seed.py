"""An offline pending form with deliberately confusable values."""


def seed(app, studio):
    def field(key, label, kind, source, required=True, options=()):
        return dict(id=key, label=label, kind=kind, source='/data/' + source,
                    required=required, help='', options=list(options))

    options = [dict(label=label, value=value, detail='', source='/data/' + path)
               for label, value, path in [('No extras', '0', 'a~1b'), ('Include extras', '1', 'b~0c')]]
    fields = [
        field('count', 'Number of copies', 'number', 'count'),
        field('print', 'Print a label?', 'toggle', 'print'),
        field('extras', 'Extra pages', 'choice', 'extras', options=options),
        field('reserve', 'Reserved copies', 'number', 'reserve', required=False),
    ]
    form = dict(version=1, mode='manual', fields=fields, instructions='')
    node = app.examples.node
    graph = app.examples.cycle('Print request', [
        node('data', 'Order', 'input', 0, out='object'),
        node('gate', 'Review print options', 'human', 1, out='object',
             prompt='Check the print run.', form=form),
    ], [('data', 'gate')])
    if app.graph.effects(graph):
        raise ValueError('Unexpected effects in the typed form fixture')
    inputs = {'data': {'count': 0, 'print': False, 'extras': '0', 'reserve': 5,
                       'a/b': 'Plain cover', 'b~c': 17}}
    key = studio.engine.create(graph, inputs, [])
    if studio.engine.advance(key)['status'] != 'waiting':
        raise ValueError('The typed form did not reach its decision')
    return key


def verify(app, studio, result, pending):
    ticket, = studio.request('inbox', {})['items']
    if ticket['id'] != pending or ticket['node'] != 'gate' or studio.engine.peek(pending)['status'] != 'waiting':
        raise ValueError('The typed form decision changed')
    ref = {key: ticket[key] for key in ('id', 'node', 'token')}
    view = studio.inbox.read(pending, 'gate', ticket['token'])
    raw = dict(count='0', print=False, extras='0', reserve='')
    expected = dict(count=0, print=False, extras='0', reserve=None)
    # Python considers False equal to 0. Compare encoded values to check the types.
    if not view['draftVersion'] or app.graph.encode(view['draft']['values']) != app.graph.encode(raw):
        raise ValueError('Saved answers lost their original types or restored the cleared default')
    preview = studio.request('preview-answers', dict(ref, candidate=view['digest'], raw=raw))
    if any(app.graph.encode(value) != app.graph.encode(expected)
           for value in (preview['answers'], result['answers'])):
        raise ValueError('Answer review changed a number, boolean, string or null')
