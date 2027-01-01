"""Exercise the Mac picker boundary with synthetic URLs and an in-memory JS context."""
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest


@unittest.skipUnless(platform.system() == 'Darwin' and os.environ.get('CLAUCK_TEST_PICKER') == '1',
                     'Set CLAUCK_TEST_PICKER=1 on macOS to compile the picker checks')
class SourcePickerTest(unittest.TestCase):
    def test_callback(self):
        source = Path(__file__).with_name('mac').joinpath('Main.swift').read_text()
        library, marker, _ = source.partition('\n@main\nenum ClauckStudioMain')
        self.assertTrue(marker)
        self.assertTrue('add(self, name: "studioSources")' in library)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'main.swift'
            path.write_text(library + PROBE)
            env = dict(HOME=folder, PATH='/usr/bin:/bin', TMPDIR=folder)
            subprocess.run(['/usr/bin/xcrun', 'swiftc', '-swift-version', '5', '-target',
                            platform.machine() + '-apple-macos14.0', '-module-cache-path',
                            folder + '/modules', str(path), str(Path(__file__).resolve().parent / 'mac/Icon.swift'), '-o', folder + '/probe'],
                           env=env, check=True)
            subprocess.run([folder + '/probe'], env=env, check=True)


PROBE = r"""
import JavaScriptCore
var renders = Set<Data>()
for mode in ["Light", "Dark"] {
    for accent in StudioMark.Accent.allCases {
        let payload = ["accent":accent.rawValue, "scheme":mode]
        let mark = StudioMark(payload)!
        precondition(mark.dark == (mode == "Dark") && mark.accent == accent)
        let data = mark.bitmap(128)!.representation(using:.png,properties:[:])!
        precondition(renders.insert(data).inserted)
    }
}
precondition(renders.count == 10)
for bad: Any in ["Blue", ["scheme":"Dark"], ["accent":"Orange","scheme":"System"],
                 ["accent":"Rose","scheme":"Dark","url":"unused"], ["accent":"Flame","scheme":"Dark"]] {
    precondition(StudioMark(bad) == nil)
}
let root = "http://127.0.0.1:51511/"
let origin = URL(string: root + "#temporary")!
let page = URL(string: root)!
let callback = "picker-123"
let body = ["id": callback]
for bad: Any in ["malformed", ["id": ""], ["id": 4], ["id": String(repeating: "x", count: 129)],
                 ["id": callback, "path": "/synthetic/extra"]] {
    precondition(SourcePicker(body: bad, origin: origin, page: page) == nil)
}
let request = SourcePicker(body: body, origin: origin, page: page)!
let js = JSContext()!
js.evaluateScript("var window = this, result = null; window.SourceReferences = {picked: (...args) => result = args}")
let deliver = js.evaluateScript("(function(callbackId,ticket,editor){\(SourcePicker.script)})")!
let paths = ["/synthetic/report.zip", "/synthetic/research 2.zip", "/synthetic/repository",
             "/synthetic/雪');result='broken';('.md"]
let urls = paths.map { URL(fileURLWithPath: $0, isDirectory: $0.hasSuffix("repository")) }
func check(_ href: String, _ ticket: String, delivered: Bool = true) {
    js.evaluateScript("result = null")
    js.setObject(["href": href], forKeyedSubscript: "location" as NSString)
    let args = request.arguments(ticket)
    precondition(Set(args.keys) == Set(["callbackId", "ticket", "editor"]))
    precondition(args["editor"] as? String == root)
    _ = deliver.call(withArguments: [args["callbackId"]!, args["ticket"]!, args["editor"]!])
    precondition(js.exception == nil)
    let result = js.objectForKeyedSubscript("result")!
    if delivered {
        precondition(result.toArray() as? [String] == [callback, ticket])
    } else { precondition(result.isNull) }
}
func selectionTicket(_ selection: [URL]) -> String {
    let chosen = request.selection(selection)!
    precondition(chosen.ticket.utf8.count == 32)
    precondition(chosen.ticket.allSatisfy { "0123456789abcdef".contains($0) })
    precondition(chosen.line.count <= 16384 && chosen.line.last == 10)
    precondition(!chosen.line.dropLast().contains(10))
    let payload = try! JSONSerialization.jsonObject(with: chosen.line) as! [String: Any]
    precondition(Set(payload.keys) == Set(["ticket", "paths"]))
    precondition(payload["ticket"] as? String == chosen.ticket)
    precondition(payload["paths"] as? [String] == selection.map(\.path))
    return chosen.ticket
}
let pipe = Pipe()
let line = request.selection(urls)!.line
precondition(SourcePicker.send(line, to: pipe))
precondition(pipe.fileHandleForReading.readData(ofLength: line.count) == line)
try! pipe.fileHandleForReading.close()
precondition(!SourcePicker.send(line, to: pipe))
try! pipe.fileHandleForWriting.close()
let ticket = selectionTicket(urls)
precondition(selectionTicket(urls) != ticket)
check(root, ticket)
check(root, "")
check(root, "error")
let eight = urls + (1...4).map { URL(fileURLWithPath: "/synthetic/\($0).md", isDirectory: false) }
check(root, selectionTicket(eight))
precondition(request.selection(eight + [URL(fileURLWithPath: "/synthetic/ninth", isDirectory: false)]) == nil)
precondition(request.selection([]) == nil)
let longest = String(repeating: "/" + String(repeating: "雪", count: 42) + "x", count: 8)
precondition(longest.utf8.count == 1024)
check(root, selectionTicket([URL(fileURLWithPath: longest, isDirectory: false)]))
precondition(request.selection([URL(fileURLWithPath: longest + "a", isDirectory: false)]) == nil)
for bad in ["file:///Volumes/drive/doc", "file:///Network/server/doc", "file://example.invalid/doc", "https://example.invalid/a", "file:///synthetic/a?b",
            "file:///synthetic/a#b", "file:///synthetic/a%0Ab", "file:///synthetic/a%0Db"] {
    precondition(request.selection(urls + [URL(string: bad)!]) == nil)
}
for other in [root + "other", root + "?query", root + "#temporary", "http://localhost:51511/", "http://127.0.0.1:51512/", "https://example.invalid/"] {
    precondition(SourcePicker(body: body, origin: origin, page: URL(string: other)) == nil)
    check(other, ticket, delivered: false)
}
"""
