"""Theory and audio analysis: the pure engines and the two MCP tools end to end."""

import math
import struct
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp_server"))

from darklive_mcp import audio_analysis, theory  # noqa: E402

from test_consistency import _APP, call_tool  # noqa: E402


def chord(pitches, start, duration=4.0, velocity=90):
    return [[p, start, duration, velocity, False] for p in pitches]


F_MINOR_PAD = (chord([53, 56, 60], 0) + chord([49, 53, 56], 4) + chord([56, 60, 63], 8)
               + chord([51, 55, 58], 12))


def test_key_chords_and_progression():
    bass = [[29, 0, 3, 100], [25, 4, 3, 96], [32, 8, 3, 100], [27, 12, 3, 104]]
    result = theory.analyze_parts([{"name": "Pad", "notes": F_MINOR_PAD, "length": 16},
                                   {"name": "Bass", "notes": bass, "length": 16}])
    assert result["key"]["name"] == "F minor"
    assert [c["name"] for c in result["chords"]] == ["Fm", "Db", "Ab", "Eb"]
    assert result["progression"] == "i VI III VII"
    assert result["out_of_key"] == [] and result["clashes"] == []
    assert result["scale_notes"] == ["F", "G", "Ab", "Bb", "C", "Db", "Eb"]


def test_wrong_bass_note_is_reported_as_clash_and_out_of_key():
    bass = [[29, 0, 2, 100], [33, 2, 1, 100], [25, 4, 3, 100], [32, 8, 3, 100], [27, 12, 3, 100]]
    result = theory.analyze_parts([{"name": "Pad", "notes": F_MINOR_PAD, "length": 16},
                                   {"name": "Bass", "notes": bass, "length": 16}])
    assert result["out_of_key"][0]["note"] == "A" and result["out_of_key"][0]["part"] == "Bass"
    clash = result["clashes"][0]
    assert clash["kind"] == "semitone" and clash["at"] == [2.0]
    assert any("semitone rub" in text for text in result["suggestions"])


def test_major_seventh_inside_the_key_is_not_a_clash():
    pad = chord([53, 57, 60, 64], 0)                       # Fmaj7: F bass against E is colour
    result = theory.analyze_parts([{"name": "Pad", "notes": pad, "length": 4},
                                   {"name": "Bass", "notes": [[29, 0, 4, 100]], "length": 4}],
                                  key={"tonic": 0, "mode": "major"})
    assert result["clashes"] == []
    assert result["chords"][0]["name"] == "Fmaj7" and result["chords"][0]["roman"] == "IVmaj7"


def test_low_mud_mode_hint_and_drums():
    low = [[36, 0, 4, 100], [39, 0, 4, 100]]               # C1 + Eb1 together
    result = theory.analyze_parts([{"name": "Low", "notes": low, "length": 4}])
    assert result["clashes"][0]["kind"] == "low_mud"
    stab = [[57, 0, .5, 100], [58, 1, .5, 90], [57, 2, .5, 100], [60, 3, .5, 100],
            [64, 3.5, .5, 80], [55, 2.5, .25, 80]]
    assert theory.analyze_parts([{"name": "Stab", "notes": stab}])["key"]["name"] == "A phrygian"
    drums = theory.analyze_parts([{"name": "Kit", "drums": True,
                                   "notes": [[36, b, .25, 100] for b in range(8)]}])
    assert drums["key"] is None and drums["parts"][0]["drums"] is True
    assert any("same velocity" in text for text in drums["suggestions"])
    assert theory.analyze_parts([])["parts"] == []


# --------------------------------------------------------------------------- tools

def test_theory_tool_end_to_end(tcp_bridge, song):
    _APP.bridge.switch(host="127.0.0.1", port=tcp_bridge.port, token="")
    result = call_tool(_APP, "live_theory_analyze",
                       {"clips": [{"track": "Bass", "slot": 0}, {"track": "Drums", "slot": 0}]})
    names = [p["name"] for p in result["parts"]]
    assert names[0].startswith("Bass") and result["parts"][1].get("drums") is True
    assert result["key"]["name"].startswith("C")            # C1 + G1 bassline
    skipped = call_tool(_APP, "live_theory_analyze",
                        {"clips": [{"track": "Drums", "slot": 0}], "drums": "skip"})
    assert skipped["parts"] == [] and skipped["key"] is None
    forced = call_tool(_APP, "live_theory_analyze", {"track": "Bass", "slot": 0, "key": "song"})
    assert forced["key"]["name"] == "C major" and "confidence" not in forced["key"]
    for bad in ({"track": "Bass", "slot": 0, "key": "H minor"},
                {"track": "Bass", "slot": 0, "clips": ["x"]}, {"clips": []},
                {"track": "Bass", "slot": 0, "drums": "maybe"}):
        assert call_tool(_APP, "live_theory_analyze", bad)["type"] == "bad_args"


