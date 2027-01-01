# Speaker confirmation — API v1.2.0
Optional workflow after transcription completes. Existing v1.1 requests keep working.
All routes require the existing server-side X-API-Key (do not expose it to clients).
Use the transcription job ID, not the meeting or minutes job ID.

1. Poll GET /v1/jobs/{job_id} until the transcription succeeds.
2. GET /v1/transcriptions/{job_id}/speakers returns speaker IDs, an audio_available flag, up to three selected regions per speaker, and any saved review.
   Each sample has index, turn_id, start_ms, end_ms, duration_ms, url. Sample links are relative and use GET with the same authentication. The server generates a small cached MP3 on demand from the exact input to STT (original single file, merged FLAC, or grouped FLAC), not the phone's local file. At most two sample encodes can run simultaneously per API process; a busy request can retry. Regions are selected by longest usable turn, up to 8 seconds, with other labeled speakers' overlaps excluded when possible. Very short speech may yield shorter clips or no samples; no synthetic samples are invented.
3. PUT /v1/transcriptions/{job_id}/speakers/confirmation
   Example: {"status":"confirmed","names":{"S1":"Sara","S2":"Amir"},"merge_into":{"S3":"S1"}}
   Unknown labels may be omitted and keep their placeholder. Merges target a distinct existing canonical label (no chains or cycles); provide the name on the target only. Names are data, not model instructions. Confirmation replaces the entire previous review. To explicitly skip, send {"status":"skipped"}. A new confirmation may be saved later.
4. POST /v1/transcriptions/{job_id}/minutes
   Example: {"speaker_review_required":true,"profile":{},"language":"fa"}
   With speaker_review_required=true, missing confirmation returns 409. Confirmed or explicitly skipped review permits the request. Omit the flag for legacy behavior. The review is snapshotted per minutes job, so later edits cannot alter queued or completed results. The original transcript and its IDs/timestamps are not modified. No repeat STT call.
5. Poll GET /v1/jobs/{minutes_id}, then GET /v1/minutes/{minutes_id}/result. The markdown field remains the complete model-generated Markdown. Render it natively in the frontend rather than splitting with a fixed parser; use turn identifiers to resolve clickable source timestamps separately.

Errors: 401 unauthorized; 404 missing job or sample; 409 transcription unfinished or review missing; 410 source audio no longer retained; 422 invalid labels or merges; 503 clip processing failure. Confirmation can work without retained audio. Retain speaker_samples with the source audio; delete cached samples along with the source at retention/deletion time. The endpoint refuses cached audio if its source is gone. Do not copy the shared API key into the web or mobile client; proxy authenticated requests through the application backend.
No API/provider response bodies or names are logged. Local testing uses synthetic audio and mock providers.
