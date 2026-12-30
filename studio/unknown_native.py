"""Native consent for one reviewed record. No workspace access or state changes."""
import re
import subprocess
import sys


_DIALOG = '''use framework "AppKit"
use scripting additions

on studioPID()
    set matches to current application's NSRunningApplication's runningApplicationsWithBundleIdentifier:"org.clauck.studio.preview"
    if ((matches's |count|()) as integer) is not 1 then error number -128
    set studioApp to matches's firstObject()
    set pidValue to (studioApp's processIdentifier()) as integer
    if pidValue < 1 then error number -128
    return pidValue
end studioPID

on run argv
    if (count of argv) is not 5 then error number -128
    set firstPID to my studioPID()
    set {runRef, checkpointRef, graphRef, snapshotRef, markerRef} to argv
    set refs to "Run " & runRef & "  ·  Checkpoint " & checkpointRef & return & "Graph " & graphRef & "  ·  Snapshot " & snapshotRef & return & "Hold " & markerRef
    set warningText to "Record the earlier outcome as permanently unknown? The original evidence stays intact. Replay stays blocked. This cannot verify any earlier result or charge." & return & return & "All model requests stay on hold. This decision starts no schedules and spends no credits. Keep all older Studio clients closed." & return & return & refs
    set response to display dialog warningText with title "Clauck Studio" with icon caution buttons {"Cancel", "Record Unknown"} default button "Cancel" cancel button "Cancel" giving up after 120
    if gave up of response then error number -128
    if button returned of response is not "Record Unknown" then error number -128
    if (my studioPID()) is not firstPID then error number -128
    return "unknown|" & runRef & "|" & checkpointRef & "|" & graphRef & "|" & snapshotRef & "|" & markerRef
end run'''


def confirm(summary):
    """Caller must bind the full record again under lock before any decision.

    One registered GUI at both checks does not prove identity, exclude other
    clients, or reserve anything. The dialog sees only short references.
    """
    if sys.platform != 'darwin' or type(summary) is not dict:
        return False
    keys = ('id', 'seq', 'digest', 'snapshotHash', 'markerHash')
    if any(type(key) is not str for key in summary) or set(summary) != set(keys):
        return False
    parts = []
    for key in keys:
        value = summary[key]
        if key == 'seq':
            if type(value) is not int or value <= 0:
                return False
            try:
                parts.append(str(value))
            except ValueError:
                return False
        else:
            if (type(value) is not str or len(value) != (32 if key == 'id' else 64)
                    or not re.fullmatch('[0-9a-f]+', value)):
                return False
            parts.append(value[:12])
    expected = ('unknown|' + '|'.join(parts) + '\n').encode('ascii')
    try:
        answer = subprocess.run(['/usr/bin/osascript', '-e', _DIALOG, *parts],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=125)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return answer.returncode == 0 and answer.stdout == expected and answer.stderr == b''