def write_loop(path, seconds=12.0, bpm=124.0, rate=22050):
    """A kick on every beat plus an A minor triad (16-bit stereo WAV, stdlib only)."""
    beat = 60.0 / bpm
    frames = bytearray()
    for n in range(int(seconds * rate)):
        t = n / rate
        phase = t % beat
        kick = 0.7 * math.sin(2 * math.pi * (50 + 80 * math.exp(-phase * 30)) * phase) \
            * math.exp(-phase * 14)
        tone = sum(0.06 * math.sin(2 * math.pi * f * t) for f in (220.0, 261.63, 329.63))
        value = int(max(-1.0, min(1.0, kick + tone)) * 32000)
        frames += struct.pack("<hh", value, value)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return str(path)


def test_true_peak_finds_late_intersample_peak():
    np = pytest.importorskip("numpy")
    pytest.importorskip("soundfile")
    pytest.importorskip("pyloudnorm")
    rate = 44100
    data = np.zeros((4 * rate, 2), dtype=np.float32)
    data[100, 0] = 0.85  # Highest sample, but not the highest interpolated peak.
    data[3 * rate:3 * rate + 2, 1] = 0.7
    full = audio_analysis._loudness(data, rate)
    late = audio_analysis._loudness(data[2 * rate:], rate)
    assert full["true_peak_db"] == late["true_peak_db"] > full["peak_db"]


@pytest.mark.parametrize("offset", [-2, -1, 0, 1, 256])
def test_true_peak_matches_continuous_resampling_at_boundaries(monkeypatch, offset):
    np = pytest.importorskip("numpy")
    signal = pytest.importorskip("scipy.signal")
    monkeypatch.setattr(audio_analysis, "_TRUE_PEAK_FRAMES", 128)
    data = np.zeros((385, 1), dtype=np.float32)
    data[128 + offset:130 + offset] = 0.75
    data[-1] = 0.9  # At offset 256 the peak spans the one-frame final chunk.
    expected = np.max(np.abs(signal.resample_poly(data, 4, 1, axis=0)))
    assert audio_analysis._true_peak(data, signal) == pytest.approx(expected)


def test_true_peak_trims_artificial_edges(monkeypatch):
    np = pytest.importorskip("numpy")
    signal = pytest.importorskip("scipy.signal")
    monkeypatch.setattr(audio_analysis, "_TRUE_PEAK_FRAMES", 128)
    # Zero padding at any internal cut creates a spurious overshoot on this plateau.
    data = np.hanning(512).clip(max=0.5)[:, None]
    expected = np.max(np.abs(signal.resample_poly(data, 4, 1, axis=0)))
    resample = signal.resample_poly
    sizes = []

    def measured(block, *args, **kwargs):
        sizes.append(len(block))
        return resample(block, *args, **kwargs)

    monkeypatch.setattr(signal, "resample_poly", measured)
    assert audio_analysis._true_peak(data, signal) == pytest.approx(expected)
    assert len(sizes) == 4 and max(sizes) <= 128 + 2 * 16


def test_audio_tool_measures_a_loop(tcp_bridge, song, tmp_path):
    pytest.importorskip("soundfile")
    pytest.importorskip("pyloudnorm")
    _APP.bridge.switch(host="127.0.0.1", port=tcp_bridge.port, token="")
    loop = write_loop(tmp_path / "loop.wav")
    result = call_tool(_APP, "live_audio_analyze", {"file_path": loop, "reference": loop})
    assert result["kind"] == "loop"
    assert abs(result["tempo"]["bpm"] - 124.0) < 1.5
    assert result["key"]["name"] == "A minor"
    assert -30 < result["loudness"]["lufs"] < -5 and result["stereo"]["width"] == 0.0
    assert set(result["spectrum"]["bands_db"]) >= {"sub", "bass", "mud", "presence"}
    assert result["comparison"]["lufs"] == 0.0 and result["comparison"]["notes"] == []
    window = call_tool(_APP, "live_audio_analyze", {"file_path": loop, "start": 2, "duration": 1})
    assert window["kind"] == "one_shot" and window["file"]["analysed"] == [2.0, 3.0]


