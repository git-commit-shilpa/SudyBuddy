# Audio test fixtures

Synthetic and non-sensitive; used by `tests/test_audio_pipeline.py`.

| File | Content |
|---|---|
| `speech.wav` | 16 kHz mono 16-bit, ~3.4 s. A Windows SAPI synthetic voice saying "ATP is made in the thylakoid membrane." |
| `speech.mp4` | 160x90 H.264 video (text "ATP synthase") with the same speech as AAC audio, ~4 s |

Regenerate (Windows PowerShell, then Python):

```powershell
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
$s.SetOutputToWaveFile("$PWD\speech.wav", $fmt); $s.Speak("ATP is made in the thylakoid membrane."); $s.Dispose()
```

```python
# from backend/, with the Pixi environment
from pathlib import Path
from tests.media_samples import make_mp4
f = Path("tests/fixtures")
make_mp4(f / "speech.mp4", ["ATP synthase"], secs_each=4, fps=2, wav=f / "speech.wav", size=(160, 90))
```

The optional live test (`STUDYBUDDY_LIVE_WHISPER=1`) transcribes these files with a real Whisper model, which is downloaded
once from huggingface.co.
