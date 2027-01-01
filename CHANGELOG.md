# Changelog

## [1.2.0] - 2027-01-01

- Optional speaker review after transcription: authenticated on-demand MP3 samples, confirmation/skip, names and merges; immutable per-minutes-job snapshot.
- Existing uploads, transcription, minutes and result routes remain compatible. Base prompt unchanged. No new provider calls for speaker review.
- Contract: [speaker review API](docs/SPEAKER-REVIEW-API.md), [validation](docs/SPEAKER-REVIEW-VALIDATION.md), [Postman 1.2](docs/postman/Voshio-API-v1.2.postman_collection.json).
- Offline local and Linux staging tests passed (new review flow, real HTTP regression, SQLite, actual grouped audio, source-aligned sample). A real isolated synthetic 18-second test returned two Azure speakers and both names in OpenRouter minutes; production cutover verified on the existing port; all 92 prior job records preserved. Audio Pipeline 2.1 unchanged.

## [1.1.0] – 2026-12-31

### Added
- Optional multipart `recording_manifest` on the existing `POST /v1/transcriptions`: one device uses ordered sequential files, 2–3 devices use acoustic alignment and fusion. Every file index must be assigned once.
- Private authenticated Audio Pipeline HTTP client: durable job ID, status polling, verified FLAC/coverage download, fail-closed processing and retry handling.
- Postman v1.1, integration tests, private staging Compose overlay, configuration and migration-free deployment guide.

### Fixed
- FFmpeg concat-demuxer FLAC block-size incompatibility: only when the existing path fails, independently decode the parts and use the concat filter.
- SQLite regression checking and HTTP smoke tests now run on Windows and Linux.

### Compatibility
- Existing endpoint, required multipart fields, job/status/result/minutes/retry response contract and queue schema remain unchanged. Older clients and sequential uploads work without the new field.
- Grouped audio is opt-in; without the worker configured, grouped requests return 503. No fallback that concatenates simultaneous recordings.

### Validation
- Legacy API, 4,000 SQLite operations, 500 status requests and real HTTP tests passed.
- Linux staging: 3 devices / 5 segments; recovered 60-second single-device coverage; 363.748375-second FLAC SHA-256 matches the validated Windows reference.
- Real Azure produced 116 turns and 5 speakers; OpenRouter produced nonempty minutes using that same public test audio. One request per provider; no production test data was created.
- Production API 1.1 deployed with private worker 2.1; prior result accessible, 63 original queue records preserved, rollback image and SQLite backup verified.

### Release provenance
- Deployed API image source: `514f05d`; dependent worker source: `29659ec`. Subsequent API changes in this tag are documentation only.
- See [contract](docs/GROUPED-RECORDINGS-API.md), [validation](docs/GROUPED-RECORDINGS-VALIDATION.md) and [Postman v1.1](docs/postman/Voshio-API-v1.1.postman_collection.json).
- Native Flutter client and long-session concurrent-load verification remain separate.
