"""Synthetic requests only. All tests prohibit DNS, sockets and outbound HTTP."""
import copy
import json
import unittest
from unittest.mock import Mock, patch

import api_call as api


def node(**options):
    cfg = dict(method='GET', url='https://catalog.example.test/items/{item}', headers={},
               body='', auth='', fields={'itemId':dict(path='/id', type='text')},
               timeout=30, maxBytes=1048576, mock=True, sample=dict(status=200, body=dict(id='M-42')))
    cfg.update(options)
    return dict(kind='api', out='object', config=cfg)


INPUT = {'item':'mint'}
TOKEN = 'synthetic.fixture-only+/=='
RUN = lambda: False


class Cases(unittest.TestCase):
    def setUp(self):
        for target in ('socket.getaddrinfo', 'socket.socket', 'socket.create_connection',
                       'http.client.HTTPConnection.connect'):
            guard = patch(target, side_effect=AssertionError('Unexpected network'))
            self.addCleanup(guard.stop)
            guard.start()

    def invalid(self, n, ports=None):
        with self.assertRaises(ValueError) as error:
            api.validate(n, {'item':'text'} if ports is None else ports)
        self.assertNotIsInstance(error.exception, api.UnknownOutcome)

    def test_defaults_and_offline_rehearsal(self):
        n = node()
        api.validate(n, {'item':'text'})
        self.assertEqual(api.required_ports(n), {'item'})
        self.assertEqual(api.preview(n,INPUT), dict(method='GET',url='https://catalog.example.test/items/mint',
                         headers={},body=None,auth='',timeout=30,maxBytes=1048576,mock=True))
        send = Mock(side_effect=AssertionError('Mock consulted transport'))
        for auth in ('', 'bearer'):
            n['config']['auth'] = auth
            self.assertEqual(api.invoke(n,INPUT,RUN,transport=send),dict(status=200,ok=True,itemId='M-42'))
            with self.assertRaises(ValueError):
                api.invoke(n,INPUT,RUN,secret=TOKEN,transport=send)
        send.assert_not_called()

    def test_mapped_request_and_unused_wire(self):
        n = node(url='https://catalog.example.test/v{version}/items/{item}?color={color}&active={active}',
                 method='PATCH', body='payload',headers={'X-Trace':'job-{trace}'})
        inputs = dict(version=3,item='café/a &?%#',color='sea + sky',active=False,trace='fixture',
                      payload={'quantity':2,'parts':[True,None,'雪']}, previous=['unused'])
        self.assertEqual(api.required_ports(n),set(inputs)-{'previous'})
        req = api.preview(n,inputs)
        self.assertEqual(req['url'], 'https://catalog.example.test/v3/items/caf%C3%A9%2Fa%20%26%3F%25%23'
                         '?color=sea%20%2B%20sky&active=false')
        self.assertEqual(req['headers'], {'X-Trace':'job-fixture','Content-Type':'application/json'})
        self.assertEqual(req['body'],inputs['payload'])
        req['body']['quantity']=3
        self.assertEqual(inputs['payload']['quantity'],2)
        fixed = node(url='https://catalog.example.test/items',fields={})
        self.assertEqual(api.required_ports(fixed),set())
        self.assertEqual(api.invoke(fixed,dict(sequence=0),RUN),dict(status=200,ok=True))

    def test_injected_send_once_and_ephemeral_bearer(self):
        n = node(mock=False,method='POST',auth='bearer',body='payload')
        inputs = dict(item='mint',payload={'count':1,'ordered':False})
        original = copy.deepcopy((n,inputs))
        captured = []
        def send(req,body,cancelled):
            self.assertFalse(cancelled())
            self.assertEqual(req['headers']['Authorization'],'Bearer '+TOKEN)
            self.assertEqual(body,b'{"count":1,"ordered":false}')
            captured.append(req)
            return 201,b'{"id":"O-1","raw":"unselected"}'
        self.assertEqual(api.invoke(n,inputs,RUN,secret=TOKEN,transport=send),
                         dict(status=201,ok=True,itemId='O-1'))
        self.assertEqual(len(captured),1)
        self.assertNotIn(TOKEN,json.dumps(captured))
        self.assertNotIn(TOKEN,json.dumps(api.preview(n,inputs)))
        self.assertEqual((n,inputs),original)

    def test_all_methods_and_json_scalars(self):
        for method in ('GET','POST','PUT','PATCH','DELETE'):
            for value in (False,0,'',[],{'nested':1}):
                n = node(mock=False,method=method,body='' if method=='GET' else 'payload',fields={})
                send = Mock(return_value=(204,b''))
                output = api.invoke(n,dict(item='one',payload=value),RUN,transport=send)
                self.assertEqual(output,dict(status=204,ok=True))
                body = send.call_args.args[1]
                if method=='GET':
                    self.assertIsNone(body)
                else:
                    self.assertEqual(json.loads(body),value)

    def test_strict_configuration(self):
        for bad in (dict(method='TRACE'),dict(method='get'),dict(timeout=True),dict(timeout=1.5),
                    dict(timeout=0),dict(maxBytes=0),dict(maxBytes=True),dict(mock=1),dict(auth='basic'),
                    dict(other='ignored'),dict(body='item'),dict(method='POST',body='unwired'),
                    dict(sample=dict(status=True,body={})),dict(sample=dict(status=600,body={})),
                    dict(sample=dict(status=201)),dict(sample=dict(status=100,body=float('nan'))),
                    dict(sample=dict(status=200,body=(1,2))),dict(fields=[]),dict(headers=[])):
            with self.subTest(bad=bad):
                self.invalid(node(**bad))
        self.invalid(dict(node(),out='text'))
        self.invalid(dict(node(),kind='script'))
        self.invalid(node(),{})
        self.invalid(node(),{'item':'object'})
        self.invalid(node(),{'item':'array'})
        self.invalid(node(headers={'X-Label':'{item}'}),{'item':'number'})
        self.invalid(node(headers={'X-Label':'{other}'}))
        self.invalid(node(),{'item':'text','no space':'number'})

    def test_fixed_authority_and_placeholder_syntax(self):
        for url in ('http://example.test/p','https://{item}.example.test/p','https://example.test:{item}/',
                    'https://user:pass@example.test/p','https://example.test/p#fragment','//example.test/p',
                    'https://example.test/p?{item}=value','https://example.test/p?tag={missing}',
                    'https://example.test/path/{broken','https://example.test/path/{}',
                    'https://example.test/../p','https://example.test/%2E%2e/p','https://example.test/%zz',
                    'https://example.test/line\r\nnext','https://example.test\\@other.example.test/',
                    'https://localhost/items','https://127.0.0.1/path','https://[::1]/path',
                    'https://example.test:8443/p','https://example.test/p?api%5Fkey=fixture',
                    'https://example.test/p?access_token={item}'):
            with self.subTest(url=url):
                self.invalid(node(url=url))
        for unsafe in ('.','..'):
            with self.assertRaises(ValueError):
                api.preview(node(),{'item':unsafe})
        with self.assertRaises(ValueError):
            api.preview(node(url='https://example.test/path/{item}/{item}'),{'item':'x'*1100000})

    def test_header_and_secret_boundaries(self):
        for key in ('Authorization','proxy-Authorization','X-API-Key','X_auth_token','Cookie',
                    'Set-Cookie','Host','Connection','Content-Length','Transfer-Encoding',
                    'Proxy-Connection','X-Forwarded-Host','x-http-method-override','Bad Header','Test:'):
            with self.subTest(key=key):
                self.invalid(node(headers={key:'fixture'}))
        for headers in ({'X-Test':'line\r\nunsafe'},{'X-Test':'{missing}'},{'X-Test':False},
                        {'X-Test':'one','x-test':'two'},{'X-Test':'Bearer '+TOKEN}):
            self.invalid(node(headers=headers))
        self.invalid(node(sample=dict(status=200,body={'password':'obvious-fixture'})))
        with self.assertRaises(ValueError):
            api.preview(node(headers={'X-Test':'{item}'}),dict(item='header\nnext'))
        with self.assertRaises(ValueError):
            api.preview(node(method='POST',body='payload'),dict(item='a',payload={'apiKey':'example'}))
        for secret in ('',' ', 'two words','bad\r\ntext','Bearer '+TOKEN,True,{}):
            with self.assertRaises(ValueError):
                api.validate_secret(node(mock=False,auth='bearer'),secret)
        api.validate_secret(node(mock=False,auth='bearer'),TOKEN)
        with self.assertRaises(ValueError):
            api.validate_secret(node(mock=False),TOKEN)

    def test_pointer_projection_and_types(self):
        body = {'a/b':{'~key':[{'':True}],'0':2},'~1':'escaped','arr':[0],'hidden':'not selected'}
        fields = {'empty':dict(path='/a~1b/~0key/0/',type='boolean'),
                  'zero':dict(path='/a~1b/0',type='number'), 'tilde':dict(path='/~01',type='text'),
                  'whole':dict(path='',type='object'),'list':dict(path='/arr',type='array')}
        n = node(sample=dict(status=202,body=body),fields=fields)
        out = api.invoke(n,INPUT,RUN)
        self.assertEqual(out,dict(status=202,ok=True,empty=True,zero=2,tilde='escaped',whole=body,list=[0]))
        out['whole']['arr'].append(3)
        self.assertEqual(body['arr'],[0])
        for key,field in [('ok',dict(path='',type='object')),('status',dict(path='',type='object')),
                          ('__proto__',dict(path='',type='object')),('bad',dict(path='id',type='text')),
                          ('bad',dict(path='/x~2y',type='number')),('bad',dict(path='/x~',type='text')),
                          ('bad',dict(path='/ok',type='bool')),('bad',dict(path=''))]:
            self.invalid(node(fields={key:field}))
        for pointer in ('/arr/01','/arr/-','/arr/-1','/arr/99','/arr/'+('1'*2000)):
            with self.assertRaises(ValueError) as exc:
                api.invoke(node(sample=dict(status=200,body=body),
                                fields={'one':dict(path=pointer,type='number')}),INPUT,RUN)
            self.assertNotIsInstance(exc.exception,api.UnknownOutcome)

    def test_status_projection_and_no_redirect(self):
        for status,raw in ((302,b''),(401,b'not JSON'),(429,b'{"message":"slow"}'),(500,b'{}')):
            send = Mock(return_value=(status,raw))
            self.assertEqual(api.invoke(node(mock=False),INPUT,RUN,transport=send),dict(status=status,ok=False))
            send.assert_called_once()
        self.assertEqual(api.invoke(node(sample=dict(status=409,body={'id':'duplicate'})),INPUT,RUN),
                         dict(status=409,ok=False,itemId='duplicate'))

    def test_only_return_usable_fields_on_http_error(self):
        send = Mock(return_value=(422,b'{"id":null}'))
        self.assertEqual(api.invoke(node(mock=False),INPUT,RUN,transport=send),dict(status=422,ok=False))
        for status, raw in ((202, b''), (200, b'no data')):
            self.assertEqual(api.invoke(node(mock=False,fields={}), INPUT, RUN,
                                       transport=Mock(return_value=(status,raw))),dict(status=status,ok=True))

    def test_reject_echoed_json_scalars_but_not_fixed_http_metadata(self):
        for secret, kind, value in [('785450123', 'number', 785450123), ('false','boolean',False),
                                    ('null','array',[None]), ('785450123','object',{'ids':[785450123]})]:
            n = node(mock=False, auth='bearer', fields={'echo':dict(path='/id',type=kind)})
            send = Mock(return_value=(200,json.dumps({'id':value}).encode()))
            with self.assertRaises(api.UnknownOutcome):
                api.invoke(n, INPUT, RUN, secret=secret, transport=send)
        for token in ('200','true'):
            result = api.invoke(node(mock=False,auth='bearer'), INPUT, RUN, secret=token,
                                transport=Mock(return_value=(200,b'{"id":"fine"}')))
            self.assertEqual(result, dict(status=200,ok=True,itemId='fine'))

    def test_sanitized_uncertain_after_possible_send(self):
        n=node(mock=False,auth='bearer')
        for answer in ((200,b''),(200,b'null'),(200,b'not JSON'),(200,b'{"id":false}'),
                       (200,b'{"id":"A","id":"B"}'),(200,b'{"id":"ok","x":1e999}'),
                       (200,b'{"id":"\\ud800"}'),(200,b'{"id":"\xff"}'),(600,b'{}'),
                       (200,json.dumps(dict(id=TOKEN)).encode()),(200,b'{"id":"synthetic.fixture-only%2B%2F%3D%3D"}'),
                       (200,json.dumps(dict(id='Bearer '+TOKEN)).encode()),(200,b'{"id":"x"}' + b' '*1048576),
                       TimeoutError(TOKEN),OSError('server rejected '+TOKEN),ValueError(TOKEN)):
            send = Mock(side_effect=answer) if isinstance(answer,Exception) else Mock(return_value=answer)
            with self.assertRaises(api.UnknownOutcome) as result:
                api.invoke(n,INPUT,RUN,secret=TOKEN,transport=send)
            self.assertNotIn(TOKEN,str(result.exception))
            self.assertIsNone(result.exception.__context__)
            send.assert_called_once()

    def test_cancel_before_and_after(self):
        send = Mock()
        with self.assertRaises(ValueError) as exc:
            api.invoke(node(mock=False),INPUT,lambda:True,transport=send)
        self.assertNotIsInstance(exc.exception,api.UnknownOutcome)
        send.assert_not_called()
        stop=[]
        def delayed(*_):
            stop.append(True)
            return 200, b'{"id":"done"}'
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,lambda:bool(stop),transport=delayed)

    def test_fixture_size_and_aggregate_output(self):
        n=node(maxBytes=10)
        with self.assertRaises(ValueError) as exc:
            api.invoke(n,INPUT,RUN)
        self.assertNotIsInstance(exc.exception,api.UnknownOutcome)
        repeated = {f'field{i}':dict(path='/id',type='text') for i in range(128)}
        with self.assertRaises(ValueError):
            api.invoke(node(fields=repeated,sample=dict(status=200,body=dict(id='x'*50000))),INPUT,RUN)


