# Voshio Processing API 1.1 — grouped recordings
## Flutter contract (unchanged endpoint)
Use POST /v1/transcriptions, multipart/form-data, header X-API-Key.
Existing required fields: meeting_id, title, files (repeat the same key). Existing payloads, responses, jobs, result, minutes and retry remain valid. No endpoint switch, no client upgrade required for existing recordings.
- Omit recording_manifest: legacy single file or ordered sequential files.
- Supply recording_manifest: JSON text (not a JSON HTTP body). Every index in the uploaded files array occurs exactly once. One device means sequential order defined by its file_indices; two or three devices means automatic acoustic alignment. No timestamps, no arbitrary file paths, no silence fabrication.
- Limits: configured MAX_AUDIO_FILES (20 default), MAX_UPLOAD_BYTES (500 MB default), and 30 segments / 3 devices hard limit for explicit manifests. Azure output below 249 MB and under 2 hours. Multiple phones may have overlapping total durations above 2h as long as final inferred timeline is under 2h; pipeline resource limits still apply.
Example (five uploaded parts in the order below):
```json
{"devices":[{"device_id":"phone-a","file_indices":[0,1]},{"device_id":"phone-b","file_indices":[2]},{"device_id":"phone-c","file_indices":[3,4]}]}
```
```bash
curl -X POST "$BASE/v1/transcriptions" \
 -H "X-API-Key: $API_KEY" \
 -F "meeting_id=meeting-unique" -F "title=Meeting" \
 -F 'recording_manifest={"devices":[{"device_id":"a","file_indices":[0,1]},{"device_id":"b","file_indices":[2]}]}' \
 -F "files=@a1.wav" -F "files=@a2.wav" -F "files=@b.wav"
```
202 and JSON identical to v1.0 response: job_id, status_url, file_count, uploaded_bytes and existing job fields. Poll GET /v1/jobs/{job_id}; the existing merging_audio stage includes estimated alignment/quality/fusion progress, then uploading_to_azure, transcribing, saving_transcript. GET /v1/transcriptions/{job_id}/result and POST /v1/transcriptions/{job_id}/minutes unchanged. No external service key in Flutter. Explicit duplicate meeting returns 409 as before. Malformed manifest 422, unsupported format 415, too large 413; missing grouped service 503 (legacy unaffected). If alignment cannot be proven, job fails and STT is not called; never concatenate overlapping devices to hide failure.
## Internal architecture
API stores files and immutable manifest once in its existing durable queue; no SQLite migration. API sends the grouped manifest and files to the separately authenticated HTTP worker (same stable job UUID), polls durable status, obtains FLAC and coverage, checks byte count, SHA-256, coverage continuity and final duration; one Azure request follows. API holds Azure and minutes credentials; pipeline does not. Existing sequential merge remains the preferred path, with a decode-each-part FFmpeg fallback only if concat demuxer fails.
The API's existing retry requires explicit confirmation of possible duplicate provider charge. It reuses succeeded worker output, polls queued/running worker jobs, or retries a failed worker job; output is validated again. No automatic repeat Azure submission.
## Configuration and deployment
AUDIO_PIPELINE_URL, AUDIO_INTERNAL_KEY (private same key on both services, >=16 chars), AUDIO_PIPELINE_TIMEOUT_SECONDS (11000 default). Leave URL/key blank to disable multi-device path without affecting existing clients. Worker has independent job volume; provision adequate disk for input, intermediate stages and output. Worker uses single process and one CPU-heavy job at a time; production require network isolation, resource limits, retention/cleanup policy, service-level auth and monitoring. Do not expose worker port publicly. Do not commit actual keys.
The HTTP worker runs separately with uvicorn http_worker:app and tested CLI environments (see worker docs). Deployment should be staged: first start worker on private network, verify /health; run real HTTP tests with mock STT; verify Flutter old client against staging; enable feature on API; real single Azure test with approved sample; only then roll out. Docker worker/Linux runtime and long-session resource limits need validation before production. On rollback disable grouped capability and return API image to 1.0.1; old SQLite schema remains identical. Do not rollback if grouped jobs are queued/running without draining or marking them failed.
## Tests
Run from this repository with the Python HTTP deps installed, FFmpeg and ffprobe available:
```
python tests/test_api.py
python tests/test_db_lifetime.py
python tests/test_http_smoke.py
python tests/test_grouped_http.py
```
Set PYTHONPATH to repository root (PowerShell: $env:PYTHONPATH = (Get-Location).Path).
For integration set VOSHIO_PIPELINE_REPO if not sibling voshio-audio-pipline; VOSHIO_PIPELINE_ENV_ROOT to prepared engine environments. VOSHIO_TEST_REAL=1 enables five-piece, three-device real public fixture; files deliberately excluded from Git. All these tests use mock STT/minutes and no production credentials. Worker adapter and private HTTP contract are real, not a mocked HTTP transport.
