# Audio to audio: remove machine noise from speech

## Scenario

A spoken note recorded beside a running machine is hard to hear back and hard to transcribe.
The model removes the hum and rattles and keeps the speech.

## Data

`noisy-spoken-notes-synthetic` v1.0.0: 24 dev and 36 test template operator notes spoken by the
voice chosen when the data is generated (the target), mixed with synthetic motor hum and
rattles at 0 to 10 dB SNR (the input, SNR kept in item metadata). The default surrogate tone
voice makes results unpublishable (see `automatic-speech-recognition` for using a
text-to-speech program). No person's voice is recorded.

## Metric

Primary: SI-SDR improvement, the output's scale-invariant signal-to-distortion ratio against
the clean speech minus the input's, in dB, averaged over recordings. Secondary: the output's
SI-SDR. Each SI-SDR is clipped to -30 to 50 dB so one silent or exact output cannot dominate
the mean. A failed, refused or wrong-length output is scored as silence (-30 dB).

## Baseline

`identity`: the noisy input unchanged, which scores 0 dB improvement.

## Changes from the original scenario

The per-item clipping is added so the mean stays meaningful.

## Limits

SI-SDR rewards matching the waveform, not intelligibility; a denoiser can raise it while
adding artefacts a listener notices. Synthetic voice and noise are simpler than real
recordings.

A benchmark score does not establish fitness for safety, quality release or equipment control.
