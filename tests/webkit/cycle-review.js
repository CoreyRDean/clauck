// The editor must validate the actual bytes and its in-memory round trip.
// Keep drafts, runs, grants and the library untouched during inspection.
const previous = JSON.stringify(graph);
const digest = '172da3267d35581c3a87cb32e14b7d3de6160d10aa665ab701e54665a6227406';
function selectFile(text, pin = digest) {
  const file = find('#cycleFile');
  const input = find('#expectedCycle');
  const files = new DataTransfer();
  files.items.add(new File([text], 'cycle.json', {type: 'application/json'}));
  file.files = files.files;
  file.dispatchEvent(new Event('change', {bubbles: true}));
  input.value = pin;
  input.dispatchEvent(new Event('input', {bubbles: true}));
}
function enter() {
  press('json');
  press('reviewCycle');
  check(find('#cycleFile'), 'No Cycle file picker');
}
const unchanged = () => check(JSON.stringify(graph) === previous && !dirty(), 'Editor changed during review');
async function expectRefusal(reason) {
  press('matchCycle');
  await until(() => find('#cycleMatch.bad') && !find('#matchCycle').disabled, reason);
  unchanged();
}
enter();
selectFile(previous, digest.slice(0, 12));
check(find('#matchCycle').disabled, 'Digest prefix accepted');
const changed = JSON.parse(previous);
changed.name += ' edited';
selectFile(JSON.stringify(changed));
await expectRefusal('Changed file accepted');

const originalFetch = window.fetch;
let calls = 0;
try {
  window.fetch = (url, options) => {
    if (String(url).includes('review-cycle') && ++calls === 2) {
      const request = JSON.parse(options.body);
      request.raw = JSON.stringify(changed);
      options = {...options, body: JSON.stringify(request)};
    }
    return originalFetch(url, options);
  };
  selectFile(previous);
  await expectRefusal('Editor round trip was not checked');
  check(calls === 2, 'Expected a second digest check');
} finally {
  window.fetch = originalFetch;
}
async function matchFile() {
  selectFile(previous);
  press('matchCycle');
  await until(() => find('#cycleDigest'), 'Expected Cycle review');
  check(find('#cycleDigest').textContent === digest, 'Wrong Cycle digest');
  unchanged();
}
await matchFile();
press('cancelCycle');
unchanged();
enter();
await matchFile();
press('adoptCycle');
check(dirty() && !locked && JSON.stringify(graph) === previous, 'Missing editable copy');
press('json');
press('reviewCycle');
check(!find('#cycleFile') && find('#source') && dirty(), 'Unsaved work at risk');
return {digest, calls};
