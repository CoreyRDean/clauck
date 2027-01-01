// Exercise the preview only. The fixture must start with an empty schedule list.
await command('Schedules');
await until(() => find('#sc-new'), 'Schedules did not load');
check(find('#scheduleWorkspace .sc-empty'), 'Expected an empty schedule list');
press('sc-new');
await until(() => find('#sc-preview'), 'Schedule editor did not open');

function editTrigger(id, value) {
  const input = find('#sc-' + id);
  check(input && !input.disabled && input.getClientRects().length, 'Unavailable field ' + id);
  input.value = value;
  check(input.value === value, 'Field rejected ' + id);
  input.dispatchEvent(new Event('input', {bubbles: true}));
}

const preview = find('#sc-preview');
const times = () => Array.from(preview.querySelectorAll('span'), span => span.textContent);
check(!find('#sc-automatic').checked, 'Automatic runs should start disabled');
editTrigger('zone', 'UTC');
editTrigger('time', '09:00');
await until(() => times().length === 3, 'Daily preview did not load');
const daily = times();
check(new Set(daily).size === 3, 'Expected three distinct days');

editTrigger('kind', 'cron');
editTrigger('cron', '60 9 * * *');
await until(() => preview.textContent.includes('cron value outside 0-59: 60'),
            'Invalid minute did not produce the range error');
const invalid = preview.textContent;
check(!times().length, 'Invalid cron retained stale times');

const start = Date.now();
editTrigger('cron', '59 9 * * *');
await until(() => times().length === 3, 'Correcting the minute did not restore the preview');
const recovered = times();
const end = Date.now();
const day = 86400000;
function expectedAt(now) {
  const date = new Date(now);
  date.setUTCHours(9, 59, 0, 0);
  const first = date.getTime() + (date.getTime() <= now ? day : 0);
  return [0, 1, 2].map(offset => new Date(first + day * offset).toLocaleString(undefined, {
    timeZone: 'UTC', weekday: 'short', year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short'
  }));
}
// The requested minute can begin while the preview is in flight.
check([start, end].some(now => expectedAt(now).every((text, i) => text === recovered[i])),
      'Expected three consecutive days at 09:59 UTC');
check(!find('#sc-automatic').checked, 'Editing the preview enabled automatic runs');

press('sc-cancel');
await until(() => find('#sc-refresh') && find('#scheduleWorkspace .sc-empty'),
            'Cancel did not return to the empty list');
press('sc-refresh');
await until(() => find('#sc-new') && find('#scheduleWorkspace .sc-empty'),
            'Preview created a schedule');
return {daily, invalid, recovered, schedules: 0};
