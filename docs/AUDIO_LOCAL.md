# uRestaurant 0.5.3 local audio

Use the existing START-LAUNCHER.cmd. Stop the server, update, import uRestaurant_Audio_1.0.zip, then play. Imported WAV files are validated and saved as local_audio/pack.zip (ignored by Git). No audio uploaded or redistributed by this change. Original sound files are not changed. Default audio works without an imported pack. Existing SQLite file and schema unchanged. Source licences remain incompletely verified; local noncommercial testing only. Full QA includes audio pack validation and twelve audio routes in HTTP test. Browser/Windows acceptance required.

## 0.5.5
Private GitHub sync from 0.5.4 was removed at the owner's request; no private repository was created. Launcher automatically checks for the exact approved archive in the project folder, Downloads and the sibling uAudio project. It checks SHA-256 and validates every WAV. No network request or upload is made for audio. Existing packs remain intact. Public redistribution of the complete selected pack is not yet enabled: the cash register has CC BY-NC 4.0, and some other source terms need direct verification. MIT code licensing does not replace third-party audio licenses.
