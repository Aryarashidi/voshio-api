# Voshio API
Source snapshot of deployed API v1.0.1 (2026-12-29); the SQLite connection-lifetime fix is included. No production changes were made by the Git import.

- [Persian setup and API guide](README.fa.md)
- [Postman guide](docs/postman/Voshio-Postman-README.md)
- [Collection with synthetic response examples](docs/postman/Voshio-API-v1.0-with-examples.postman_collection.json)
- [Original collection](docs/postman/Voshio-API-v1.0.postman_collection.json)
- [Example development environment](docs/postman/Voshio-Dev.postman_environment.json)

Copy .env.example to .env locally and populate credentials via secure deployment configuration. Never commit actual credentials or volumes. The current API concatenates sequential inputs; simultaneous multi-device recordings require the separate voshio-audio-pipline worker and future integration, not the current concat route. Tests include SQLite lifetime and HTTP mock smoke. The import is a source snapshot, not a deployment. Existing working server remains unchanged.


## Version 1.1 grouped recordings
See [HTTP contract and deployment guide](docs/GROUPED-RECORDINGS-API.md). Existing endpoint is unchanged; optional recording_manifest selects grouped processing.

## Version 1.2 speaker review
See [speaker review API](docs/SPEAKER-REVIEW-API.md) and [Postman v1.2](docs/postman/Voshio-API-v1.2.postman_collection.json). Optional names and server-side clips are available before minutes; legacy requests remain supported. This is a local feature branch until deployed.