def test_audio_tool_refusals(tcp_bridge, song, tmp_path, monkeypatch):
    _APP.bridge.switch(host="127.0.0.1", port=tcp_bridge.port, token="")
    assert call_tool(_APP, "live_audio_analyze", {})["type"] == "bad_args"
    assert call_tool(_APP, "live_audio_analyze", {"file_path": "x", "kind": "song"})["type"] \
        == "bad_args"
    missing = call_tool(_APP, "live_audio_analyze", {"file_path": str(tmp_path / "no.wav")})
    assert missing["type"] == "not_found"
    midi = call_tool(_APP, "live_audio_analyze", {"track": "Bass", "slot": 0})
    assert midi["type"] == "invalid_state" and "live_theory_analyze" in midi["error"]
    # the audio clip of the stub set points at a file that is not on this disk
    assert call_tool(_APP, "live_audio_analyze", {"track": "Vocals", "slot": 0})["type"] \
        == "not_found"

    def no_deps():
        raise audio_analysis.MissingDependency("audio analysis needs numpy: "
                                               + audio_analysis.INSTALL_HINT)
    monkeypatch.setattr(audio_analysis, "_deps", no_deps)
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    refused = call_tool(_APP, "live_audio_analyze", {"file_path": str(wav)})
    assert refused["type"] == "unsupported" and "pip install" in refused["error"]


def test_production_guide_is_served_and_names_real_tools():
    import asyncio
    import re

    from darklive_mcp import server as server_mod

    assert server_mod.PRODUCTION_PATH.is_file()
    resources = asyncio.run(_APP.list_resources())
    assert any(str(r.uri) == server_mod.PRODUCTION_URI for r in resources)
    text = server_mod.PRODUCTION_PATH.read_text(encoding="utf-8")
    tools = {t.name for t in asyncio.run(_APP.list_tools())}
    mentioned = set(re.findall(r"`(live_[a-z_]+)", text))
    assert mentioned and mentioned <= tools, sorted(mentioned - tools)


def test_audio_tool_explains_a_file_locked_by_live(tcp_bridge, song, tmp_path, monkeypatch):
    from darklive_mcp.tools import analysis as analysis_tool
    _APP.bridge.switch(host="127.0.0.1", port=tcp_bridge.port, token="")
    loop = write_loop(tmp_path / "Print 0001.wav")
    real_open = open

    def busy(path, *args, **kwargs):
        if str(path) == loop:
            raise PermissionError(13, "Device or resource busy")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(analysis_tool, "open", busy, raising=False)
    result = call_tool(_APP, "live_audio_analyze", {"file_path": loop})
    assert result["type"] == "invalid_state"
    assert "closed and reopened" in result["error"] and "Print 0001.wav" in result["error"]
    monkeypatch.undo()
    assert analysis_tool._locked(loop) is False


# --------------------------------------------------------------------------- tempo

def _pattern(np, bpm, hits, seconds=40.0, rate=22050, steps=16):
    """A drum loop: ``hits`` = {instrument: {step: velocity}} on a grid of sixteenths."""
    rng = np.random.default_rng(1)
    out = np.zeros(int(seconds * rate))
    t = np.arange(int(0.25 * rate)) / rate
    noise = rng.standard_normal(len(t))
    sounds = {"kick": np.sin(2 * np.pi * (50 * t + 3 * (1 - np.exp(-t * 30)))) * np.exp(-t * 14),
              "snare": noise * np.exp(-t * 25), "hat": np.diff(noise, prepend=0) * np.exp(-t * 90)}
    step = 60.0 / bpm / 4.0
    for n in range(int(seconds / step)):
        for name, where in hits.items():
            level = where.get(n % steps, 0.0)
            at = int(n * step * rate)
            if level and at < len(out):
                sound = sounds[name][:len(out) - at]
                out[at:at + len(sound)] += level * sound
    return out


#: Halftime witch house: snare on 3, hats every three sixteenths — the pattern that read as 4/3.
_HALFTIME = {"kick": {0: 1.0, 10: 0.7}, "snare": {8: 0.8},
             "hat": {s: 0.6 for s in (0, 3, 6, 9, 12, 14)}}
