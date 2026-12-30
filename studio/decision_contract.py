"""Review content comparison. Matching records alone grant no authority."""
import re

import graph
import recovery_evidence


LEGACY_EXPLANATION = (
    'The original hold does not identify a run or account. A matching saved account '
    'revision cannot establish which run or account created the hold, whether the '
    'request completed, or whether it incurred a charge.'
)


def content(run, marker, descriptor, *, selection, challenge, now,
            original_revision, current_revision, intent_digest):
    """Return a detached, inert review record or None.

    The caller supplies checked snapshots, a trusted original challenge, its
    original saved-account revision digest, the current revision digest, and
    current integer seconds. The intent digest identifies the exact review,
    wording and original revision. It authenticates neither a person nor a
    provider. No field is a capability or a receipt of an action.
    """
    if (type(original_revision) is not str
            or not re.fullmatch('[0-9a-f]{64}', original_revision)
            or type(current_revision) is not str or current_revision != original_revision
            or type(intent_digest) is not str
            or not recovery_evidence.check(run, marker, descriptor, selection=selection,
                                           challenge=challenge, now=now)):
        return None
    # The Build 11 review hash already binds the intent, selection, full run
    # snapshot, marker, trusted nonce, issue time and expiry.
    expected = graph.digest(['unknown-decision-v1', descriptor['reviewHash'],
                             original_revision, LEGACY_EXPLANATION])
    if intent_digest != expected:
        return None
    return dict(version=1, intent=recovery_evidence.INTENT, disposition='unknown',
                legacyBinding='unbound', legacyExplanation=LEGACY_EXPLANATION,
                selectionHash=graph.digest(selection), snapshotHash=challenge['snapshotHash'],
                markerHash=challenge['markerHash'], savedRevision=original_revision,
                issuedAt=challenge['issuedAt'], expiresAt=challenge['expiresAt'],
                comparedAt=now, reviewHash=descriptor['reviewHash'], intentDigest=expected)