class Channel(unittest.TestCase):
    """Drive the HTTPS request path without constructing any real sockets."""

    def setUp(self):
        from unittest.mock import MagicMock
        import https_broker as https
        for target in ('socket.getaddrinfo','socket.socket','socket.create_connection',
                       'http.client.HTTPConnection.connect'):
            guard = patch(target, side_effect=AssertionError('Unexpected network'))
            self.addCleanup(guard.stop)
            guard.start()
        self.channel = MagicMock()
        self.http = self.channel.http
        self.reply = self.http.getresponse.return_value.__enter__.return_value
        self.reply.status = 200
        self.reply.read.return_value = b'{"id":"R-1"}'
        self.reply.getheaders.return_value = [('Content-Length','12')]
        self.channel.alive.return_value = True
        self.resolve = Mock(return_value=['8.8.8.8'])
        self.dial = Mock(return_value=self.channel)
        for key, replacement in [('resolve',self.resolve),('dial',self.dial)]:
            p = patch.object(https,key,replacement)
            self.addCleanup(p.stop)
            p.start()

    def test_pinned_public_https_no_ambient_headers(self):
        n=node(url='https://Catalog.example.test:443/path/{item}?q={q}',method='PUT',
               mock=False,auth='bearer',body='payload',headers={'X-Label':'fixture'})
        req=dict(item='a#b',q='a&b',payload={'hello':'world'})
        self.assertTrue(api.invoke(n,req,RUN,secret=TOKEN)['ok'])
        self.assertEqual(self.resolve.call_args.args[0],'catalog.example.test.')
        self.assertEqual(self.dial.call_args.args[:2],('catalog.example.test','8.8.8.8'))
        self.http.putrequest.assert_called_once_with('PUT','/path/a%23b?q=a%26b',skip_accept_encoding=True)
        self.assertEqual(dict(c.args for c in self.http.putheader.call_args_list),
                         {'X-Label':'fixture','Authorization':'Bearer '+TOKEN,
                          'Content-Type':'application/json','Content-Length':'17'})
        self.http.endheaders.assert_called_once_with(b'{"hello":"world"}')
        self.reply.read.assert_called_once_with(1048577)
        self.channel.close.assert_called_once()

    def test_refuse_mixed_nonpublic_dns(self):
        self.resolve.return_value=['8.8.8.8','127.0.0.1']
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,RUN)
        self.dial.assert_not_called()

    def test_no_redirect_or_header_output(self):
        self.reply.status = 307
        self.reply.getheaders.return_value=[('Location','https://other.example.test/path'),
                                            ('Set-Cookie','synthetic-only')]
        self.reply.read.return_value=b''
        result = api.invoke(node(mock=False),INPUT,RUN)
        self.assertEqual(result,dict(status=307,ok=False))
        self.resolve.assert_called_once()
        self.dial.assert_called_once()
        self.http.endheaders.assert_called_once_with(None)
        self.http.putheader.assert_not_called()
        self.channel.close.assert_called_once()

    def test_untrusted_reply_framing(self):
        for headers in [[('Content-Length','13')],[('Content-Length','not a number')],
                        [('Content-Length','12'),('Content-Length','12')],
                        [('Content-Length','12'),('Transfer-Encoding','chunked')],
                        [('Content-Length','2'),('Transfer-Encoding','unsupported')],
                        [('Content-Encoding','gzip')],[('Content-Length','3000000')]]:
            with self.subTest(headers=headers):
                self.reply.getheaders.return_value=headers
                with self.assertRaises(api.UnknownOutcome):
                    api.invoke(node(mock=False),INPUT,RUN)
        self.assertEqual(self.channel.close.call_count,7)

    def test_pin_and_interrupt_on_cancel(self):
        import threading
        started = threading.Event()
        interrupted = threading.Event()
        def read(limit):
            started.set()
            if not interrupted.wait(2):
                raise AssertionError('A cancelled response remained blocked')
            raise TimeoutError('incomplete')
        self.reply.read.side_effect = read
        self.channel.interrupt.side_effect = interrupted.set
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,started.is_set)
        self.assertTrue(interrupted.is_set())
        self.channel.close.assert_called_once()

    def test_disconnected_or_cancelled_during_dial(self):
        self.channel.alive.return_value=False
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,RUN)
        self.http.putrequest.assert_not_called()
        self.assertEqual(self.channel.close.call_count,1)
        self.channel.alive.return_value=True
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,lambda:self.dial.call_count>=2)
        self.http.putrequest.assert_not_called()
        self.assertEqual(self.channel.close.call_count,2)

    def test_actual_http_framing_through_memory_only_socket(self):
        import http.client
        import io

        class MemorySocket:
            def __init__(self):
                self.data = bytearray()

            def settimeout(self, timeout):
                self.timeout = timeout

            def sendall(self, data):
                self.data.extend(data)

            def makefile(self, *args):
                return io.BytesIO(b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n'
                                  b'Connection: close\r\n\r\nc\r\n{"id":"R-1"}\r\n0\r\n\r\n')

            def close(self):
                pass

        conn = http.client.HTTPConnection('catalog.example.test',443)
        stream = MemorySocket()
        conn.sock = stream
        conn.auto_open = 0
        self.channel.http = conn
        result = api.invoke(node(mock=False,method='POST',body='payload'),
                            dict(item='a b',payload=['雪',2]),RUN)
        self.assertEqual(result['itemId'],'R-1')
        head, raw = bytes(stream.data).split(b'\r\n\r\n',1)
        self.assertEqual(raw,'["雪",2]'.encode())
        self.assertEqual(head.split(b'\r\n'),[b'POST /items/a%20b HTTP/1.1',
                         b'Host: catalog.example.test:443', b'Content-Type: application/json',
                         b'Content-Length: '+str(len(raw)).encode()])
        self.assertGreater(stream.timeout,0)
        self.assertLessEqual(stream.timeout,30)


