"""Serum 2 state codec and patch builder (darklive_mcp.serum2)."""

from __future__ import annotations

import json
import os
import struct
import wave
from pathlib import Path

import pytest

from darklive_mcp.serum2 import codec
from darklive_mcp.serum2 import patch as P
from darklive_mcp.tools.chains import normalize_recipe

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "remote_script" / "DarkLive" / "plugin_maps" / "serum2_vst3.json"


def _proc(built: P.Patch) -> dict:
    return codec.decode(built.processor)[1]


# --------------------------------------------------------------------------- codec

def test_cbor_round_trip_keeps_float_widths_and_order():
    value = {"b": 1.5, "a": 0.1, "n": -3, "s": "x", "l": [None, True, False, 2 ** 40],
             "raw": b"\x00\x01", "big": 1e300}
    data = codec.cbor_dumps(value)
    assert codec.cbor_loads(data) == value
    assert list(codec.cbor_loads(data)) == ["b", "a", "n", "s", "l", "raw", "big"]
    assert b"\xfa" + struct.pack(">f", 1.5) in data  # exact -> float32
    assert b"\xfb" + struct.pack(">d", 0.1) in data  # inexact -> float64


def test_template_state_round_trips_byte_identical():
    template = json.loads(MAP.read_text(encoding="utf-8"))["template_state"]
    for part in ("processor", "controller"):
        data = bytes.fromhex(template[part])
        header, raw_size, fmt, frame = codec.parse_container(data)
        raw = codec.zstd_decompress(frame, raw_size)
        body = codec.cbor_loads(raw)
        assert codec.cbor_dumps(body) == raw
        assert codec.build_container(header, raw, fmt, frame) == data


def test_raw_block_zstd_without_zstandard(monkeypatch):
    monkeypatch.setattr(codec, "_zstd", None)
    raw = bytes(range(256)) * 700  # > one 128 KiB block
    frame = codec.zstd_compress(raw)
    assert codec.zstd_decompress(frame, len(raw)) == raw
    header, body = codec.decode(codec.encode({"component": "processor"}, {"x": 1.0}))
    assert body == {"x": 1.0} and header["component"] == "processor"


def test_container_errors():
    with pytest.raises(codec.StateError):
        codec.decode(b"nope")
    legacy = codec.MAGIC + struct.pack("<Q", 3) + b"{}\x00" + b"\x00" * 16
    with pytest.raises(codec.StateError, match="legacy"):
        codec.decode(legacy)


def test_vstpreset_round_trip():
    data = codec.build_vstpreset(b"PROC", b"CONT")
    parsed = codec.parse_vstpreset(data)
    assert parsed["class_id"] == codec.SERUM2_CLASS_ID
    assert parsed["chunks"] == {"Comp": b"PROC", "Cont": b"CONT"}


def _preset_folder() -> Path | None:
    folders = [f / "Presets" for f in P.content_folders() if (f / "Presets").is_dir()]
    return folders[0] if folders else None


@pytest.mark.skipif(_preset_folder() is None, reason="Serum 2 presets not installed")
def test_factory_presets_round_trip():
    files = sorted(_preset_folder().rglob("*.SerumPreset"))[:60]
    assert files
    for path in files:
        data = path.read_bytes()
        header, raw_size, fmt, frame = codec.parse_container(data)
        raw = codec.zstd_decompress(frame, raw_size)
        assert codec.cbor_dumps(codec.cbor_loads(raw)) == raw, path.name


# --------------------------------------------------------------------------- units

@pytest.mark.parametrize("kind, value, expected", [
    ("cutoff", "425 Hz", 0.5), ("cutoff", "10.03 kHz", 0.9), ("cutoff", "3064 Hz", 0.75), ("cutoff", 0.3, 0.3),
    ("time", "500 ms", 0.5), ("time", "2 s", 2.0), ("sustain", "-12 dB", 0.5),
    ("amp", "-12 dB", 0.2512), ("mainvol", "-3 dB", 0.5012), ("wtpos", "100 %", 256.0),
    ("unit", "30 %", 0.3), ("hz", "1.2 kHz", 1200.0), ("bool", "on", 1.0),
    ("plain", "10 ct", 10.0),
])
def test_unit_conversions(kind, value, expected):
    assert P.convert(kind, value) == pytest.approx(expected, abs=2e-3)


def test_lfo_rates():
    assert P.lfo_rate("3 Hz") == (3.0, {"kParamBeatSync": 0.0})
    rate, extra = P.lfo_rate("1/4")
    assert 0.49 < (rate / 100) ** 0.25 < 0.56 and extra == {}
    assert P.lfo_rate("1/8T")[1] == {"kParamTriplets": 1.0}
    assert P.lfo_rate("1/16D")[1] == {"kParamDotted": 1.0}
    assert P.lfo_rate("2 bar")[0] < P.lfo_rate("bar")[0]
    with pytest.raises(P.PatchError, match="division"):
        P.lfo_rate("sometimes")


# --------------------------------------------------------------------------- patches

