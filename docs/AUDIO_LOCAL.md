# uRestaurant 0.5.3 local audio

Use the existing START-LAUNCHER.cmd. Stop the server, update, import uRestaurant_Audio_1.0.zip, then play. Imported WAV files are validated and saved as local_audio/pack.zip (ignored by Git). No audio uploaded or redistributed by this change. Original sound files are not changed. Default audio works without an imported pack. Existing SQLite file and schema unchanged. Source licences remain incompletely verified; local noncommercial testing only. Full QA includes audio pack validation and twelve audio routes in HTTP test. Browser/Windows acceptance required.

## 0.5.4 automatic private GitHub audio

The existing launcher checks the local pack on startup and after an up-to-date check. If missing, it downloads the pinned release asset from private sunpole/uAudio-assets using the user's existing authenticated GitHub CLI. SHA-256 and WAV validation are required. No local pack is overwritten automatically. Offline or inaccessible private repository: keep standard sounds and allow retry with the GitHub audio button. The owner must seed the private release once; the public game repo contains code only. Do not make the audio repository public or distribute the pack until licensing is cleared.
