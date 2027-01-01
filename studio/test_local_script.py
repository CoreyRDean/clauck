"""Offline data and benign local scripts only. No adapter or run store."""
import errno
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import local_script as runner


def step(source, out='text', language='python', **settings):
    config = dict(source=source, language=language, stdin='@none', argv=[], timeout=20, maxBytes=1000000)
    config.update(settings)
    return dict(kind='program', out=out, config=config)


class LocalScript(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = home.name
        env = patch.dict(os.environ, HOME=self.home, TMPDIR=self.home, STUDIO_SENTINEL='private')
        env.start()
        self.addCleanup(env.stop)
        tmp = patch.object(tempfile, 'tempdir', self.home)
        tmp.start()
        self.addCleanup(tmp.stop)

    def tearDown(self):
        self.assertEqual(os.listdir(self.home), [])

    def test_validation_and_pre_cancel_never_start(self):
        with patch.object(runner.subprocess, 'Popen') as start:
            runner.validate(step('pass', timeout=runner.MAX_TIMEOUT), {})
            for fields in [dict(timeout=0), dict(timeout=True), dict(maxBytes=0), dict(maxBytes=True),
                           dict(maxBytes=2000001), dict(stdin='missing'), dict(argv=['bad']),
                           dict(argv='name'), dict(language='sh'), dict(extra='flag')]:
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    runner.invoke(step('pass', **fields), {'name':'input'})
            for src in ['  ', '\0', 'é'*1000001]:
                with self.assertRaises(ValueError):
                    runner.invoke(step(src), {})
            with self.assertRaisesRegex(ValueError, 'Cancelled'):
                runner.invoke(step('pass'), {}, cancelled=lambda:True)
            with self.assertRaisesRegex(ValueError, 'stdin'):
                runner.invoke(step('pass', argv=['input']), {'input':'a\0b'})
            start.assert_not_called()

    def test_bash_arguments_are_literal_and_preserve_order(self):
        script = step('printf "%s\\n" "$@"\n/bin/cat', language='bash', stdin='raw',
                      argv=['value', 'map', 'value', 'bool', 'empty'])
        value = '-n; $(printf altered) "\' *?\nline 2'
        data = dict(value=value, map={'z':False,'a':['é']}, bool=True, empty='', raw='🧭\r\n\0')
        self.assertEqual(runner.invoke(script, data),
                         value + '\n{"a":["é"],"z":false}\n' + value + '\ntrue\n\n🧭\r\n\0')

    def test_python_stdio_and_environment(self):
        script = step('''import json, os, sys
print(json.dumps([json.load(sys.stdin), sys.argv[1:], os.getenv("STUDIO_SENTINEL"),
                  os.path.samefile(os.getcwd(), os.getenv("HOME")),
                  os.path.samefile(os.getcwd(), os.getenv("TMPDIR"))]))''',
                      'array', stdin='@all', argv=['value','payload','value'])
        data = dict(value='🦀\n', payload=[False,3])
        self.assertEqual(runner.invoke(script, data), [data,['🦀\n','[false,3]','🦀\n'],None,True,True])

    def test_named_json_and_empty_stdin(self):
        code = 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())'
        self.assertEqual(runner.invoke(step(code), {'x':'test'}), '')
        self.assertEqual(runner.invoke(step(code,'object',stdin='x'), {'x':{'b':3}}), {'b':3})
        self.assertEqual(runner.invoke(step(code,stdin='x'), {'x':' \r\nLine 2\r\n\n'}), ' \r\nLine 2\r\n\n')

    def test_strict_stdout_type_and_encoding(self):
        for kind, result in [('boolean',False),('number',-2.5),('array',[1]),('object',{'x':'🧪'})]:
            with self.subTest(kind=kind):
                value = runner.invoke(step('print(' + repr(json.dumps(result)) + ')', kind), {})
                self.assertIs(type(value), type(result))
                self.assertEqual(value, result)
        for kind, text in [('number','true'),('boolean','1'),('array','[1e999]'),('object','{"x":1,"x":1}'),
                           ('object','null'), ('number','NaN'), ('number','2 3'),('array','["\\ud800"]')]:
            with self.subTest(kind=kind, text=text), self.assertRaisesRegex(ValueError, 'JSON'):
                runner._parse(text.encode(), kind)
        with self.assertRaisesRegex(ValueError, 'JSON.*sample warning'):
            runner.invoke(step('printf "sample warning" >&2; printf "bad"', 'number', 'bash'), {})
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            runner.invoke(step('import os; os.write(1,bytes([255]))'), {})

    def test_concurrent_input_output_and_early_input_close(self):
        data = dict(x='a'*400000)
        code = '''import sys
sys.stdout.write("b"*200000)
sys.stderr.write("c"*50000)
sys.stdout.write(sys.stdin.read())'''
        self.assertEqual(runner.invoke(step(code, stdin='x'), data), 'b'*200000 + data['x'])
        self.assertEqual(runner.invoke(step('print("ok")', stdin='x'), data), 'ok\n')

    def test_stderr_nonzero_and_output_bounds(self):
        with self.assertRaisesRegex(ValueError, 'status 17.*sample error'):
            runner.invoke(step('printf "sample error" >&2; exit 17', language='bash'), {})
        with self.assertRaisesRegex(ValueError, 'status 1.*sample exception'):
            runner.invoke(step('raise ValueError("sample exception")'), {})
        self.assertEqual(runner.invoke(step('printf "é"',language='bash',maxBytes=2),{}),'é')
        with self.assertRaisesRegex(ValueError, 'stdout exceeded'):
            runner.invoke(step('printf "é"',language='bash',maxBytes=1),{})
        with self.assertRaisesRegex(ValueError, 'stderr exceeded') as failure:
            runner.invoke(step('import sys; sys.stderr.write("x"*200000)'), {})
        self.assertLess(len(str(failure.exception)), 240)

    def test_timeout_and_live_cancellation(self):
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, 'Timed out'):
            runner.invoke(step('/bin/sleep 10 & wait',language='bash',timeout=1), {})
        self.assertLess(time.monotonic() - start, 5)
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, 'Cancelled'):
            runner.invoke(step('exec 1>&- 2>&-; /bin/sleep 10',language='bash'),
                          {}, cancelled=lambda:time.monotonic() - start > 0.15)
        self.assertLess(time.monotonic() - start, 4)

    def test_argument_advice_on_system_limit(self):
        with patch.object(runner.subprocess, 'Popen', side_effect=OSError(errno.E2BIG,'Too big')):
            with self.assertRaisesRegex(ValueError,'stdin'):
                runner.invoke(step('pass', argv=['x']), {'x':'short'})
