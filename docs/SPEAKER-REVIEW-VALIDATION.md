# API v1.2 speaker review validation — 2027-01-01

Local Windows validation, isolated temporary data, no production writes or paid providers.

- New speaker review TestClient flow: two distinct test tones submitted as sequential WAV files; MP3 sample from second file at 10–16 seconds decoded and validated for expected frequency and duration. Authentication, unknown samples, 410 after source absence, confirmed/skip, partial names, merge and invalid mappings all passed.
- Confirmed speaker names and canonical labels were verified in intercepted provider request data, never trusted instructions or logs. Source turn ID, speaker ID and time unchanged. Snapshot preserved after later review edits. The base prompt itself is unchanged.
- HTTP smoke: old APIs, one/multiple uploads, two independent minutes jobs, retry, 500 status requests, 57 -> 57 process handles; PASS.
- SQLite lifetime: 4,000 concurrent operations including commit/rollback; process handles 205 -> 203; PASS.
- Actual local API and worker HTTP: one-file, sequential, explicit single-device, invalid groups, invalid audio fail closed, retry; PASS.
- Public gap_three dataset, three devices/five segments, 60s gap covered, duration 363.748375 seconds, SHA-256 ee48526c68a4488d70854ccf8126be84be1ac3f9af50908f77e11c3635d1c22c identical to v1.1 validated output. Mock STT and minutes passed. Exact grouped FLAC source marker verified and MP3 generated with ffprobe codec confirmation. Mock speaker times do not establish real diarization accuracy.
- Postman 1.2 contains optional review flows and legacy requests. Docker source copy updated.

## Linux staging and real providers
- Rebuilt Docker image `voshio-api:1.2-272e971` from source commit `272e971` on the production Linux host, as a distinct image. No production volume attached to any test container.
- Isolated offline Linux container: speaker samples, auth, name mapping, merges, skip, strict review, snapshot and actual request interception PASS; real HTTP regression PASS (500 status calls, FDs 14 -> 14); SQLite PASS (4,000 operations, FDs 4 -> 4). Limited to 1 CPU and 512 MB RAM. No paid provider requests.
- Single real Azure and single real OpenRouter test using two synthetic speech files, separate disposable container. Azure: 18.10175 seconds, 2 turns, 2 speakers; MP3 samples returned; both names confirmed. OpenRouter: 1,207-character Markdown, both names present, cost USD 0.0081185, prompt version baseline-v3+personalization-v2+speaker-review-v1. No actual customer audio used and no retry. Azure cost not reported by its API.
- Logs retained on server: release directory 1.2-272e971, linux-validation.log and live-provider-validation.log.
- Production health remained OK; 4.1 GiB free following the build and offline tests.

Native frontend integration and concurrent long-session production load remain unverified. Production v1.1 was unchanged during staging; deployment is a subsequent step.

## Production cutover — 2027-01-01
- Release tag v1.2.0 and branch feature/speaker-review-api verified on GitHub; tag points to 17865ba (staging validation documentation); deployed image source commit 272e971. Identical application source.
- Preserved previous API image and Compose override; read-only SQLite online backup of 92 records with integrity_check OK.
- Recreated API service only, on existing localhost port 8000; OpenAPI reported 1.2.0, health OK with real providers enabled. All 92 original job IDs remained present (92 after), SQLite quick_check passed.
- Existing minutes endpoint returned a nonempty Markdown result and new speaker-list endpoint returned 6 speakers with source audio available for the same retained transcription. No test job was created in production.
- Audio Pipeline 2.1 container ID unchanged; 4.1 GiB free after deployment. Production API now 1.2; rollback via preserved previous Compose override/image (database unchanged).
- Native frontend still needs integration of speaker confirmation and direct Markdown rendering.