class Boundaries(unittest.TestCase):
    def test_no_saved_credential_aliases(self):
        for n in [node(headers={'X-Trace':'Basic fixture-only'}),
                  node(headers={'X-Trace':'Bearer {item}'}),
                  node(fields={'message':dict(path='/account/access_token',type='text')}),
                  node(fields={'message':dict(path='/password',type='text')}),
                  node(url='https://example.test/path?token=synthetic-only'),
                  node(url='https://example.test/path?api-key=synthetic-only')]:
            with self.subTest(n=n),self.assertRaises(ValueError):
                api.validate(n,{'item':'text'})

    def test_bearer_cannot_leak_as_content(self):
        send = Mock(return_value=(200,b'{"id":"ok"}'))
        for n, inputs in [(node(mock=False,auth='bearer'),dict(item=TOKEN)),
                          (node(mock=False,auth='bearer',headers={'X-Label':'{name}'}),dict(item='x',name=TOKEN)),
                          (node(mock=False,auth='bearer',method='POST',body='payload'),
                           dict(item='x',payload={'nested':[TOKEN]}))]:
            with self.assertRaises(ValueError) as err:
                api.invoke(n,inputs,RUN,secret=TOKEN,transport=send)
            self.assertNotIsInstance(err.exception,api.UnknownOutcome)
            self.assertNotIn(TOKEN,str(err.exception))
        send.assert_not_called()

    def test_transport_cannot_widen_selection_mid_call(self):
        n=node(mock=False)
        def send(req,body,cancelled):
            n['config']['fields'].update(other=dict(path='/other',type='text'))
            return 200,b'{"id":"ok","other":"not selected"}'
        self.assertEqual(api.invoke(n,INPUT,RUN,transport=send),dict(status=200,ok=True,itemId='ok'))

    def test_total_deadline_also_checked_after_transport(self):
        clock = [10]
        def send(req,body,cancelled):
            clock[0] += 2
            self.assertTrue(cancelled())
            return 200,b'{"id":"late reply"}'
        with patch('api_call.time.monotonic',side_effect=lambda:clock[0]):
            with self.assertRaises(api.UnknownOutcome):
                api.invoke(node(mock=False,timeout=1),INPUT,RUN,transport=send)

    def test_unsafe_numbers_never_rounded_in_operator_view(self):
        huge = 9007199254740993
        with self.assertRaises(ValueError):
            api.preview(node(method='POST',body='payload'),dict(item='x',payload={'id':huge}))
        send = Mock(return_value=(200,b'{"id":9007199254740993}'))
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False,fields={'id':dict(path='/id',type='number')}),INPUT,RUN,transport=send)

    def test_common_credential_parameters_and_transport_aliases(self):
        for key in ('X-Auth-Key','X-Bearer-Token-Data','Authentication-Info','X-Secret-Field',
                    'X-Session-ID','X_FoRwArDeD_Host','Proxy_Authorization','X-API-Key-V2'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                api.validate(node(headers={key:'fixture'}),{'item':'text'})
        with self.assertRaises(ValueError):
            api.validate_secret(node(mock=False,auth='bearer'),'a' * 2_000_000)

    def test_bounded_repeated_input_rejected_before_serialization(self):
        value = {'data':'a' * 1100000}
        values = dict(item='x',first=value,second=value)
        encode = api.graph.encode
        def checked(obj):
            self.assertIsNot(obj,values)
            return encode(obj)
        with patch.object(api.graph,'encode',checked),self.assertRaises(ValueError):
            api.preview(node(),values)

    def test_normal_keys_and_undeclared_metadata(self):
        n = node(fields={'key':dict(path='/key',type='text')},
                 sample=dict(status=200,body={'key':'experiment'}))
        self.assertEqual(api.invoke(n,INPUT,RUN),dict(key='experiment',status=200,ok=True))
        n['config']['mock']=False
        reply = b'{"key":"experiment","other":"undeclared","access_token":"synthetic-only"}'
        self.assertEqual(api.invoke(n,INPUT,RUN,transport=Mock(return_value=(200,reply))),
                         dict(key='experiment',status=200,ok=True))

    def test_public_host_and_static_output_keys_are_not_credential_echoes(self):
        for secret in ('test','ok','status'):
            with self.subTest(secret=secret):
                send = Mock(return_value=(200,b'{"id":"result"}'))
                result = api.invoke(node(mock=False,auth='bearer'), INPUT, RUN, secret=secret, transport=send)
                self.assertEqual(result,dict(status=200,ok=True,itemId='result'))

    def test_informational_http_reply_does_not_establish_a_final_result(self):
        send = Mock(return_value=(103,b''))
        with self.assertRaises(api.UnknownOutcome):
            api.invoke(node(mock=False),INPUT,RUN,transport=send)
        send.assert_called_once()
