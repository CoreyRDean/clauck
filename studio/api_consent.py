"""Bind one expanded API request to one local decision. No standing credentials."""
import api_call
import graph
import plan_inspection as inspection
import privacy


def proposal(run, key, node, attempt, versions, values):
    """Keep expanded material out of the journal. It can be rebuilt from the inputs."""
    try:
        graph.check_aggregate(values)
        expanded = api_call.preview(node, values)
        graph.require(expanded['mock'] is False, 'A sample cannot request live approval.')
        inspection.safe_numbers(expanded)
        privacy.screen(expanded)
    except ValueError:
        return None, None, 'Check the API call URL, headers, body and starting inputs in a copy.'
    digest = graph.digest(['api-v1', run['id'], run['digest'], key, node, attempt, versions, expanded])
    return digest, expanded, None


def verify(node, result):
    """Validate the saved projection without retrieving the original response."""
    fields = node['config']['fields']
    graph.require(type(result) is dict and type(result.get('status')) is int
                  and (100 if node['config']['mock'] else 200) <= result['status'] <= 599
                  and result.get('ok') is (200 <= result['status'] < 300),
                  'Invalid API status.')
    selected = result.keys() - {'status', 'ok'}
    graph.require(selected <= fields.keys() and (not result['ok'] or selected == fields.keys())
                  and all(graph.matches(result[name], fields[name]['type']) for name in selected)
                  and len(graph.encode(result)) <= graph.LIMIT, 'Invalid API response fields or size.')
    inspection.safe_numbers(result)
    privacy.screen(result)
    return result


def sample(node, values):
    """Only for deterministic execution, rehearsal and evidence verification."""
    graph.require(node['kind'] == 'api' and node['config']['mock'] is True,
                  'A live API request needs individual approval in Studio.')

    def offline(*args, **kwargs):
        raise ValueError('Offline sample requests cannot connect to a service.')

    return verify(node, api_call.invoke(node, values, lambda: False, transport=offline))


def send(node, values, cancelled, secret):
    """Only after a durable start. Never publish transport or credential errors."""
    unknown = 'API outcome unknown. Check whether the service processed the request before retrying.'
    try:
        graph.require(graph.live_api(node), 'Invalid live API request.')
        result = api_call.invoke(node, values, cancelled, secret=secret)
    except api_call.UnknownOutcome:
        return None, unknown, True
    except ValueError:
        # The adapter only uses ordinary ValueError when it can prove no dispatch.
        return None, 'API call was not sent. Review the request and connection before retrying.', False
    except Exception:
        return None, unknown, True
    try:
        return verify(node, result), None, False
    except Exception:
        return None, unknown, True