_FOUR = {"kick": {s: 1.0 for s in (0, 4, 8, 12)}, "snare": {4: 0.5, 12: 0.5},
         "hat": {s: 0.4 for s in (2, 6, 10, 14)}}
_BREAK = {"kick": {0: 1.0, 10: 1.0}, "snare": {4: 0.8, 12: 0.8, 7: 0.3},
          "hat": {s: 0.4 for s in range(0, 16, 2)}}


def _tempo_of(np, *args, **kwargs):
    rate = 22050
    return audio_analysis._tempo(
        audio_analysis._onset_flux(_pattern(np, *args, **kwargs), rate), rate / 256.0)


@pytest.mark.parametrize("bpm,hits", [
    (66, _HALFTIME), (72, _HALFTIME), (85, _HALFTIME), (87, _HALFTIME), (101, _HALFTIME),
    (70, _BREAK), (90, _BREAK), (120, _FOUR), (133, _FOUR), (150, _FOUR), (174, _BREAK)])
def test_tempo_of_slow_halftime_and_fast_patterns(bpm, hits):
    np = pytest.importorskip("numpy")
    pytest.importorskip("soundfile")
    pytest.importorskip("pyloudnorm")
    found = _tempo_of(np, bpm, hits)
    readings = [found["bpm"]] + found.get("also_possible", [])
    # half/double is a question of counting; 4/3, 3/2 ... would be a wrong tempo
    assert any(abs(value / bpm - 1.0) < 0.01 for value in readings), found
    if 80 <= bpm <= 150:
        assert abs(found["bpm"] / bpm - 1.0) < 0.01, found


def test_tempo_uses_the_whole_file_and_reports_ambiguity():
    np = pytest.importorskip("numpy")
    pytest.importorskip("soundfile")
    pytest.importorskip("pyloudnorm")
    # 60 s of bare dotted hats, then the beat: the intro alone does not decide
    intro = _pattern(np, 87, {"hat": {s: 0.6 for s in (0, 3, 6, 9, 12, 14)}}, seconds=60.0)
    body = _pattern(np, 87, _HALFTIME, seconds=120.0)
    flux = audio_analysis._onset_flux(np.concatenate([intro, body]), 22050)
    assert abs(audio_analysis._tempo(flux, 22050 / 256.0)["bpm"] - 87.0) < 0.9
    # equally strong pulses of three and of four sixteenths: both tempos are offered
    both = _tempo_of(np, 87, {"hat": {s: 0.5 for s in range(0, 48, 3)},
                              "snare": {s: 1.0 for s in range(0, 48, 4)}}, steps=48)
    assert both["ambiguous"] == "tempo" and both["confidence"] < 0.5
    assert {round(c["bpm"]) for c in both["candidates"]} == {87, 116}
    assert _tempo_of(np, 124, _FOUR).get("ambiguous") in (None, "half_or_double")
    assert audio_analysis._tempo(np.zeros(5000), 86.0) == {}


def test_relative_major_and_minor_are_reported_as_ambiguous():
    """Db - Bbm - Fm - Gb: the same notes in Db major and Bb minor (trial build 3)."""
    pad = (chord([61, 65, 68], 0, 8) + chord([58, 61, 65], 8, 8) + chord([53, 56, 60], 16, 8)
           + chord([54, 58, 61], 24, 8))
    result = theory.analyze_parts([{"name": "Pad", "notes": pad, "length": 32}])
    names = {result["key"]["name"]} | {a["name"] for a in result["key"]["ambiguous"]}
    assert names == {"Db major", "Bb minor"} and result["key"]["confidence"] <= 0.5
    readings = {result["progression"], result["key"]["ambiguous"][0]["progression"]}
    assert readings == {"I vi iii IV", "III i v VI"}
    assert any("share all their notes" in text for text in result["suggestions"])
    assert all("root" not in c and "suffix" not in c for c in result["chords"])
    forced = theory.analyze_parts([{"name": "Pad", "notes": pad, "length": 32}],
                                  key={"tonic": 10, "mode": "minor"})
    assert "ambiguous" not in forced["key"] and forced["progression"] == "III i v VI"
    plain = chord([60, 64, 67], 0) + chord([53, 57, 60], 4) + chord([55, 59, 62], 8) \
        + chord([60, 64, 67], 12)
    clear = theory.analyze_parts([{"name": "Pad", "notes": plain, "length": 16}])
    assert clear["key"]["name"] == "C major" and "ambiguous" not in clear["key"]
