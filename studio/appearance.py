"""Workspace appearance belongs to the user, outside every graph and package."""
import os
import stat

import graph
import retention


def validate(choice):
    graph.shape(choice, 'mode accent contrast motion', 'Appearance')
    graph.require(choice['mode'] in ('Dark', 'Light', 'System') and
                  choice['accent'] in ('Orange', 'Cobalt', 'Lagoon', 'Iris', 'Rose') and
                  type(choice['motion']) is bool and type(choice['contrast']) is bool,
                  'Choose one of the available themes.')
    return choice


def read(home):
    path = home / 'appearance.json'
    if not os.path.lexists(path):
        return None
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if stat.S_ISREG(info.st_mode) and info.st_size < 1024 and info.st_uid == os.getuid():
                return validate(graph.loads(stream.read(1024)))
    except (OSError, TypeError, ValueError, RecursionError):
        # A broken preference must never prevent access to a graph or run.
        return None


def save(home, data):
    retention.atomic(home / 'appearance.json', graph.encode(validate(data)))
    return dict(appearance=read(home))
