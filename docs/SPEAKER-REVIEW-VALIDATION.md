# API v1.2 speaker review validation — 2027-01-01

Local Windows validation, isolated temporary data, no production writes or paid providers.

- New speaker review TestClient flow: two distinct test tones submitted as sequential WAV files; MP3 sample from second file at 10–16 seconds decoded and validated for expected frequency and duration. Authentication, unknown samples, 410 after source absence, confirmed/skip, partial names, merge and invalid mappings all passed.
- Confirmed speaker names and canonical labels were verified in intercepted provider request data, never trusted instructions or logs. Source turn ID, speaker ID and time unchanged. Snapshot preserved after later review edits. The base prompt itself is unchanged.
- HTTP smoke: old APIs, one/multiple uploads, two independent minutes jobs, retry, 500 status requests, 57 -> 57 process handles; PASS.
- SQLite lifetime: 4,000 concurrent operations including commit/rollback; process handles 205 -> 203; PASS.
- Actual local API and worker HTTP: one-file, sequential, explicit single-device, invalid groups, invalid audio fail closed, retry; PASS.
- Public gap_three dataset, three devices/five segments, 60s gap covered, duration 363.748375 seconds, SHA-256 ee48526c68a4488d70854ccf8126be84be1ac3f9af50908f77e11c3635d1c22c identical to v1.1 validated output. Mock STT and minutes passed. Exact grouped FLAC source marker verified and MP3 generated with ffprobe codec confirmation. Mock speaker times do not establish real diarization accuracy.
- Postman 1.2 contains optional review flows and legacy requests. Docker source copy updated.

Not yet verified: new Linux image/staging, real Azure and OpenRouter behavior for named speakers, native frontend integration, concurrent long-session production load. No deployment; production v1.1 remains unchanged.
