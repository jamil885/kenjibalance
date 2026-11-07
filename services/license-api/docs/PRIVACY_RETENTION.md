# Privacy and retention: proposed operating procedure

Data controller (declared by operator): Jamil Dixon, trading as KenjiNexa (Panama).
Privacy/support contact: kemjinexa@outlook.es.

## Verified data flows
- Trial endpoints receive email address and device digest; trials store keyed email/device hashes, status and timestamps.
- License activation receives email, license key, device digest, installation ID, device name and platform. Device/activation records and purchase identifiers are stored in Neon.
- License-management OTP and trial OTP records contain hashed email/device identifiers, hashed OTP and timestamps.
- Resend receives the destination email and one-time code to deliver the message; Lemon Squeezy handles checkout and provides purchase events.
- The desktop accounting ledger and documents are local-first; this does not mean that no personal information is processed by the online licensing service.

## Implemented in this change
The cleanup command removes **only** OTP verification rows whose expiration precedes the current UTC time by more than 24 hours. Dry-run is the default:
```sh
cd services/license-api
python -m pytest tests/test_retention.py
python -m scripts.cleanup_expired_verifications
python -m scripts.cleanup_expired_verifications --apply
```
Run only after confirming connection to intended database and inspecting dry-run counts. A separate trusted scheduler is required for automatic execution; **none is configured here**.

## Important exclusions
Never automatically delete expired trial hashes: these prevent repeat free trials. License, device and purchase history are also excluded from automatic deletion. Subject requests need identity verification, a legal retention review and a documented manual process before deleting linked records.

## Pending checks before publishing a final privacy policy
- Verify Render runtime settings and application/access log retention, without exposing secrets.
- Confirm Resend delivery configuration, vendor documentation, and any external transfer disclosures.
- Verify the specific fiscal/accounting retention periods applicable to the operator in Panama.
- Establish an authenticated access/correction/deletion request procedure and response tracking.
- Confirm whether website cookies or analytics are deployed.

Do not claim that this policy or scheduled cleanup is deployed until tests pass, the change is reviewed, and an authorized deployment is completed.
