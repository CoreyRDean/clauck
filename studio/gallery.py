"""Offline examples. Each call returns new graphs and editable sample values."""
from examples import cycle, node
from graph import digest


def cards():
    for make, summary in [
        (meeting, 'Combine a topic, decisions and next steps into one note.'),
        (practice, 'Repeat a phrase four times on separate lines for handwriting practice.'),
        (returns, 'Find the right shelf for a returned book. Change either answer to true or false.'),
        (review_text, 'Check the pickup location before you finish the notice. Nothing gets posted.'),
    ]:
        graph, inputs = make()
        yield graph, dict(summary=summary, inputs=inputs)


def meeting():
    fields = [
        ('topic', 'Meeting topic', 'Seed swap'),
        ('decisions', 'Decisions', 'Use the library courtyard.'),
        ('actions', 'Next steps', 'Host — reserve the tables by Friday.\nVolunteers — label the trays.'),
    ]
    nodes, wires, inputs = [], [], {}
    for index, (key, label, example) in enumerate(fields):
        row = 50 + 220 * index
        trimmed, checked = key + 'Trimmed', key + 'Checked'
        nodes.extend([
            node(key, label, 'input', 0, row),
            node(trimmed, 'Trim ' + label.lower(), 'script', 1, row, op='trim', arg=''),
            node(checked, 'Require ' + label.lower(), 'check', 2, row, op='nonempty', arg=''),
        ])
        wires.extend([(key, trimmed), (trimmed, checked), (checked, 'notes', key)])
        inputs[key] = example
    nodes.append(node('notes', 'Format meeting notes', 'script', 3, 270, op='template',
                      arg='{topic}\n\nDecisions\n{decisions}\n\nNext steps\n{actions}'))
    return cycle('Meeting notes', nodes, wires), inputs


def practice():
    double = cycle('Make two copies', [
        node('block', 'Practice text', 'input', 0),
        node('pair', 'Put copies on separate lines', 'script', 1,
             op='template', arg='{block}\n{block}'),
    ], [('block', 'pair')])
    sheet = cycle('Handwriting practice', [
        node('phrase', 'Phrase to practice', 'input', 0),
        node('trim', 'Trim extra space', 'script', 1, op='trim', arg=''),
        node('check', 'Require a phrase', 'check', 2, op='nonempty', arg=''),
        node('sheet', 'Double twice for four copies', 'repeat', 3,
             pin=digest(double), limit=2),
    ], [('phrase', 'trim'), ('trim', 'check'), ('check', 'sheet')], [double])
    return sheet, {'phrase': 'Bright stars shine above the hills.'}


def review_text():
    field = dict(id='wording', label='Notice text', kind='paragraph', required=True,
                 help='Keep the item and pickup location. Remove personal details.',
                 source='/clean', options=[])
    form = dict(version=1, mode='manual', instructions='', fields=[field])
    graph = cycle('Review a lost-and-found notice', [
        node('draft', 'Rough notice', 'input', 0),
        node('trim', 'Trim outer spaces', 'script', 1, op='trim', arg=''),
        node('clean', 'Check for text', 'check', 2, op='nonempty', arg=''),
        node('review', 'Check the wording', 'human', 3, out='object', form=form,
             prompt='Correct the notice before you submit it. The result stays local.'),
        node('edited', 'Read your correction', 'script', 4, op='field', arg='wording'),
        node('notice', 'Trim the final notice', 'script', 5, op='trim', arg=''),
    ], [('draft', 'trim'), ('trim', 'clean'), ('clean', 'review'),
        ('review', 'edited'), ('edited', 'notice')])
    return graph, {'draft': '  Found a blue umbrella.\nPick it up at the front desk.  '}


def returns():
    graph = cycle('Sort a returned book', [
        node('title', 'Book title', 'input', 0, 50),
        node('damaged', 'Needs repair?', 'input', 0, 270, 'boolean'),
        node('reserved', 'On hold?', 'input', 0, 490, 'boolean'),
        node('trim', 'Trim the title', 'script', 1, 50, op='trim', arg=''),
        node('book', 'Require a title', 'check', 2, 50, op='nonempty', arg=''),
        node('repair', 'Check for damage first', 'script', 3, 50, op='template',
             arg='Take “{book}” to the repair desk. Check for holds before reshelving.'),
        node('hold', 'Set aside for pickup', 'script', 3, 270, op='template',
             arg='Place “{book}” on the hold shelf.'),
        node('shelve', 'Return to the stacks', 'script', 3, 490, op='template',
             arg='Return “{book}” to the stacks.'),
        node('instruction', 'Where the book goes', 'script', 4, 270, op='join', arg='\n'),
    ], [
        ('title', 'trim'), ('trim', 'book'),
        ('book', 'repair'), ('damaged', 'repair', 'damage', 'only-true'),
        ('book', 'hold'), ('damaged', 'hold', 'damage', 'only-false'),
        ('reserved', 'hold', 'reservation', 'only-true'),
        ('book', 'shelve'), ('damaged', 'shelve', 'damage', 'only-false'),
        ('reserved', 'shelve', 'reservation', 'only-false'),
        ('repair', 'instruction'), ('hold', 'instruction'), ('shelve', 'instruction'),
    ])
    return graph, dict(title='The Paper Compass', damaged=False, reserved=True)