FULL = {
    "name": "Test Patch",
    "osc": {"A": {"level": "-6 dB", "unison": 3, "warp": "sync", "warp_amount": "30 %"},
            "B": {"octave": -1, "fine": "7 ct"}, "sub": {"shape": "square"}},
    "filter": {"1": {"type": "MG Low 24", "cutoff": "800 Hz", "res": 30,
                     "input": ["A", "B"]}},
    "env": {"2": {"attack": 0, "decay": "600 ms", "sustain": 0}},
    "lfo": {"1": {"shape": "sine", "rate": "1/4"}, "2": {"shape": "chaos", "mode": "free"}},
    "mod": [{"source": "LFO 1", "dest": "A Fine", "amount": 10, "bipolar": True},
            {"source": "LFO 1", "dest": "B Fine", "amount": 10, "bipolar": True},
            {"source": "Env 2", "dest": "Filter 1 Cutoff", "amount": 45},
            {"source": "Macro 1", "dest": "Reverb Wet", "amount": 50},
            {"source": "velocity", "dest": "A WT Pos", "amount": 20, "aux": "mod wheel"}],
    "fx": {"main": [{"type": "distortion", "mode": "downsample", "drive": 40, "mix": 60},
                    {"type": "delay", "time": "310 ms", "feedback": 35, "mix": 20},
                    {"type": "reverb", "type_": "hall", "size": 70, "mix": 30}],
           "bus1": [{"type": "chorus", "mix": 50}]},
    "global": {"mono": True, "legato": True, "porta": "60 ms", "poly": 4},
    "voice": {"random_detune": 10, "voices": [{"detune": -5}, {"pan": 20}]},
    "macros": {"1": {"name": "SPACE", "value": 30}},
    "routing": {"sub": {"to": "direct", "bus1": 40}},
}


def test_full_patch_sections():
    built = P.build_patch(FULL)
    proc = _proc(built)
    assert proc["Oscillator0"]["plainParams"]["kParamVolume"] == pytest.approx(0.5012, 1e-3)
    assert proc["Oscillator0"]["WTOsc0"]["plainParams"]["kParamWarpMenu"] == "kSync"
    assert proc["Oscillator0"]["WTOsc0"]["plainParams"]["kParamWarp"] == pytest.approx(0.3)
    assert proc["Oscillator1"]["plainParams"]["kParamEnable"] == 1.0
    assert proc["Oscillator4"]["SubOsc4"]["plainParams"]["kParamShape"] == "kSquare"
    f1 = proc["VoiceFilter0"]["plainParams"]
    assert f1["kParamEnable"] == 1.0 and f1["kParamType"] == "MgL24"
    assert P.cutoff_to_hz(f1["kParamFreq"]) == pytest.approx(800, rel=1e-3)
    assert proc["RoutingSlot1"]["plainParams"]["kParamRoutingDest"] == "kRoutingDestFilter"
    assert proc["RoutingSlot0"]["plainParams"] == "default"  # A -> Filter 1 is the default
    assert proc["LFO0"]["curveData"]["numPoints"] == 5
    assert proc["LFO0"]["plainParams"]["kParamDefaultMode"] == 0.0
    assert proc["LFO1"]["plainParams"]["kParamType"] == "Lorenz"
    main = proc["FXRack0"]["FX"]
    assert [e["type"] for e in main] == [0, 4, 6]
    assert main[0]["FXDistortion"]["plainParams"]["kParamMode"] == "kDownsample"
    assert main[0]["flex"] == [{}, {}]
    delay = main[1]["FXDelay"]["plainParams"]
    assert delay["kParamBeatSync"] == 0.0 and delay["kParamTimeL"] == delay["kParamTimeR"] == 0.31
    assert main[2]["FXReverb"]["plainParams"]["kParamType"] == "kHall"
    assert proc["FXRack1"]["FX"][0]["FXChorus"]["lfophasor"] == 0.0
    slots = [proc["ModSlot%d" % i] for i in range(5)]
    assert slots[0]["source"] == [6, 0] and slots[0]["destModuleTypeString"] == "Oscillator"
    assert (slots[0]["destModuleID"], slots[0]["destModuleParamID"]) == (0, 5)
    assert slots[0]["plainParams"] == {"kParamAmount": 10.0, "kParamBipolar": 1.0}
    assert slots[1]["destModuleID"] == 1
    assert (slots[2]["source"], slots[2]["destModuleTypeString"],
            slots[2]["destModuleParamName"]) == ([3, 0], "VoiceFilter", "kParamFreq")
    assert (slots[3]["destModuleTypeString"], slots[3]["destModuleID"],
            slots[3]["destModuleParamID"]) == ("FXReverb", 2, 1)
    assert slots[4]["source"] == [16, 1] and slots[4]["destModuleTypeString"] == "WTOsc"
    assert proc["ModSlot5"]["plainParams"] == "default"
    glob = proc["Global0"]["plainParams"]
    assert glob == {"kParamMonoToggle": 1.0, "kParamLegato": 1.0,
                    "kParamPortamentoTime": pytest.approx(0.06), "kParamPolyCount": 4.0}
    voice = proc["VoicePanel0"]["plainParams"]
    assert voice["kParamGlobalRandomOscDetune"] == 10.0 and voice["kParamVoice2Pan"] == 20.0
    assert proc["Macro0"]["name"] == "SPACE"
    assert proc["RoutingSlot4"]["plainParams"]["kParamRoutingDest"] == "kRoutingDestDirect"
    header, ctrl = codec.decode(built.controller)
    assert header["presetName"] == ctrl["presetName"] == "Test Patch"
    assert header["version"] == 9.0 and header["productVersion"] == "2.0.23"


def test_files_and_describe(tmp_path):
    built = P.build_patch(FULL)
    files = P.write_patch(built, "My / Patch", tmp_path)
    vst = Path(files["vstpreset"])
    assert vst.name == "My _ Patch.vstpreset"
    chunks = codec.parse_vstpreset(vst.read_bytes())["chunks"]
    assert set(chunks) == {"Comp", "Cont"}
    header, preset = codec.decode(Path(files["serum_preset"]).read_bytes())
    assert header["fileType"] == preset["fileType"] == "SerumPreset"
    assert preset["FXRack0"]["displayName"] == "" and "component" not in preset
    summary = P.describe_state(_proc(built))
    assert [fx["type"] for fx in summary["fx"]["main"]] == ["Distortion", "Delay", "Reverb"]
    assert summary["mod"][0]["source"] == "LFO 1" and summary["mod"][0]["bipolar"]
    assert summary["filter"]["1"]["Freq_hz"] == pytest.approx(800, rel=1e-3)
    assert set(summary["osc"]) == {"A", "B", "Sub"}


