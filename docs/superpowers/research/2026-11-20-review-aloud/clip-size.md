# Clip size: WAV against MP3 (measured 2026-11-21, Review aloud stage 5, task 3)

Reading voice af_heart under the owner's speech environment (GPU, fp32), real worker, MP3 through soundfile / libsndfile
(`encode_mp3`, `speak` with `"format": "mp3"`). The clips are the first item of a pass on a copy of the database, made by a dev
server on port 8751 with `--no-scheduler` (one run with `speech.clip_format: wav`, one with `mp3`), and fetched over loopback.
Nothing was written to the live database.

`python -m factotum speech-check` on the owner's config: `clip: 175 KB as WAV, 31 KB as MP3 (157 ms to encode)` for the
twelve-word check sentence (3.6 s of audio; the 157 ms is the whole second request, a speak and the encode, not the encode alone).

| Sentence | Words | Audio (WAV bytes / 48,000) | WAV bytes | MP3 bytes | MP3 as a share of WAV | Fetch, first (made) WAV / MP3 | Fetch, cached WAV / MP3 |
|---|---|---|---|---|---|---|---|
| a twelve-word `say` ("Packing and shipping a recorder is a piece of asse…") | 12 | 4.1 s | 195,628 | 34,272 | 17.5 % | 145 / 180 ms | 4.0 / 4.6 ms |
| the longest `say` of this pass ("One link suggested: Pack recorder with battery dis…") | 16 | 5.2 s | 251,948 | 43,872 | 17.4 % | 181 / 226 ms | 8.8 / 5.8 ms |
| a short confirmation, the shortest sentence the pass has ("Link it?"; there was no one-word clip in this pass) | 2 | 0.8 s | 39,980 | 7,368 | 18.4 % | 101 / 121 ms | 2.1 / 1.9 ms |

Others in the same pass: "Suggested link: Assemble remaining Car Sounds reco…" (11 words) 235,564 against 40,128 bytes (17.0 %), first fetch
2,101 / 2,272 ms (the worker's first sentence after its start); "Review aloud paused. Tap Resume to go on." 133,164 against 22,296 (16.7 %).

Reading it:

- MP3 is about a sixth of the size (16.7 to 18.4 %), as speech.md section 2 measured (a sixth).
- The first fetch includes making the clip: MP3 costs about 20 to 45 ms more than WAV (the encode), against a total of 100 to 230 ms.
- A fetch of a clip already made takes 2 to 9 ms over loopback either way; the difference that matters is the bytes over the tunnel
  (a 250 KB clip against 44 KB), which loopback does not show.
- The response types were `audio/wav` and `audio/mpeg`; the page plays a blob of the response's type and needed no change.
- Not measured here: whether the owner's phone plays the MP3 (Task 10's checklist). WAV stays the default.
