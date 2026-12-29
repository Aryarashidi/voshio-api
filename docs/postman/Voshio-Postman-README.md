# Voshio API — Developer handoff
1. Import the collection and the environment JSON into Postman Desktop; select Voshio — SSH Tunnel / Dev.
2. Connect to the deployed service securely: from a machine authorized for SSH, run `ssh -N -L 8000:127.0.0.1:8000 voshio`. Keep that terminal open. If local port 8000 is occupied, use 18000 instead and change base_url to http://127.0.0.1:18000.
3. Set api_key to VOSHIO_API_KEY on the server (obtain securely from admin; never export your populated environment). Do not use the Azure or OpenRouter key in Postman.
4. Send Health first. For real mode, mock_providers=false. Upload audio, selecting one or more files in order; new meeting_id for a new audio submission. The response script stores transcription_job_id.
5. Poll transcription status manually until succeeded, then retrieve full transcript. Use Generate personalized minutes and poll minutes status until succeeded. The response script stores minutes_job_id. Get Minutes result; it includes usage and cost (if reported).
6. Retry only when a job failed and after checking possible upstream charges. The example defaults to false and will be rejected until explicitly changed. Do not run all requests unattended in real mode.
7. The service is currently bound to 127.0.0.1 on the VM. /docs exposes OpenAPI/Swagger through the tunnel. No public port or shared key is included in these files.
