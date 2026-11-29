import numpy as np
import pyaudiowpatch as pyaudio

from james_partner.audio import (
    AudioCaptureManager,
    _pcm_to_mono_float,
    audio_level_db,
    float_audio_to_pcm16,
)


class _FakeAudioManager:
    def __init__(self, devices: list[dict]) -> None:
        self.devices = devices

    def get_device_info_generator(self):
        yield from self.devices

    def get_host_api_info_by_index(self, index: int) -> dict:
        return {"type": pyaudio.paWASAPI if index == 1 else pyaudio.paMME}


def test_float_audio_is_clipped_and_converted_to_pcm16() -> None:
    pcm = float_audio_to_pcm16(np.array([-2.0, -1.0, 0.0, 1.0, 2.0]))
    values = np.frombuffer(pcm, dtype="<i2")

    assert values.tolist() == [-32767, -32767, 0, 32767, 32767]


def test_silence_level_is_bounded() -> None:
    assert audio_level_db(np.zeros(100, dtype=np.float32)) == -80.0


def test_native_stereo_pcm_is_mixed_and_resampled() -> None:
    stereo = np.array(
        [[-32768, 0], [0, 32767], [16384, 16384]], dtype="<i2"
    ).tobytes()

    audio = _pcm_to_mono_float(stereo, channels=2, target_frames=6)

    assert audio.shape == (6,)
    assert audio.dtype == np.float32
    assert audio.flags.c_contiguous
    assert audio[0] == -0.5
    assert 0.49 < audio[-1] < 0.51


def test_auto_microphone_prefers_wasapi_headset_over_camera() -> None:
    devices = [
        {
            "index": 1,
            "name": "Microfone (USB2.0 Camera)",
            "maxInputChannels": 2,
            "maxOutputChannels": 0,
            "hostApi": 1,
            "isLoopbackDevice": False,
        },
        {
            "index": 2,
            "name": "Microfone (High Definition Audio Device)",
            "maxInputChannels": 2,
            "maxOutputChannels": 0,
            "hostApi": 1,
            "isLoopbackDevice": False,
        },
    ]

    selected = AudioCaptureManager._find_microphone(
        _FakeAudioManager(devices), None
    )

    assert selected["index"] == 2


def test_configured_microphone_uses_wasapi_duplicate() -> None:
    name = "Microfone (High Definition Audio Device)"
    devices = [
        {
            "index": 3,
            "name": name,
            "maxInputChannels": 2,
            "maxOutputChannels": 0,
            "hostApi": 0,
            "isLoopbackDevice": False,
        },
        {
            "index": 18,
            "name": name,
            "maxInputChannels": 2,
            "maxOutputChannels": 0,
            "hostApi": 1,
            "isLoopbackDevice": False,
        },
    ]

    selected = AudioCaptureManager._find_microphone(
        _FakeAudioManager(devices), name
    )

    assert selected["index"] == 18