def test_empty_patch_is_init():
    proc = _proc(P.build_patch({}))
    init = P.init_state()["processor"]
    assert proc == init


@pytest.mark.parametrize("spec, message", [
    ({"oscs": {}}, "unknown patch section"),
    ({"osc": {"D": {}}}, "unknown oscillator"),
    ({"osc": {"A": {"levl": 1}}}, "unknown parameter 'levl'"),
    ({"filter": {"3": {}}}, "filter number"),
    ({"mod": [{"source": "LFO 11", "dest": "A Fine"}]}, "unknown mod source"),
    ({"mod": [{"source": "LFO 1", "dest": "Nowhere"}]}, "unknown mod dest"),
    ({"mod": [{"source": "LFO 1", "dest": "Delay Wet"}]}, "no such FX module"),
    ({"mod": [{"source": "LFO 1", "dest": "A Fine", "amount": 300}]}, "-100..100"),
    ({"fx": {"main": [{"type": "wobbler"}]}}, "unknown FX type"),
    ({"fx": {"side": []}}, "unknown rack"),
    ({"lfo": {"1": {"shape": "blob"}}}, "shape"),
    ({"raw": {"Nothing0": {}}}, "no module"),
])
def test_patch_errors(spec, message):
    with pytest.raises(P.PatchError, match=message):
        P.build_patch(spec)


def test_unknown_enum_value_warns():
    built = P.build_patch({"fx": {"main": [{"type": "reverb", "type_": "cathedral"}]}})
    assert any("cathedral" in w for w in built.state.warnings)


@pytest.mark.parametrize("dest, expected", [
    ("Osc B Semi", ("Oscillator", 1, 4, "Pitch")),
    ("C WT Pos", ("WTOsc", 2, 6, "TablePos")),
    ("Noise Pitch", ("NoiseOsc", 3, 0, "Color")),
    ("Sub Level", ("Oscillator", 4, 1, "Volume")),
    ("Filter 2 Res", ("VoiceFilter", 1, 4, "Reso")),
    ("Env 3 Release", ("Env", 2, 4, "Release")),
    ("LFO 10 Rate", ("LFO", 9, 0, "Rate")),
    ("Macro 8", ("Macro", 7, 0, "Value")),
    ("A Bus1", ("RoutingSlot", 0, 1, "FXBus1Level")),
    ("Filter 1 Bus2", ("RoutingSlot", 5, 2, "FXBus2Level")),
    ("Main Vol", ("Global", 0, 0, "MasterVolume")),
    ("Porta Time", ("Global", 0, 3, "PortamentoTime")),
    ("Master Tuning", ("Global", 0, 1, "MasterTuning")),
    ("LFO Scaling", ("VoicePanel", 0, 59, "GlobalScalingLfoTime")),
])
def test_mod_destinations(dest, expected):
    state = P.load_base(None)
    assert P.parse_dest(state, dest) == expected


def test_fx_destinations_by_rack_and_position():
    state = P.load_base(None)
    P._fx_section(state, {"main": [{"type": "eq"}], "bus2": [{"type": "delay"}]})
    assert P.parse_dest(state, "FX bus2 1 feedback") == ("FXDelay", 200, 9, "Feedback")
    assert P.parse_dest(state, "EQ Gain1") == ("FXEQ", 0, 5, "Gain1")


def _wav(path: Path, frames: int, channels: int = 1, rate: int = 44100) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames * channels)


def test_content_lookup_and_audio_info(tmp_path, monkeypatch):
    tables = tmp_path / "Tables" / "S2 Tables" / "Analog"
    tables.mkdir(parents=True)
    _wav(tables / "DM - OSCAR.wav", 4096, 2, 48000)
    _wav(tables / "Other.wav", 2048)
    monkeypatch.setenv("DARKLIVE_SERUM2_CONTENT", str(tmp_path))
    path, root = P.find_content("Tables", "dm oscar", (".wav",))
    assert path.relative_to(root).as_posix() == "S2 Tables/Analog/DM - OSCAR.wav"
    assert P.audio_info(path) == {"numChannels": 2, "numFrames": 4096, "sampleRate": 48000}
    with pytest.raises(P.PatchError, match="no Tables file"):
        P.find_content("Tables", "nothing like it", (".wav",))
    proc = _proc(P.build_patch({"osc": {"B": {"wavetable": "S2 Tables/Analog/DM - OSCAR"}}}))
    wt = proc["Oscillator1"]["WTOsc1"]
    assert wt["relativePathToWT"] == "S2 Tables/Analog/DM - OSCAR.wav"
    assert (wt["numFrames"], wt["numChannels"], wt["sampleRate"]) == (4096, 2, 48000)


def test_base_preset_is_split_into_processor_and_controller(tmp_path):
    init = P.init_state()
    body = dict(init["processor"])
    body.pop("component")
    body.update({k: v for k, v in init["controller"].items()
                 if k not in body and k != "component"})
    body["FXRack0"] = {"FX": [], "plainParams": "default", "displayName": "Main FX"}
    body["Global0"] = {"plainParams": {"kParamMonoToggle": 1.0}}
    body.update({"fileType": "SerumPreset", "presetName": "Base", "version": 5.0,
                 "productVersion": "2.0.13"})
    preset = tmp_path / "Base.SerumPreset"
    preset.write_bytes(codec.encode({"fileType": "SerumPreset", "presetName": "Base",
                                     "version": 5.0, "productVersion": "2.0.13"}, body))
    built = P.build_patch({"base": str(preset), "global": {"legato": True}})
    proc = _proc(built)
    header, ctrl = codec.decode(built.controller)
    assert proc["Global0"]["plainParams"] == {"kParamMonoToggle": 1.0, "kParamLegato": 1.0}
    assert "displayName" not in proc["FXRack0"] and ctrl["FXRack0"]["displayName"] == "Main FX"
    assert "presetName" not in proc and ctrl["presetName"] == "Base"
    assert proc["version"] == 5.0 and header["productVersion"] == "2.0.13"
    assert built.state.base == "Base"


