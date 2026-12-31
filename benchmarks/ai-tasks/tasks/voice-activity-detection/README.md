# Voice activity detection: speech in shop-floor audio

## Scenario

A hands-free logging station listens on the shop floor. Before transcription, the model marks
when someone is speaking, so machine noise is not sent to speech recognition and spoken notes
are not cut off.

## Data

`shop-floor-speech-activity-synthetic` v1.0.0: 24 dev and 36 test five-second recordings at 8
kHz drawn by `generate.py`: synthetic motor hum and rattles with zero to two short spoken
phrases at random times and 0 to 15 dB SNR. Each reference segment runs from the first to the
last sample of its phrase. Speech comes from the voice chosen when the data is generated; the
default surrogate tone voice makes results unpublishable (see `automatic-speech-recognition`
for using a text-to-speech program). No person's voice is recorded.

## Metric

Primary: frame-level F1 on 10 ms frames, with true positives, false positives and misses
summed over the split. Secondaries: frame precision and recall. A failed or refused recording
counts as no speech marked.

## Baseline

`all-speech`: the whole recording is one speech segment.

## Changes from the original scenario

None. The scenario and metric are as proposed.

## Limits

Pauses inside a phrase count as speech, and phrases are short. Real VAD must also ignore
radios, alarms and other speech-like sounds.

A benchmark score does not establish fitness for safety, quality release or equipment control.
