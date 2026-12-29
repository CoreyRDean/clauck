"""Run /usr/bin/python3 studio/benchmark_graph.py to measure local graph operations.

Each row reports seven batch timings in milliseconds per operation. Fixture
construction and correctness checks are outside the timed region.
"""
import statistics
import timeit

import builder
from examples import cycle, node
import graph


def chain(size):
    nodes = [node('source', 'Source', 'input', 0)]
    nodes.extend(node(f'n{i}', f'Step {i}', 'script', i, op='trim', arg='')
                 for i in range(1, size))
    wires = [(a['id'], b['id']) for a, b in zip(nodes, nodes[1:])]
    return cycle('Chain', nodes, wires)


def nested():
    child = chain(242)
    for level in range(7):
        child = cycle(f'Wrapper {level}', [
            node('source', 'Source', 'input', 0),
            node('child', 'Child', 'cycle', 1, pin=graph.digest(child))
        ], [('source', 'child')], [child])
    return child


def measure(label, operation):
    timer = timeit.Timer(operation)
    count = 1
    while timer.timeit(count) < 0.025:
        count *= 2
    samples = [1000 * seconds / count for seconds in timer.repeat(7, count)]
    print(f'{label:24} {count:4} calls/batch  median {statistics.median(samples):7.3f} ms',
          ' '.join(f'{x:.3f}' for x in samples), flush=True)


def benchmark(label, g):
    original = graph.encode(g)
    intent = 'Rename node source to New label'
    preview = builder.local(g, intent)
    source = next(n for n in preview['graph']['nodes'] if n['id'] == 'source')
    assert source['label'] == 'New label' and preview['base'] == graph.digest(g)
    measure(label + ' validate', lambda: graph.validate(g))
    measure(label + ' rename', lambda: builder.local(g, intent))
    assert graph.encode(g) == original


if __name__ == '__main__':
    benchmark('small', chain(8))
    long = chain(256)
    benchmark('forward', long)
    benchmark('reverse', dict(long, nodes=long['nodes'][::-1]))
    benchmark('nested', nested())