# --------------------------------------------------------------------------- chains

def test_chain_step_with_patch_is_validated():
    plan, problems = normalize_recipe([{"plugin": "Serum 2",
                                        "patch": {"global": {"mono": True}}}])
    assert problems == [] and plan["steps"][0]["patch"]
    _plan, problems = normalize_recipe([{"plugin": "Serum 2", "patch": {"osc": {"Q": {}}}}])
    assert "unknown oscillator" in problems[0]
    _plan, problems = normalize_recipe([{"device": "Utility", "patch": {}}])
    assert "Serum 2 plugin step" in problems[0]


# --------------------------------------------------------------------------- value types

@pytest.mark.parametrize("kind, value, expected", [
    ("sustain", "-inf dB", 0.0), ("sustain", "-∞ dB", 0.0), ("amp", "-inf dB", 0.0),
    ("level", "0 dB", 0.5), ("level", "+3 dB", 0.5943), ("level", "-12 dB", 0.25),
    ("level", "+12 dB", 0.9976), ("level", "+12.04 dB", 1.0), ("level", "-inf dB", 0.0), ("level", "50 %", 0.5),
])
def test_level_and_silence_conversions(kind, value, expected):
    assert P.convert(kind, value) == pytest.approx(expected, abs=2e-3)


def _plain_values(body):
    for key, value in body.items():
        if key == "plainParams" and isinstance(value, dict):
            yield from value.items()
        elif isinstance(value, dict):
            yield from _plain_values(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    yield from _plain_values(item)


def test_silent_sustain_and_fx_level_db_are_numbers():
    built = P.build_patch({
        "env": {"1": {"sustain": "-inf dB"}},
        "osc": {"A": {"level": "-inf dB"}},
        "fx": {"main": [{"type": "distortion", "level": "+3 dB"},
                        {"type": "reverb", "level": "-6 dB"}]}})
    _header, body = codec.decode(built.processor)
    assert body["Env0"]["plainParams"]["kParamSustain"] == 0.0
    assert body["Oscillator0"]["plainParams"]["kParamVolume"] == 0.0
    fx = body["FXRack0"]["FX"]
    assert fx[0]["FXDistortion"]["plainParams"]["kParamLevelOut"] == pytest.approx(0.5943, 1e-3)
    assert fx[1]["FXReverb"]["plainParams"]["kParamLevelOut"] == pytest.approx(0.354, 1e-3)
    for name, value in _plain_values(body):
        assert not isinstance(value, str) or name in ("kParamType", "kParamMode",
                                                      "kParamRoutingDest"), name


@pytest.mark.parametrize("spec, message", [
    ({"env": {"1": {"sustain": "loud"}}}, "Env Sustain: cannot read 'loud'"),
    ({"filter": {"1": {"cutoff": "-inf"}}}, "not a finite number"),
    ({"osc": {"A": {"fine": "+inf"}}}, "not a value|not a finite"),
    ({"fx": {"main": [{"type": "dist", "level": "+15 dB"}]}}, "maximum"),
    ({"fx": {"main": [{"type": "delay", "feedback": "lots"}]}}, "cannot read 'lots'"),
    ({"raw": {"Global0": {"kParamMasterVolume": "-6 dB"}}}, "Serum would ignore"),
    ({"raw": {"Env0": {"kParamAttack": None}}}, "needs a number"),
    ({"fx": {"main": [{"type": "delay", "time": "1/8", "timer": "200 ms"}]}}, "one BPM/MS"),
    ({"fx": {"main": [{"type": "delay", "time": "1/3"}]}}, "synced times are"),
    ({"fx": {"main": [{"type": "delay", "time": "3 Hz"}]}}, "give ms/s"),
])
def test_values_serum_would_drop_fail_before_writing(spec, message):
    with pytest.raises(P.PatchError, match=message):
        P.build_patch(spec)


def test_check_types_allows_known_strings_only():
    P.check_types({"LFO0": {"plainParams": {"kParamMode": "Envelope"}},
                   "FXRack0": {"FX": [{"FXDistortion": {"plainParams": {"kParamMode": "kTube"}}}]}})
    with pytest.raises(P.PatchError, match=r"FXDelay\.kParamMode"):
        P.check_types({"FXRack0": {"FX": [{"FXDelay": {"plainParams": {"kParamMode": "x"}}}]}})
    with pytest.raises(P.PatchError, match="not finite"):
        P.check_types({"Env0": {"plainParams": {"kParamDecay": float("nan")}}})


def test_raw_numbers_and_bools_become_floats():
    built = P.build_patch({"raw": {"Global0": {"kParamMonoToggle": True,
                                               "kParamPolyCount": 4}}})
    _header, body = codec.decode(built.processor)
    params = body["Global0"]["plainParams"]
    assert params["kParamMonoToggle"] == 1.0 and isinstance(params["kParamPolyCount"], float)


@pytest.mark.skipif(_preset_folder() is None, reason="Serum 2 presets not installed")
def test_factory_presets_pass_the_type_check():
    for path in sorted(_preset_folder().rglob("*.SerumPreset"))[::25]:
        _header, body = codec.decode(path.read_bytes())
        P.check_types(body)


# --------------------------------------------------------------------------- delay sync

@pytest.mark.parametrize("value, expected", [
    ("1/4", (0.0832, 1.0)), ("1/8", (0.0387, 1.0)), ("1/8D", (0.0387, 1.5)),
    ("1/8 dotted", (0.0387, 1.5)), ("1/16.", (0.025, 1.5)), ("1/4T", (0.0832, 2 / 3)),
    ("1/8 trip", (0.0387, 2 / 3)), ("1 bar", (0.25, 1.0)), ("4/4", (0.25, 1.0)),
    ("2 bars", (0.35, 1.0)), ("4/1", (0.75, 1.0)), ("310 ms", None), (0.31, None),
])
def test_delay_sync_divisions(value, expected):
    result = P.delay_sync(value)
    assert result == (pytest.approx(expected) if expected else None)


def _delay(spec):
    _header, body = codec.decode(P.build_patch({"fx": {"main": [
        {"type": "delay", **spec}]}}).processor)
    return body["FXRack0"]["FX"][0]["FXDelay"]["plainParams"]


def test_delay_time_sets_both_channels_and_sync():
    params = _delay({"time": "1/8D"})
    assert params["kParamTimeL"] == params["kParamTimeR"] == 0.0387
    assert params["kParamOffsetL"] == params["kParamOffsetR"] == 1.5
    assert "kParamBeatSync" not in params  # default: synced
    params = _delay({"time": "1/4T", "timer": "1/4"})
    assert params["kParamOffsetL"] == pytest.approx(2 / 3) and "kParamOffsetR" not in params
    params = _delay({"time": "310 ms"})
    assert params["kParamTimeL"] == params["kParamTimeR"] == pytest.approx(0.31)
    assert params["kParamBeatSync"] == 0.0
    params = _delay({"timel": "300 ms", "timer": "450 ms"})
    assert (params["kParamTimeL"], params["kParamTimeR"]) == pytest.approx((0.3, 0.45))
    params = _delay({"time": 0.05})  # a raw value leaves the sync switch alone
    assert params["kParamTimeL"] == 0.05 and "kParamBeatSync" not in params


# --------------------------------------------------------------------------- describe

def test_describe_shows_units_and_guessed_sources():
    built = P.build_patch({
        "osc": {"A": {"level": "-6 dB"}},
        "env": {"2": {"attack": "5 ms", "sustain": "-inf dB", "release": "1.5 s"}},
        "global": {"porta": "60 ms"},
        "mod": [{"source": 21, "dest": "A Fine", "amount": 5},
                {"source": 45, "dest": "A Pan", "amount": 5}],
        "fx": {"main": [{"type": "delay", "time": "1/8D"}, {"type": "delay", "time": "250 ms"},
                        {"type": "distortion", "level": "+3 dB"}]}})
    _header, body = codec.decode(built.processor)
    out = P.describe_state(body)
    assert out["osc"]["A"]["Volume_db"] == "-6.0 dB"
    assert out["env"]["2"]["units"] == {"attack": "5 ms", "release": "1.50 s",
                                        "sustain": "-inf dB"}
    assert out["global"]["PortamentoTime_ms"] == "60 ms"
    assert out["mod"][0]["source"] == "source 21 (Note-on Random 1?)"
    assert out["mod"][1]["source"] == "source 45"
    delay1, delay2, dist = out["fx"]["main"]
    assert delay1["units"] == {"sync": "BPM", "timeL": "1/8 dotted", "timeR": "1/8 dotted"}
    assert delay2["units"] == {"sync": "MS", "timeL": "250 ms", "timeR": "250 ms"}
    assert dist["units"] == {"level": "3.0 dB"}


def test_delay_sync_switch():
    assert _delay({"sync": False})["kParamBeatSync"] == 0.0
    assert "kParamBeatSync" not in _delay({"sync": True, "time": "1/4"})
    assert _delay({"sync": "off", "time": 0.2})["kParamBeatSync"] == 0.0
    assert _delay({"time": "1/4"}).get("kParamBeatSync") is None
    for bad in ({"sync": True, "time": "300 ms"}, {"sync": False, "time": "1/8"}):
        with pytest.raises(P.PatchError, match="does not fit"):
            _delay(bad)


def test_cutoff_law_matches_serum_display():
    # Serum's Freq display read through Live (same for all types but "Add Bass")
    for x, hz in ((0.1, 18), (0.3, 88), (0.5, 425), (0.7, 2064), (0.9, 10025)):
        assert P.cutoff_to_hz(x) == pytest.approx(hz, rel=4e-3, abs=0.6)


# --------------------------------------------------------------------------- pitch amounts

@pytest.mark.parametrize("dest, amount, bipolar, expected", [
    ("A Semi", "-12 st", False, -50.0), ("A Semi", "+7 st", False, 7 / 24 * 100),
    ("A Coarse", "-12 st", False, -9.375), ("B Crs", "1 st", False, 0.78125),
    ("A Coarse", "+64 st", True, 100.0), ("C Fine", "50 ct", False, 25.0),
    ("A Fine", "10 ct", True, 10.0), ("A Octave", "-1 oct", False, -12.5),
    ("A Semi", "-25 %", False, -25.0), ("A Semi", -25, False, -25.0),
])
def test_mod_amount_in_semitones(dest, amount, bipolar, expected):
    built = P.build_patch({"mod": [{"source": "Env 2", "dest": dest, "amount": amount,
                                    "bipolar": bipolar}]})
    _header, body = codec.decode(built.processor)
    assert body["ModSlot0"]["plainParams"]["kParamAmount"] == pytest.approx(expected)


@pytest.mark.parametrize("dest, amount, message", [
    ("Filter 1 Cutoff", "3 st", "needs a pitch destination"),
    ("Master Tuning", "2 st", "range in st is not known"),
    ("A Semi", "25 st", "beyond the range"),
    ("A Coarse", "200 st", "beyond the range"),
    ("A Semi", "7 Hz", "use %"),
])
def test_mod_amount_pitch_errors(dest, amount, message):
    with pytest.raises(P.PatchError, match=message):
        P.build_patch({"mod": [{"source": "LFO 1", "dest": dest, "amount": amount}]})


def test_describe_shows_pitch_amounts():
    built = P.build_patch({"mod": [
        {"source": "Env 2", "dest": "A Semi", "amount": "-12 st"},
        {"source": "Env 2", "dest": "A Coarse", "amount": "+7 st"},
        {"source": "LFO 1", "dest": "B Fine", "amount": "10 ct", "bipolar": True},
        {"source": "LFO 1", "dest": "Filter 1 Cutoff", "amount": 30}]})
    _header, body = codec.decode(built.processor)
    mods = P.describe_state(body)["mod"]
    assert [m.get("amount_pitch") for m in mods] == ["-12 st", "7 st", "±10 ct", None]


# --------------------------------------------------------------------------- sample oscillators

def _silent_wav(path: Path, frames: int = 4410, channels: int = 1) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setparams((channels, 2, 44100, 0, "NONE", ""))
        handle.writeframes(b"\0\0" * frames * channels)
    return path


@pytest.fixture
def content(tmp_path, monkeypatch):
    """A small "Serum 2 Presets" folder; the real one, if any, is hidden."""
    root = tmp_path / "Serum 2 Presets"
    _silent_wav(root / "Samples" / "Factory" / "Test Brass C2.wav")
    _silent_wav(root / "Tables" / "Test Table.wav", 2048)
    multi = root / "Multisamples" / "Factory" / "Test Keys.sfz"
    _silent_wav(multi.parent / "Test Keys Samples" / "a C3.wav")
    multi.write_text("// made for a test sample=none.wav\n<group> amp_veltrack=35\n<region> "
                     "sample=Test Keys Samples\\a C3.wav lokey=0 hikey=127\n", encoding="utf-8")
    monkeypatch.setattr(P, "content_folders", lambda: [root])
    return root


def _osc(spec: dict, slot: int = 0) -> dict:
    return _proc(P.build_patch({"osc": {"ABC"[slot]: spec}}))["Oscillator%d" % slot]


def test_granular_with_a_user_sample_outside_the_serum_folder(content, tmp_path):
    sample = _silent_wav(tmp_path / "мои сэмплы" / "choir.wav", 8820, 2)
    osc = _osc({"type": "granular", "sample": str(sample), "density": "12 grains",
                "grain_length": "180 ms", "scan_rate": "20 %", "loop": "pingpong",
                "window": "Gaussian", "random_pan": 60, "rand_pitch": "0.5", "start": "10 %"})
    inner = osc["GranularOsc0"]
    assert osc["plainParams"]["kParamType"] == "kOsc_Granular"
    assert osc["plainParams"]["kParamLoopMode"] == "kPingPong"
    assert osc["plainParams"]["kParamStart"] == 10.0
    assert inner["samplePath"] == str(sample) and "samplePathRelative" not in inner
    assert (inner["numChannels"], inner["numFrames"], inner["sampleRate"]) == (2, 8820, 44100)
    params = inner["plainParams"]
    assert params["kParamDensity"] == pytest.approx(25.6)
    assert params["kParamGrainLength"] == pytest.approx(0.18)
    assert params["kParamWindowShape"] == "kWindowGaussian"
    assert params["kParamRandomPan"] == 60.0 and params["kParamRandomPitch"] == 0.5
    assert "kParamDensityMode" not in params and "kParamLengthMode" not in params


def test_serum_folder_samples_are_relative_and_take_the_root_from_the_name(content):
    full = content / "Samples" / "Factory" / "Test Brass C2.wav"
    for name in ("Test Brass C2", "Factory/Test Brass C2.wav", str(full)):
        inner = _osc({"type": "spectral", "sample": name})["SpectralOsc0"]
        assert inner["samplePathRelative"] == "Factory/Test Brass C2.wav"
        assert inner["baseNote"] == 48 and "samplePath" not in inner and inner["flex"]
    inner = _osc({"type": "sample", "sample": "Test Brass C2", "root": "F#3"})["SampleOsc0"]
    assert inner["baseNote"] == 66


@pytest.mark.parametrize("values, density, length, labels", [
    ({}, None, None, ("7.5 grains", "625 ms")),
    ({"density": 30}, None, None, ("30 grains", "625 ms")),
    ({"density": "20 Hz", "grain_length": "150 %"}, "kDensityFree", "kLengthPercent",
     ("20 Hz", "150 %")),
    ({"density": "1/16", "grain_length": "1 bar"}, "kDensityBPM", "kLengthBPM",
     ("1/16", "1 bar")),
    ({"density": 440, "density_mode": "hz", "size": "2 s"}, "kDensityFree", None,
     ("440 Hz", "2.00 s")),
    ({"size": "400 %"}, None, "kLengthPercent", ("7.5 grains", "400 %")),
])
def test_density_and_length_units(content, values, density, length, labels):
    osc = _osc({"type": "granular", "sample": "Test Brass C2", **values})
    params = osc["GranularOsc0"]["plainParams"]
    params = params if isinstance(params, dict) else {}
    assert params.get("kParamDensityMode") == density
    assert params.get("kParamLengthMode") == length
    assert (P.grain_label("Density", params), P.grain_label("GrainLength", params)) == labels


@pytest.mark.parametrize("bands", [P.S.LFO_SYNC_BANDS, P.S.LENGTH_SYNC_BANDS])
def test_every_grain_division_lands_in_its_own_band(bands):
    density = bands is P.S.LFO_SYNC_BANDS
    for _start, label in bands:
        params: dict = {}
        P._grain_time("Density" if density else "GrainLength", label, params, False, "A")
        assert P.grain_label("Density" if density else "GrainLength", params) == label


def test_position_turns_on_manual_mode(content):
    spec = {"type": "granular", "sample": "Test Brass C2", "position": 40}
    assert _osc(spec)["plainParams"]["kParamManualPositionMode"] == 1.0
    assert _osc({**spec, "manual_position": False})["plainParams"][
        "kParamManualPositionMode"] == 0.0
    with pytest.raises(P.PatchError, match="use start"):
        _osc({**spec, "type": "sample"})


def test_multisample_from_sfz(content, tmp_path):
    osc = _osc({"type": "multisample", "sample": "Test Keys", "env_attack": "200 ms",
                "env_sustain": "-12 dB", "vel_track": 50}, 1)
    inner = osc["MultiSampleOsc1"]
    assert osc["plainParams"]["kParamType"] == "kOsc_MultiSample"
    assert inner["sfzPathRelative"] == "Factory/Test Keys.sfz"
    assert inner["plainParams"]["kParamEnvOverride"] == 1.0
    assert inner["plainParams"]["kParamVelTrackOverride"] == 1.0
    assert inner["plainParams"]["kParamEnvSustain"] == pytest.approx(0.5012, abs=1e-3)
    sfz = tmp_path / "own.sfz"
    sfz.write_text("<region> sample=gone.wav\n", encoding="utf-8")
    with pytest.raises(P.PatchError, match="missing: gone.wav"):
        _osc({"multisample": str(sfz)})
    _silent_wav(tmp_path / "gone.wav")
    assert _osc({"multisample": str(sfz)})["MultiSampleOsc0"]["sfzPath"] == str(sfz)


def test_warp_names_follow_the_menu_of_each_type(content):
    base = {"sample": "Test Brass C2"}
    inner = _osc({"type": "spectral", "warp": "Smear", "warp_amount": 0.4, **base})
    assert inner["SpectralOsc0"]["plainParams"] == {"kParamWarpMenu": "kSmear",
                                                    "kParamWarp": 0.4}
    for slot, name, value in ((0, "FM (B)", "kFM_OSC"), (1, "FM (A)", "kFM_OSC"),
                              (1, "FM (C)", "kFM_OSC2"), (2, "RM (B)", "kRM_OSC2"),
                              (0, "tape sat", "kDistTapeSat"), (0, "fm (osc)", "kFM_OSC")):
        inner = _osc({"type": "granular", "warp": name, **base}, slot)["GranularOsc%d" % slot]
        assert inner["plainParams"]["kParamWarpMenu"] == value
    with pytest.raises(P.PatchError, match="oscillator itself"):
        _osc({"type": "granular", "warp": "FM (A)", **base})
    with pytest.raises(P.PatchError, match="unknown value 'smear'"):
        _osc({"type": "granular", "warp": "smear", **base})
    params = _osc({"warp": "off", "wt_pos": 5})["WTOsc0"]["plainParams"]
    assert "kParamWarpMenu" not in params


@pytest.mark.parametrize("spec, message", [
    ({"type": "granulator"}, "unknown type 'granulator'"),
    ({"type": "granular"}, "needs a \"sample\""),
    ({"sample": "Test Brass C2"}, "a sample needs a type"),
    ({"type": "granular", "wavetable": "Test Table"}, "not a wavetable"),
    ({"type": "wavetable", "sample": "Test Brass C2"}, "takes \"wavetable\""),
    ({"type": "granular", "sample": "No Such Sample"}, "no Samples file matches"),
    ({"type": "granular", "sample": "C:/nope/none.wav"}, "file not found"),
    ({"type": "granular", "sample": "/nope/none.wav"}, "file not found|no Samples file"),
    ({"type": "granular", "sample": "Test Brass C2", "density": "31 grains"}, "out of range"),
    ({"type": "granular", "sample": "Test Brass C2", "density": "2 kHz"}, "out of range"),
    ({"type": "granular", "sample": "Test Brass C2", "density": "80 ms"}, "cannot use"),
    ({"type": "granular", "sample": "Test Brass C2", "density": "lots"}, "cannot read"),
    ({"type": "granular", "sample": "Test Brass C2", "grain_length": 80}, '80 ms'),
    ({"type": "granular", "sample": "Test Brass C2", "density": "20 Hz",
      "density_mode": "bpm"}, "does not fit"),
    ({"type": "granular", "sample": "Test Brass C2", "random_pan": 300}, "out of range"),
    ({"type": "granular", "sample": "Test Brass C2", "random_pan": "3 Hz"}, "percentage"),
    ({"type": "granular", "sample": "Test Brass C2", "window": "square"}, "unknown value"),
    ({"type": "granular", "sample": "Test Brass C2", "loop": "sideways"}, "unknown value"),
    ({"type": "granular", "sample": "Test Brass C2", "wt_pos": 3}, "unknown parameter"),
    ({"type": "granular", "sample": "Test Brass C2", "root": "H2"}, "not a note"),
    ({"type": "granular", "sample": "Test Brass C2", "scan_rate": 300}, "out of range"),
    ({"type": "sample", "sample": "Test Brass C2", "density": 4}, "unknown parameter"),
    ({"type": "spectral", "sample": "Test Brass C2", "freq_hi": "30 kHz"}, "out of range"),
    ({"level": "+3 dB"}, "out of range"), ({"octave": 7}, "out of range"),
])
def test_bad_sample_oscillators_fail_before_writing(content, spec, message):
    with pytest.raises(P.PatchError, match=message):
        P.build_patch({"osc": {"A": spec}})


def test_unplayable_files_are_refused(content, tmp_path):
    for name, data, message in (("a.mp3", b"ID3", "stays silent"), ("b.wav", b"junk", "not a WAV"),
                                ("c.wav", b"RIFF\0\0\0\0WAVEfmt ", "no audio|cannot read")):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(P.PatchError, match=message):
            _osc({"type": "sample", "sample": str(tmp_path / name)})
    with pytest.raises(P.PatchError, match="no audio data"):
        _osc({"type": "sample", "sample": str(_silent_wav(tmp_path / "empty.wav", 0))})
    with pytest.raises(P.PatchError, match="is a folder"):
        _osc({"type": "sample", "sample": str(tmp_path)})


def test_audio_info_reads_aiff(tmp_path):
    path = tmp_path / "x.aif"
    comm = struct.pack(">hIh", 2, 1234, 16) + struct.pack(">HQ", 16383 + 15, 44100 << 48)
    path.write_bytes(b"FORM\0\0\0\0AIFF" + b"NAME" + struct.pack(">I", 3) + b"abc\0"
                     + b"COMM" + struct.pack(">I", 18) + comm)
    assert P.audio_info(path) == {"numChannels": 2, "numFrames": 1234, "sampleRate": 44100}


@pytest.mark.parametrize("spec, dest, expected", [
    ("granular", "A Density", ("GranularOsc", 0, 6, "Density")),
    ("granular", "A Grain Length", ("GranularOsc", 0, 7, "GrainLength")),
    ("granular", "A Random Pan", ("GranularOsc", 0, 16, "RandomPan")),
    ("granular", "A Warp", ("GranularOsc", 0, 0, "Warp")),
    ("granular", "A Scan Rate", ("Oscillator", 0, 13, "ScanRate")),
    ("granular", "A Start", ("Oscillator", 0, 10, "Start")),
    ("granular", "A Fine", ("Oscillator", 0, 5, "Fine")),
    ("spectral", "A Freq Hi", ("SpectralOsc", 0, 9, "FreqHi")),
    ("sample", "A Loop Start", ("Oscillator", 0, 17, "LoopStart")),
])
def test_sample_oscillator_mod_dests(content, spec, dest, expected):
    state = P.build_patch({"osc": {"A": {"type": spec, "sample": "Test Brass C2"}}}).state
    assert P.parse_dest(state, dest) == expected
    assert P.parse_dest(P.build_patch({}).state, "A Position")[0] == "WTOsc"
    with pytest.raises(P.PatchError, match="no wavetable position"):
        P.parse_dest(state, "A WT Pos")


def test_position_dest_needs_manual_mode(content):
    spec = {"type": "granular", "sample": "Test Brass C2"}
    mod = [{"source": "LFO 1", "dest": "A Position", "amount": 20}]
    assert "manual position" in P.build_patch({"osc": {"A": spec}, "mod": mod}).state.warnings[0]
    built = P.build_patch({"osc": {"A": {**spec, "position": 30}}, "mod": mod})
    assert built.state.warnings == []
    assert _proc(built)["ModSlot0"]["destModuleParamID"] == 16


def test_describe_and_rebase_sample_oscillators(content, tmp_path):
    built = P.build_patch({"osc": {"A": {"type": "granular", "sample": "Test Brass C2",
                                         "density": "12 grains"}, "B": {"wt_pos": 3}}})
    shown = P.describe_state(_proc(built))["osc"]
    assert shown["A"]["type"] == "granular" and shown["B"]["type"] == "wavetable"
    assert shown["A"]["sample"] == "Factory/Test Brass C2.wav" and shown["A"]["root"] == "C2"
    assert shown["A"]["units"] == {"density": "12 grains", "grain_length": "625 ms"}
    assert "wavetable" not in shown["A"] and shown["A"]["LoopMode"] == "kNone"
    preset = tmp_path / "base.SerumPreset"
    preset.write_bytes(built.serum_preset())
    # a new sample keeps the type and settings, and drops what described the old file
    sample = _silent_wav(tmp_path / "other.wav")
    osc = _proc(P.build_patch({"base": str(preset),
                               "osc": {"A": {"sample": str(sample)}}}))["Oscillator0"]
    assert osc["GranularOsc0"]["samplePath"] == str(sample)
    assert not {"samplePathRelative", "baseNote"} & set(osc["GranularOsc0"])
    assert osc["GranularOsc0"]["plainParams"]["kParamDensity"] == pytest.approx(25.6)
    back = _proc(P.build_patch({"base": str(preset),
                                "osc": {"A": {"wavetable": "Test Table"}}}))["Oscillator0"]
    assert "kParamType" not in back["plainParams"]
    (content / "Samples" / "Factory" / "Test Brass C2.wav").unlink()
    assert "not found" in P.build_patch({"base": str(preset)}).state.warnings[0]


def test_exposed_slot_names_follow_the_oscillator_type(content):
    built = P.build_patch({"osc": {"A": {"type": "granular", "sample": "Test Brass C2"},
                                   "B": {"wt_pos": 3},
                                   "C": {"type": "spectral", "sample": "Test Brass C2"}}})
    types = P.sample_osc_types(built.state)
    assert types == {"A": "GranularOsc", "C": "SpectralOsc"}
    asked = ["sound_design", "A Density", "A Grain Length", "A Window Shape", "A Rand Warp 2",
             "A Level", "A Warp", "B WT Pos", "C Freq Hi", "Filter 1 Freq"]
    names = P.expose_names(asked, types)
    assert names == ["sound_design", "A WT Pos", "A Uni WT Pos", "A Param45", "A Param55",
                     "A Level", "A Warp", "B WT Pos", "C Rand Phase", "Filter 1 Freq"]
    known = {p[0] for p in json.loads(MAP.read_text(encoding="utf-8"))["parameters"]}
    assert set(names) - {"sound_design"} <= known
    assert P.renamed_slots(["A WT Pos", "B WT Pos", "A Param45", "FX Main Param 1"],
                           types) == ["A WT Pos", "A Param45"]
