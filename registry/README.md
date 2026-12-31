# Local registry rehearsal

Use this to check [portable releases](../contracts/packages/README.md) and the two local Store previews. It runs with synthetic identities and an in-memory SQLite database. Closing the database drops the rehearsal. The catalog is a separate, reviewed snapshot. The rehearsal cannot publish it.

From the repository root, run the following checks.

```sh
/usr/bin/python3 -ISB -m unittest discover -s registry/tests -p 'test_*.py'
/usr/bin/python3 -ISB registry/build_index.py ../clauck-studio/studio
```

The second command needs a matching Studio source tree. It checks the six release files, instructions and native graphs against the [catalog](../contracts/packages/store.json). The website and the Mac preview use the same pins. To compare a proposed change, add `--out` and a new path. Check all file digests and both clients before replacing a snapshot.

## What the tests exercise

1. Select one origin and give the host test identities, explicit fixture roles, a content check and a graph validator. The submitted package cannot choose the actor.
2. Preview the exact bytes, version, terms and destination. A contributor can prepare a review. A maintainer can submit after confirming rights. Public and private destinations require separate review.
3. Keep the operation ID. If a reply is lost, read the status for that actor and operation. Retry only the same request. A different body or destination requires a new review.
4. A separate reviewer accepts or rejects the pending item. Recheck current authority, content and dependencies before acceptance. An existing version remains reserved. Changes require a new version.
5. Read back the public index and the exact permitted download. Check denial for a private dependency. A deprecated version can still be retrieved. Withdrawal or revocation prevents retrieval of the release and packages that require it. A report records a concern for review.

A passing rehearsal establishes local behavior under the selected fixtures. It leaves live identity verification, durable hosting, upload screening, moderation, subscriber access and billing open. It cannot remove copies already downloaded. No service, login, deployment or account change is needed to run these checks.

## Rehearse a publisher account

Run the first check above. [PublisherPreview](accounts.py) connects the registry to a [fake sign-in provider](tests/test_accounts.py). The tests use made-up users and in-memory references. They exercise both a dashboard and a Studio connection to one namespace. They do not start a login or accept credentials.

- The provider identifies a linked person by issuer and subject. Two providers can assign the same subject to different people. Display text, a matching email or a source login cannot claim a namespace. See [OpenID Connect on stable identifiers](https://openid.net/specs/openid-connect-core-1_0.html#ClaimStability).
- The fake provider consumes one verification for the named registry and action. The check includes the device for sensitive changes. Linking a second method needs both identities. Enrollment and recovery end existing sessions and require a new sign-in. Recovery requires independent verification and a replacement factor. See [OWASP guidance on changing factors](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html).
- The owner can change a contributor or maintainer for their organization. A change ends the affected Studio connection. An unchanged role keeps it open. Revoking one device leaves the rest available. Publication, review and withdrawal each need separate authority. These roles have no effect on a local workflow, model usage or tool access.
- `my_packages` returns the signed-in publisher's receipts within current memberships. Studio sees only its chosen namespace. The receipt preserves the original review, even after withdrawal. Check `canDownload` as well as the review decision. Withdrawing a required dependency can remove access to an accepted package.
- If the submit reply is lost, read the operation on either authorized client. The exact repeat returns one receipt. A changed file, destination or decision needs a new review. A failed private submission stays private.

For a hosted trial, first choose a supported identity library and agree on provider and recovery policy. The provider must validate sign-ins, enforce rate limits, bind verifications to the request and protect real sessions. The fixture simulates these outcomes. A test clock and a simulated refusal cannot establish that a live provider enforces the policy. See the [OWASP authentication guide](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).
