"""Serum 2 state schema: module names, parameter ids, mod sources, FX types and units.

Everything here was read from Serum 2's own files (626 factory presets, 240 FX chains) and
calibrated on Serum 2.0.23 in Live 12.4.6 by loading known plain values and reading the VST3
display. Full write-up: ``docs/SERUM2_STATE.md``.

Ids: a VST3 ParameterId is ``block * 1000000 + instance * 1000 + index`` and ``index`` is the
``destModuleParamID`` of a mod-matrix slot. Oscillator indexes >= 33 belong to the oscillator's
sub-module (``WTOsc`` / ``NoiseOsc`` / ``SubOsc``) at ``index - 33``.
"""

from __future__ import annotations

import math

# --------------------------------------------------------------------------------------
# modules
# --------------------------------------------------------------------------------------

#: oscillator slots -> Oscillator<n>
OSC_SLOTS = {"a": 0, "b": 1, "c": 2, "noise": 3, "n": 3, "sub": 4, "s": 4}
OSC_LABEL = {0: "A", 1: "B", 2: "C", 3: "Noise", 4: "Sub"}

#: Oscillator<n>.plainParams index -> kParam name (dest ids of the mod matrix)
OSC_PARAMS = {
    0: "Enable", 1: "Volume", 2: "Pan", 3: "Octave", 4: "Pitch", 5: "Fine", 6: "CoarsePit",
    7: "PitchRatio", 8: "HzOffset", 9: "PitchTrack", 10: "Start", 11: "End", 12: "Reverse",
    13: "ScanRate", 14: "ScanBPMRate", 15: "ScanKeyTrack", 16: "Position", 17: "LoopStart",
    18: "LoopEnd", 19: "LoopCrossfade", 20: "LoopMode", 21: "LoopStartLink",
    22: "SlicingSingleSlice", 23: "SlicingPlayToEnd", 24: "Unison", 25: "UnisonStack", 26: "Detune",
    27: "DetuneWid", 28: "UnisonStereo", 29: "UnisonSpan", 30: "RandomStart",
    31: "UnisonWarp", 32: "UnisonWarp2",
}
WTOSC_PARAMS = {
    0: "Warp", 1: "WarpVar", 2: "WarpMenu", 3: "Warp2", 4: "WarpVar2", 5: "WarpMenu2",
    6: "TablePos", 7: "UnisonWTPos", 8: "InitialPhase", 9: "RandomPhase",
}
NOISEOSC_PARAMS = {0: "Color", 1: "Fine", 2: "InitialPhase", 3: "RandomPhase"}
SUBOSC_PARAMS = {0: "Shape", 1: "InitialPhase", 2: "ContiguousPhase"}
FILTER_PARAMS = {
    0: "Enable", 1: "Wet", 2: "Type", 3: "Freq", 4: "Reso", 5: "Drive", 6: "Var", 7: "Stereo",
    8: "LevelOut", 9: "X", 10: "Y",
}
ENV_PARAMS = {
    0: "Attack", 1: "Hold", 2: "Decay", 3: "Sustain", 4: "Release", 5: "Curve1", 6: "Curve2",
    7: "Curve3", 8: "Start", 9: "End",
}
LFO_PARAMS = {0: "Rate", 1: "Smooth", 2: "Rise", 3: "Delay", 4: "Phase"}
MACRO_PARAMS = {0: "Value"}
ROUTING_PARAMS = {0: "FilterBalance", 1: "FXBus1Level", 2: "FXBus2Level"}
GLOBAL_PARAMS = {
    0: "MasterVolume", 1: "MasterTuning", 2: "VoiceAmp", 3: "PortamentoTime",
    4: "PortamentoCurve", 5: "BendRangeUp", 6: "BendRangeDn", 8: "ModWheel", 10: "MonoToggle",
    11: "Legato", 12: "PortaAlways", 13: "PortaScaled", 14: "Swing", 15: "SwingDiv",
    16: "Transpose", 18: "DirectVol", 19: "FXBus1Vol", 20: "FXBus2Vol",
}
VOICEPANEL_PARAMS = {58: "GlobalScalingEnvTime", 59: "GlobalScalingLfoTime"}

#: RoutingSlot<n>: oscillators, then the two filters
ROUTING_SLOTS = {"a": 0, "b": 1, "c": 2, "noise": 3, "n": 3, "sub": 4, "s": 4,
                 "filter 1": 5, "filter1": 5, "f1": 5, "filter 2": 6, "filter2": 6, "f2": 6}
ROUTING_DEST = {"filter": "kRoutingDestFilter", "direct": "kRoutingDestDirect",
                "none": "kRoutingDestNone", "off": "kRoutingDestNone",
                "master": "kRoutingDestMaster", "main": "kRoutingDestMaster"}

# --------------------------------------------------------------------------------------
# mod matrix sources: source = [main, aux]
# --------------------------------------------------------------------------------------

MOD_SOURCES: dict[str, int] = {"none": 0, "mod wheel": 1, "modwheel": 1, "mw": 1,
                               "velocity": 16, "velo": 16, "vel": 16,
                               "note": 17, "key": 17, "note #": 17, "keytrack": 17,
                               "aftertouch": 18, "at": 18}
for _i in range(4):
    MOD_SOURCES["env %d" % (_i + 1)] = 2 + _i
for _i in range(10):
    MOD_SOURCES["lfo %d" % (_i + 1)] = 6 + _i
for _i in range(8):
    MOD_SOURCES["macro %d" % (_i + 1)] = 25 + _i
SOURCE_LABEL = {v: k.title().replace("Lfo", "LFO") for k, v in MOD_SOURCES.items()
                if k in ("mod wheel", "velocity", "note", "aftertouch") or k[-1].isdigit()}
#: codes read from presets but not confirmed in the Serum GUI
UNVERIFIED_SOURCES = {18}

# --------------------------------------------------------------------------------------
# FX
# --------------------------------------------------------------------------------------

FX_TYPES = {
    "FXDistortion": 0, "FXFlanger": 1, "FXPhaser": 2, "FXChorus": 3, "FXDelay": 4,
    "FXComp": 5, "FXReverb": 6, "FXEQ": 7, "FXFilter": 8, "FXHyperD": 9, "FXBode": 10,
    "FXConv": 11, "FXUtils": 12, "FXSplit": 13, "FXSplit3": 14, "FXSplitMS": 15,
}
FX_ALIASES = {
    "distortion": "FXDistortion", "dist": "FXDistortion", "flanger": "FXFlanger",
    "phaser": "FXPhaser", "chorus": "FXChorus", "delay": "FXDelay", "comp": "FXComp",
    "compressor": "FXComp", "multiband": "FXComp", "reverb": "FXReverb", "verb": "FXReverb",
    "eq": "FXEQ", "filter": "FXFilter", "hyper": "FXHyperD", "hyperdimension": "FXHyperD",
    "hyper/dimension": "FXHyperD", "dimension": "FXHyperD", "bode": "FXBode",
    "frequency shifter": "FXBode", "freqshift": "FXBode", "convolve": "FXConv",
    "convolution": "FXConv", "conv": "FXConv", "utility": "FXUtils", "utils": "FXUtils",
    "splitter": "FXSplit", "split": "FXSplit", "split3": "FXSplit3", "splitms": "FXSplitMS",
}
FX_RACKS = {"main": 0, "bus1": 1, "bus 1": 1, "bus2": 2, "bus 2": 2}
FX_RACK_LABEL = {0: "main", 1: "bus1", 2: "bus2"}
#: modules whose entry carries an LFO phase
FX_LFOPHASOR = {"FXChorus", "FXFlanger", "FXPhaser"}

#: FX parameter index (mod-matrix dest id) -> kParam name
FX_PARAMS = {
    "FXDistortion": {1: "Wet", 2: "Drive", 3: "LPHP", 5: "Freq", 6: "BW", 8: "LevelOut",
                     9: "NumStages"},
    "FXFlanger": {1: "Wet", 3: "Rate", 4: "Depth", 5: "Feedback", 6: "Width", 7: "LevelOut"},
    "FXPhaser": {1: "Wet", 3: "Rate", 4: "Depth", 5: "Depth2", 6: "Freq", 7: "Feedback",
                 9: "LevelOut"},
    "FXChorus": {1: "Wet", 3: "Rate", 4: "Delay", 5: "Delay2", 6: "Depth", 7: "Feedback",
                 8: "Filt", 9: "LevelOut"},
    "FXDelay": {1: "Wet", 2: "Freq", 3: "BW", 5: "Link", 6: "TimeL", 7: "TimeR", 9: "Feedback",
                10: "OffsetL", 11: "OffsetR", 12: "LevelOut"},
    "FXComp": {1: "Wet", 2: "Thresh", 3: "Ratio", 5: "Release", 6: "Makeup", 10: "ThreshUD2",
               11: "LevelOut", 13: "XoverHi", 14: "Gain0", 15: "Gain1", 16: "Gain2",
               17: "RatioBelow", 20: "Ratio2", 22: "RatioBelow1", 23: "RatioBelow2"},
    "FXReverb": {1: "Wet", 2: "Size", 3: "Delay", 4: "Freq", 5: "Feedback", 6: "FreqB",
                 7: "Width", 10: "LevelOut", 11: "VintageScale"},
    "FXEQ": {1: "Freq1", 2: "Freq2", 3: "Reso1", 4: "Reso2", 5: "Gain1", 6: "Gain2",
             9: "LevelOut"},
    "FXFilter": {1: "Wet", 3: "Freq", 4: "Reso", 5: "Drive", 6: "Var", 7: "Stereo",
                 8: "LevelOut", 9: "X", 10: "Y"},
    "FXHyperD": {1: "Wet", 2: "Rate", 3: "Detune", 6: "LevelOut", 7: "DimESize", 8: "DimEWet"},
    "FXBode": {1: "Wet", 3: "Shift", 4: "Range", 5: "LevelOut", 6: "DelayTime", 7: "Feedback",
               10: "OutputMix", 11: "OutputWidth", 12: "Blur"},
    "FXConv": {1: "Wet", 3: "LevelOut", 4: "Size", 6: "Decay", 7: "IpTrim", 8: "Tone",
               9: "Predelay"},
    "FXUtils": {1: "Wet", 2: "LevelOut", 3: "Width", 4: "Balance", 6: "LFXover", 7: "HPF",
                8: "LPF"},
    "FXSplit": {1: "Freq"}, "FXSplit3": {1: "Freq", 2: "Freq2"}, "FXSplitMS": {},
}

# --------------------------------------------------------------------------------------
# friendly parameter names (lower case, spaces/underscores ignored) -> kParam suffix
# --------------------------------------------------------------------------------------

OSC_ALIASES = {
    "on": "Enable", "enable": "Enable", "enabled": "Enable", "level": "Volume",
    "volume": "Volume", "vol": "Volume", "pan": "Pan", "octave": "Octave", "oct": "Octave",
    "semi": "Pitch", "semitones": "Pitch", "pitch": "Pitch", "fine": "Fine",
    "coarse": "CoarsePit", "coarsepitch": "CoarsePit", "crs": "CoarsePit", "sem": "Pitch",
    "ratio": "PitchRatio",
    "hzoffset": "HzOffset", "pitchtrack": "PitchTrack", "keytrack": "PitchTrack",
    "unison": "Unison", "voices": "Unison", "stack": "UnisonStack", "unisonstack": "UnisonStack",
    "detune": "Detune", "blend": "DetuneWid", "unisonblend": "DetuneWid",
    "width": "UnisonStereo", "unisonwidth": "UnisonStereo", "span": "UnisonSpan",
    "unisonspan": "UnisonSpan", "detunemode": "DetuneMode", "type": "Type",
    "randomstart": "RandomStart", "unisonwarp": "UnisonWarp", "unisonwarp2": "UnisonWarp2",
    "start": "Start", "end": "End", "reverse": "Reverse", "scanrate": "ScanRate",
    "position": "Position", "loopstart": "LoopStart", "loopend": "LoopEnd",
    "loopmode": "LoopMode", "loopcrossfade": "LoopCrossfade", "loop": "LoopMode",
    "crossfade": "LoopCrossfade", "xfade": "LoopCrossfade", "scan": "ScanRate",
    "scanbpmrate": "ScanBPMRate", "scantempolock": "ScanTempoLock",
    "scankeytrack": "ScanKeyTrack", "manualposition": "ManualPositionMode",
    "pitchtracking": "PitchTrack",
}
WT_ALIASES = {
    "wtpos": "TablePos", "position": "TablePos", "tablepos": "TablePos", "pos": "TablePos",
    "warp": "Warp", "warpamount": "Warp", "warpmode": "WarpMenu", "warpmenu": "WarpMenu",
    "warpvar": "WarpVar", "warp2": "Warp2", "warp2amount": "Warp2", "warp2mode": "WarpMenu2",
    "warpmenu2": "WarpMenu2", "warp2var": "WarpVar2", "warpvar2": "WarpVar2",
    "phase": "InitialPhase", "initialphase": "InitialPhase", "randomphase": "RandomPhase",
    "randphase": "RandomPhase", "rand": "RandomPhase", "unisonwtpos": "UnisonWTPos",
    "uniwtpos": "UnisonWTPos", "phasememory": "PhaseMemory",
}
NOISE_ALIASES = {"color": "Color", "noisepitch": "Color", "noisefine": "Fine",
                 "noisetype": "NoiseType", "oneshot": "OneShot",
                 "phase": "InitialPhase", "randomphase": "RandomPhase",
                 "randphase": "RandomPhase"}
SUB_ALIASES = {"shape": "Shape", "phase": "InitialPhase", "contiguousphase": "ContiguousPhase"}
FILTER_ALIASES = {
    "on": "Enable", "enable": "Enable", "enabled": "Enable", "type": "Type", "cutoff": "Freq",
    "freq": "Freq", "frequency": "Freq", "res": "Reso", "reso": "Reso", "resonance": "Reso",
    "q": "Reso", "drive": "Drive", "var": "Var", "fat": "Var", "mix": "Wet", "wet": "Wet",
    "drywet": "Wet", "stereo": "Stereo", "pan": "Stereo", "level": "LevelOut",
    "levelout": "LevelOut", "x": "X", "y": "Y", "keytrack": "KeyTrack", "pad": "Pad",
}
ENV_ALIASES = {
    "a": "Attack", "attack": "Attack", "atk": "Attack", "h": "Hold", "hold": "Hold",
    "d": "Decay", "decay": "Decay", "dec": "Decay", "s": "Sustain", "sustain": "Sustain",
    "sus": "Sustain", "r": "Release", "release": "Release", "rel": "Release",
    "attackcurve": "Curve1", "atkcurve": "Curve1", "curve1": "Curve1",
    "decaycurve": "Curve2", "deccurve": "Curve2", "curve2": "Curve2",
    "releasecurve": "Curve3", "relcurve": "Curve3", "curve3": "Curve3",
    "start": "Start", "end": "End", "beatsync": "BeatSync", "sync": "BeatSync",
    "legatoinverted": "LegatoInverted",
}
LFO_ALIASES = {
    "rate": "Rate", "speed": "Rate", "smooth": "Smooth", "rise": "Rise", "delay": "Delay",
    "phase": "Phase", "mode": "Mode", "type": "Type", "sync": "BeatSync",
    "beatsync": "BeatSync", "triplets": "Triplets", "triplet": "Triplets", "dotted": "Dotted",
    "anchored": "Anchored", "direction": "Direction", "mono": "Mono", "gridx": "GridX",
    "gridy": "GridY", "rate10x": "Rate10x", "swing": "Swing",
}
GLOBAL_ALIASES = {
    "volume": "MasterVolume", "mainvol": "MasterVolume", "mastervolume": "MasterVolume",
    "vol": "MasterVolume", "tuning": "GlobalTuning", "a4": "GlobalTuning",
    "amp": "VoiceAmp", "voiceamp": "VoiceAmp", "porta": "PortamentoTime",
    "portamento": "PortamentoTime", "portatime": "PortamentoTime", "glide": "PortamentoTime",
    "portacurve": "PortamentoCurve", "bendup": "BendRangeUp", "benddown": "BendRangeDn",
    "bendrangeup": "BendRangeUp", "bendrangedn": "BendRangeDn", "modwheel": "ModWheel",
    "mono": "MonoToggle", "legato": "Legato", "poly": "PolyCount", "polycount": "PolyCount",
    "voices": "PolyCount", "portaalways": "PortaAlways", "always": "PortaAlways",
    "portascaled": "PortaScaled", "scaled": "PortaScaled", "swing": "Swing",
    "swingdiv": "SwingDiv", "transpose": "Transpose", "directvol": "DirectVol",
    "direct": "DirectVol", "bus1vol": "FXBus1Vol", "bus2vol": "FXBus2Vol",
    "bus1dest": "FXBus1Dest", "bus2dest": "FXBus2Dest", "oversampling": "Oversampling",
    "quality": "Oversampling", "ultraonrender": "UseUltraOnRender",
    "voicepriority": "VoicePriority", "priority": "VoicePriority",
    "limitsamenote": "LimitSameNotePolyphony", "notelatch": "NoteLatch", "midiout": "MidiOut",
}
VOICE_ALIASES = {
    "randomdetune": "GlobalRandomOscDetune", "detunerandom": "GlobalRandomOscDetune",
    "oscdetunernd": "GlobalRandomOscDetune", "detune": "GlobalRandomOscDetune",
    "detune10x": "GlobalRandomOscDetune10x",
    "randompan": "GlobalRandomOscPan", "panrandom": "GlobalRandomOscPan",
    "pan": "GlobalRandomOscPan", "randomenv": "GlobalRandomEnvTime",
    "envrandom": "GlobalRandomEnvTime", "env": "GlobalRandomEnvTime",
    "randomcutoff": "GlobalRandomFilterCutoff", "cutoffrandom": "GlobalRandomFilterCutoff",
    "cutoff": "GlobalRandomFilterCutoff", "envscaling": "GlobalScalingEnvTime",
    "envtimescaling": "GlobalScalingEnvTime", "lfoscaling": "GlobalScalingLfoTime",
    "lfotimescaling": "GlobalScalingLfoTime", "lfoscalingsnap": "GlobalScalingLfoTimeSnap",
    "voicecount": "VoiceCount",
}
#: per-voice columns of the Voice Control panel: kParamVoice<n><column>
VOICE_COLUMNS = {"detune": "Detune", "pan": "Pan", "cutoff": "FilterCutoff",
                 "envtime": "EnvTime", "env": "EnvTime", "mod1": "Mod1", "mod2": "Mod2"}
ROUTING_ALIASES = {"balance": "FilterBalance", "filterbalance": "FilterBalance",
                   "bus1": "FXBus1Level", "bus2": "FXBus2Level", "dest": "RoutingDest",
                   "to": "RoutingDest", "output": "RoutingDest"}

#: FX friendly names; generic ones apply to every module that has the kParam
FX_COMMON_ALIASES = {"mix": "Wet", "wet": "Wet", "drywet": "Wet", "level": "LevelOut",
                     "out": "LevelOut", "levelout": "LevelOut", "enable": "Enable",
                     "sync": "BeatSync", "beatsync": "BeatSync"}
FX_ALIASES_BY_TYPE = {
    "FXDistortion": {"mode": "Mode", "type": "Mode", "drive": "Drive", "prepost": "PrePost",
                     "filter": "PrePost", "freq": "Freq", "bw": "BW", "lphp": "LPHP",
                     "stages": "NumStages"},
    "FXDelay": {"time": "TimeL", "timel": "TimeL", "timer": "TimeR", "left": "TimeL",
                "right": "TimeR", "feedback": "Feedback", "fb": "Feedback", "freq": "Freq",
                "bw": "BW", "link": "Link", "mode": "Mode", "offsetl": "OffsetL",
                "offsetr": "OffsetR", "hq": "HQ"},
    "FXReverb": {"type": "Type", "mode": "Type", "size": "Size", "predelay": "PreDelay",
                 "delay": "Delay", "lowcut": "Freq", "freq": "Freq", "damp": "FreqB",
                 "highcut": "FreqB", "freqb": "FreqB", "freqc": "FreqC", "width": "Width",
                 "feedback": "Feedback", "decay": "Feedback", "vintagescale": "VintageScale"},
    "FXChorus": {"rate": "Rate", "delay": "Delay", "delay1": "Delay", "delay2": "Delay2",
                 "depth": "Depth", "feedback": "Feedback", "filter": "Filt", "filt": "Filt",
                 "lpf": "Filt"},
    "FXFlanger": {"rate": "Rate", "depth": "Depth", "feedback": "Feedback", "width": "Width",
                  "phase": "Width"},
    "FXPhaser": {"rate": "Rate", "depth": "Depth", "depth2": "Depth2", "freq": "Freq",
                 "feedback": "Feedback", "poles": "NumPoles", "width": "Width",
                 "phase": "Width"},
    "FXComp": {"threshold": "Thresh", "thresh": "Thresh", "ratio": "Ratio",
               "attack": "Attack", "release": "Release", "makeup": "Makeup",
               "gain": "Makeup", "multiband": "Multiband", "low": "Gain0", "mid": "Gain1",
               "high": "Gain2", "xoverlow": "XoverLow", "xoverhi": "XoverHi"},
    "FXEQ": {"freq1": "Freq1", "freq2": "Freq2", "q1": "Reso1", "q2": "Reso2",
             "reso1": "Reso1", "reso2": "Reso2", "gain1": "Gain1", "gain2": "Gain2",
             "type1": "Type1", "type2": "Type2"},
    "FXFilter": {"type": "Type", "cutoff": "Freq", "freq": "Freq", "res": "Reso",
                 "reso": "Reso", "resonance": "Reso", "drive": "Drive", "var": "Var",
                 "stereo": "Stereo", "x": "X", "y": "Y"},
    "FXHyperD": {"rate": "Rate", "detune": "Detune", "unison": "Unison",
                 "size": "DimESize", "dimsize": "DimESize", "dimmix": "DimEWet",
                 "dimwet": "DimEWet", "retrig": "Retrig"},
    "FXBode": {"shift": "Shift", "range": "Range", "delay": "DelayTime",
               "delaytime": "DelayTime", "feedback": "Feedback", "mixout": "OutputMix",
               "outputmix": "OutputMix", "width": "OutputWidth", "blur": "Blur"},
    "FXConv": {"size": "Size", "decay": "Decay", "trim": "IpTrim", "tone": "Tone",
               "predelay": "Predelay", "attack": "Attack", "damping": "Damping"},
    "FXUtils": {"width": "Width", "balance": "Balance", "hpf": "HPF", "lowcut": "HPF",
                "lpf": "LPF", "highcut": "LPF", "monobass": "LFMono", "lfmono": "LFMono",
                "bassmono": "LFMono", "xover": "LFXover", "lfxover": "LFXover"},
    "FXSplit": {"freq": "Freq"}, "FXSplit3": {"freq": "Freq", "freq2": "Freq2"},
    "FXSplitMS": {},
}

# --------------------------------------------------------------------------------------
# enum values seen in Serum's own files (any other string is passed on with a warning)
# --------------------------------------------------------------------------------------

FILTER_TYPES = [
    "MgL6", "MgL12", "MgL18", "MgL24", "L6", "L12", "L18", "L24", "H6", "H12", "H18", "H24",
    "HP12", "LH12", "LadderMg", "LadderEMS", "LadderAcid", "DirtyMg", "Diffuser", "Reverb1",
    "CombP", "Combs", "Allpasses",
]
FILTER_TYPE_ALIASES = {
    "mglow6": "MgL6", "mglow12": "MgL12", "mglow18": "MgL18", "mglow24": "MgL24",
    "low6": "L6", "low12": "L12", "low18": "L18", "low24": "L24", "lp12": "L12",
    "lp24": "L24", "lp6": "L6", "lp18": "L18", "high6": "H6", "high12": "H12",
    "high18": "H18", "high24": "H24", "hp24": "H24", "hp18": "H18", "hp6": "H6",
    "laddermg": "LadderMg", "ladderems": "LadderEMS", "ladderacid": "LadderAcid",
    "acidladder": "LadderAcid", "dirtymg": "DirtyMg", "comb+": "CombP", "combp": "CombP",
    "combs": "Combs", "allpasses": "Allpasses", "diffuser": "Diffuser", "reverb": "Reverb1",
}
ENUMS = {
    "Distortion.Mode": ["kOverdrive", "kDownsample", "kTapeSat", "kDiode1", "kSoftClip",
                        "kDiode2", "kSoftSat", "kAsym", "kSineShaper", "kHardClip",
                        "kStompBox", "kZeroSquare", "kXShaper", "kSinFold"],
    "Reverb.Type": ["kHall", "kVintage", "kAbyss", "kSpace"],
    "WTOsc.WarpMenu": ["kSync", "kPD_OSC", "kFM_OSC", "kPD_SUB", "kDistTube", "kFM_SUB",
                       "kBendPos", "kPWM", "kFM_NOISE", "kBendPosNeg", "kPD_OSC2", "kBendNeg",
                       "kDistSoftSat", "kRM_OSC", "kFilterLPF", "kRM_SUB", "kRM_OSC2"],
    "Osc.UnisonStack": ["kOctave1", "kCenter12", "kOctaveFifth1", "kOctaveFifth2",
                        "kOctaveFifth3", "kOctave2", "kOctave3"],
    "Osc.DetuneMode": ["kDetuneRandom", "kDetuneSuper", "kDetuneExp", "kDetuneInv"],
    "Osc.LoopMode": ["kNone", "kForward", "kReverse", "kPingPong", "kTailed"],
    "GranularOsc.WindowShape": ["kWindowHann", "kWindowWelch", "kWindowGaussian",
                                "kWindowBlackmanHarris", "kWindowSinc", "kWindowTukey",
                                "kWindowTriangle", "kWindowTrapezoid", "kWindowExpDec",
                                "kWindowExpDecRev"],
    "SubOsc.Shape": ["kTriangle", "kRoundRect", "kSaw", "kSquare", "kPulse"],
    "NoiseOsc.NoiseType": ["White", "Geiger", "Pink", "Brown"],
    "LFO.Mode": ["Free", "Envelope"],
    "LFO.Type": ["Rossler", "Lorenz", "RandomSH", "Path"],
    "Global.VoicePriority": ["Low"],
    "Global.MidiOut": ["ClipPlayer", "Synth"],
    "WTOsc.PhaseMemory": ["kPerVoice", "kContiguous"],
}

# --------------------------------------------------------------------------------------
# LFO shapes (curveData), y = 0 is the top of the LFO window
# --------------------------------------------------------------------------------------

def _curve(xs: list[float], ys: list[float], curves: list[float] | None = None) -> dict:
    return {"curveVals": curves or [0.5] * len(xs), "numPoints": len(xs) - 1,
            "xVals": xs, "yVals": ys}


LFO_SHAPES = {
    "triangle": None,  # Serum's default curve
    "sine": _curve([0.0, 0.25, 0.5, 0.75, 1.0, 1.0], [0.5, 0.0, 0.5, 1.0, 0.5, 0.0],
                   [0.3, 0.7, 0.3, 0.7, 0.5, 0.5]),
    "square": _curve([0.0, 0.5, 0.5, 1.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0, 0.0, 0.0]),
    "saw down": _curve([0.0, 0.0, 1.0], [1.0, 0.0, 1.0]),
    "saw up": _curve([0.0, 1.0, 1.0], [1.0, 0.0, 1.0]),
    "ramp up": _curve([0.0, 1.0, 1.0], [1.0, 0.0, 1.0]),
    "ramp down": _curve([0.0, 0.0, 1.0], [1.0, 0.0, 1.0]),
}
LFO_TYPES = {"chaos": "Lorenz", "lorenz": "Lorenz", "rossler": "Rossler",
             "random": "RandomSH", "s&h": "RandomSH", "sh": "RandomSH",
             "sample and hold": "RandomSH", "path": "Path"}
LFO_MODES = {"free": "Free", "env": "Envelope", "envelope": "Envelope", "trig": None,
             "retrig": None}

#: BeatSync LFO rate bands: (normalized start of the band, division). Plain rate 0..100 maps
#: to normalized = (plain / 100) ** 0.25; we take the middle of a band.
LFO_SYNC_BANDS = [
    (0.0, "32 bar"), (0.06, "16 bar"), (0.1325, "8 bar"), (0.2025, "4 bar"), (0.275, "2 bar"),
    (0.3475, "1 bar"), (0.4175, "1/2"), (0.49, "1/4"), (0.56, "1/8"), (0.6325, "1/16"),
    (0.7025, "1/32"), (0.775, "1/64"), (0.8475, "1/128"), (0.9175, "1/256"), (0.99, "fast"),
]

#: filter cutoff: plain is the normalized value, f = 8.1758 * 2 ** (x * 136.81 / 12), i.e.
#: 8.18 Hz .. 22.1 kHz (Live shows 22050 at 1.0). Fitted to Serum's own parameter display at
#: 11 points (0 .. 1) for every one of the 107 filter types: all share it except "Add Bass"
CUTOFF_BASE_HZ = 8.1758
CUTOFF_SPAN_SEMIS = 136.81
#: "Add Bass": f = 40 * (771 / 40) ** x (same 11-point read-out)
ADD_BASS_HZ = (40.0, 771.0)

# --------------------------------------------------------------------------------------
# value types
# --------------------------------------------------------------------------------------

#: the only kParams that hold strings (module key without its index -> kParam suffixes), read
#: from all factory presets of 2.0.23; every other kParam is a number, and Serum drops the
#: whole state when it meets a string there
STRING_PARAMS: dict[str, frozenset[str]] = {
    "ArpClip": frozenset({"PlaybackMode", "RangeWrapMode", "Shape", "StepAction",
                          "TransposeShape"}),
    "ClipPlayer": frozenset({"RecordMode"}),
    "FXDistortion": frozenset({"Mode"}),
    "FXFilter": frozenset({"Type"}),
    "FXReverb": frozenset({"Type"}),
    "Global": frozenset({"MidiOut", "VoicePriority"}),
    "GranularOsc": frozenset({"DensityMode", "LengthMode", "UnisonTrigPattern", "WarpMenu",
                              "WarpMenu2", "WindowShape", "YAxisAssignment"}),
    "LFO": frozenset({"Mode", "Type"}),
    "MidiClip": frozenset({"PlaybackMode", "SpanKeyboardMode"}),
    "MultiSampleOsc": frozenset({"WarpMenu", "WarpMenu2"}),
    "NoiseOsc": frozenset({"NoiseType"}),
    "Oscillator": frozenset({"DetuneMode", "LoopMode", "PitchMode", "PitchRatioModMode",
                             "SlicingEnabled", "Type", "UnisonStack"}),
    "RoutingSlot": frozenset({"RoutingDest"}),
    "SampleOsc": frozenset({"WarpMenu", "WarpMenu2"}),
    "SpectralOsc": frozenset({"WarpMenu", "WarpMenu2"}),
    "SubOsc": frozenset({"Shape"}),
    "VoiceFilter": frozenset({"Type"}),
    "WTOsc": frozenset({"PhaseMemory", "WarpMenu", "WarpMenu2"}),
}

# --------------------------------------------------------------------------------------
# delay sync
# --------------------------------------------------------------------------------------

#: synced FXDelay kParamTimeL/R value per division, each read back in the Serum 2.0.23 window
#: (the knob is stepped: 1/8 shows for 0.0325..0.06, 1/4 for 0.07..0.1); 1/8 and 1/4 are the
#: values of the factory Effect Chains
DELAY_SYNC_TIMES = {
    "1/128": 0.002, "1/64": 0.005, "1/32": 0.0125, "1/16": 0.025, "1/8": 0.0387,
    "1/4": 0.0832, "1/2": 0.135, "1/1": 0.25, "2/1": 0.35, "4/1": 0.75,
}
#: kParamOffsetL/R multipliers: Serum shows 1.5 as "Dot", 1.3333 as "Trip", 0.6667 as "Trip 1/2"
DELAY_OFFSET_DOTTED = 1.5
DELAY_OFFSET_TRIPLET = 2.0 / 3.0

# --------------------------------------------------------------------------------------
# FX output level
# --------------------------------------------------------------------------------------

#: kParamLevelOut of a filter or FX module: dB = 40 log10(2 x), so 0.5 = 0 dB, 0.25 = -12 dB,
#: 1.0 = +12 dB (read from the Filter Level display: 0.1 = -28 dB, 0.3 = -8.9 dB, 0.8 = 8.1 dB)
LEVEL_MAX_DB = 40.0 * math.log10(2.0)  # 12.04 dB at 1.0

#: mod source codes not confirmed in the Serum window, labelled from what they modulate in the
#: factory presets (21/22: per-note Fine and Wavetable position, 23: Pan, 38: Master Tuning)
GUESSED_SOURCES = {21: "Note-on Random 1?", 22: "Note-on Random 2?", 23: "Alternate?",
                   38: "Pitch Bend?"}

# --------------------------------------------------------------------------------------
# mod amount in pitch units
# --------------------------------------------------------------------------------------

#: full span in semitones of the pitch destinations: kParamAmount is a % of the span, so
#: Coarse (CoarsePit, -64..+64 st) has 1 st = 100/128 = 0.78125 % (the grid most factory Coarse
#: amounts sit on), Semi (Pitch, -12..+12) 1 st = 4.1667 %, Octave (-4..+4 oct) 1 st = 1.0417 %,
#: Fine (-100..+100 ct) 1 ct = 0.5 %. Master Tuning: span unknown, so no pitch units for it.
PITCH_SPAN_ST: dict[tuple[str, str], float] = {
    ("Oscillator", "CoarsePit"): 128.0,
    ("Oscillator", "Pitch"): 24.0,
    ("Oscillator", "Octave"): 96.0,
    ("Oscillator", "Fine"): 2.0,
}

# --------------------------------------------------------------------------------------
# sample-based oscillators (Granular, Sample, MultiSample, Spectral)
# --------------------------------------------------------------------------------------

#: friendly type -> (kParamType value, None = absent = wavetable; sub-module of Oscillator<n>)
OSC_TYPES: dict[str, tuple[str | None, str]] = {
    "wavetable": (None, "WTOsc"), "wt": (None, "WTOsc"),
    "granular": ("kOsc_Granular", "GranularOsc"), "sample": ("kOsc_Sample", "SampleOsc"),
    "multisample": ("kOsc_MultiSample", "MultiSampleOsc"),
    "spectral": ("kOsc_Spectral", "SpectralOsc"),
}
#: file types Serum 2.0.23 plays in a sample oscillator (an .mp3 loads but stays silent)
SAMPLE_SUFFIXES = (".wav", ".flac", ".aif", ".aiff", ".ogg")

_WARP_IDS = {0: "Warp", 1: "WarpVar", 2: "WarpMenu", 3: "Warp2", 4: "WarpVar2", 5: "WarpMenu2"}
#: sub-module parameter index -> kParam name (mod dest id; VST3 osc index - 33)
SAMPLE_OSC_PARAMS: dict[str, dict[int, str]] = {
    "GranularOsc": {
        **_WARP_IDS, 6: "Density", 7: "GrainLength", 8: "GrainReverse", 9: "WindowParam",
        10: "WindowSkew", 11: "WindowShape", 12: "RandomOffset", 13: "RandomDir",
        14: "RandomPitch", 15: "RandomGrainLength", 16: "RandomPan", 17: "RandomGain",
        18: "RandomWindowAmount", 19: "RandomWindowSkew", 20: "RandomWarp", 21: "RandomWarp2",
    },
    "SampleOsc": dict(_WARP_IDS),
    "MultiSampleOsc": {
        **_WARP_IDS, 6: "TimbreShift", 7: "RandomPhase", 8: "EnvOverride", 9: "EnvDelay",
        10: "EnvAttack", 11: "EnvHold", 12: "EnvDecay", 13: "EnvSustain", 14: "EnvRelease",
        15: "VelTrackOverride", 16: "VelTrack",
    },
    "SpectralOsc": {**_WARP_IDS, 6: "SpecFltShift", 7: "SpecFltWetDry", 8: "FreqLo",
                    9: "FreqHi"},
}
#: names of the VST3 slots 6.. of osc A / B / C in the parameter map, which was read with
#: wavetable oscillators; Serum renames them with the type ("A WT Pos" -> "A Density")
OSC_SLOT_NAMES = {6: "WT Pos", 7: "Uni WT Pos", 8: "Phase", 9: "Rand Phase",
                  **{i: "Param%d" % (34 + i) for i in range(10, 22)}}
_WARP_ALIASES = {
    "warp": "Warp", "warpamount": "Warp", "warpmode": "WarpMenu", "warpmenu": "WarpMenu",
    "warpvar": "WarpVar", "warp2": "Warp2", "warp2amount": "Warp2", "warp2mode": "WarpMenu2",
    "warp2var": "WarpVar2",
}
SAMPLE_OSC_ALIASES: dict[str, dict[str, str]] = {
    module: {**{p.lower(): p for p in table.values()}, **_WARP_ALIASES}
    for module, table in SAMPLE_OSC_PARAMS.items()
}
SAMPLE_OSC_ALIASES["GranularOsc"].update({
    "grains": "Density", "grainsize": "GrainLength", "length": "GrainLength",
    "size": "GrainLength", "window": "WindowShape", "windowamount": "WindowParam",
    "windowamt": "WindowParam", "randposition": "RandomOffset", "randomposition": "RandomOffset",
    "randoffset": "RandomOffset", "spray": "RandomOffset", "randdir": "RandomDir",
    "randomdirection": "RandomDir", "randpitch": "RandomPitch",
    "randlength": "RandomGrainLength", "randomlength": "RandomGrainLength",
    "randpan": "RandomPan", "randgain": "RandomGain", "randomlevel": "RandomGain",
    "randwindow": "RandomWindowAmount", "randomwindow": "RandomWindowAmount",
    "randskew": "RandomWindowSkew", "randomskew": "RandomWindowSkew",
    "randwarp": "RandomWarp", "randwarp2": "RandomWarp2", "densitymode": "DensityMode",
    "lengthmode": "LengthMode",
})
SAMPLE_OSC_ALIASES["MultiSampleOsc"].update({
    "timbre": "TimbreShift", "randphase": "RandomPhase", "velocitytrack": "VelTrack",
    "delay": "EnvDelay", "attack": "EnvAttack", "hold": "EnvHold", "decay": "EnvDecay",
    "sustain": "EnvSustain", "release": "EnvRelease",
})
SAMPLE_OSC_ALIASES["SpectralOsc"].update({
    "specfltcutoff": "SpecFltShift", "filtershift": "SpecFltShift", "filtercutoff": "SpecFltShift", "filtermix": "SpecFltWetDry",
    "low": "FreqLo", "high": "FreqHi", "phaselock": "PhaseLock", "transients": "Transients",
})

#: warp menu as Serum shows it on osc A -> kParamWarpMenu value. "(B)" / "(C)" are the two
#: other oscillators in order (on osc B: A and C, on osc C: A and B)
_WARP_COMMON: list[tuple[str, str]] = [
    ("LPF", "kFilterLPF"), ("HPF", "kFilterHPF"), ("Tube", "kDistTube"),
    ("Soft Clip", "kDistSoftClip"), ("Hard Clip", "kDistHardClip"), ("Diode 1", "kDistDiode1"),
    ("Diode 2", "kDistDiode2"), ("Linear Fold", "kDistLinFold"), ("Sine Fold", "kDistSinFold"),
    ("Zero-Square", "kDistZeroSquare"), ("Asym", "kDistAsym"), ("Rectify", "kDistRectify"),
    ("Sine Shaper", "kDistSineShaper"), ("Stomp Box", "kDistStompBox"),
    ("Tape Sat.", "kDistTapeSat"), ("Soft Sat.", "kDistSoftSat"), ("FM (B)", "kFM_OSC"),
    ("FM (C)", "kFM_OSC2"), ("FM (Noise)", "kFM_NOISE"), ("FM (Sub)", "kFM_SUB"),
    ("FM (Filter 1)", "kFM_FILT1"), ("FM (Filter 2)", "kFM_FILT2"), ("FME (B)", "kFMX_OSC"),
    ("FME (C)", "kFMX_OSC2"), ("FME (Noise)", "kFMX_NOISE"), ("FME (Sub)", "kFMX_SUB"),
    ("FME (Filter 1)", "kFMX_FILT1"), ("FME (Filter 2)", "kFMX_FILT2"), ("FML (B)", "kFMP_OSC"),
    ("FML (C)", "kFMP_OSC2"), ("FML (Noise)", "kFMP_NOISE"), ("FML (Sub)", "kFMP_SUB"),
    ("FML (Filter 1)", "kFMP_FILT1"), ("FML (Filter 2)", "kFMP_FILT2"), ("PD (B)", "kPD_OSC"),
    ("PD (C)", "kPD_OSC2"), ("PD (Noise)", "kPD_NOISE"), ("PD (Sub)", "kPD_SUB"),
    ("PD (Filter 1)", "kPD_FILT1"), ("PD (Filter 2)", "kPD_FILT2"), ("PD (Self)", "kSelfPD"),
    ("AM (B)", "kAM_OSC"), ("AM (C)", "kAM_OSC2"), ("AM (Noise)", "kAM_NOISE"),
    ("AM (Sub)", "kAM_SUB"), ("AM (Filter 1)", "kAM_FILT1"), ("AM (Filter 2)", "kAM_FILT2"),
    ("RM (B)", "kRM_OSC"), ("RM (C)", "kRM_OSC2"), ("RM (Noise)", "kRM_NOISE"),
    ("RM (Sub)", "kRM_SUB"), ("RM (Filter 1)", "kRM_FILT1"), ("RM (Filter 2)", "kRM_FILT2"),
]
#: only in the wavetable oscillator
_WARP_WT: list[tuple[str, str]] = [
    ("Sync", "kSync"), ("Bend +", "kBendPos"), ("Bend -", "kBendNeg"),
    ("Bend +/-", "kBendPosNeg"), ("PWM", "kPWM"), ("Asym +", "kASYMPos"), ("Asym -", "kASYMNeg"),
    ("Asym +/-", "kASYMPosNeg"), ("Flip", "kFlip"), ("Mirror", "kDLM"), ("Remap 1", "kRemap_1"),
    ("Remap 2", "kRemap_2"), ("Remap 3", "kRemap_3"), ("Remap 4", "kRemap_4"),
    ("Quantize", "kQuantize"), ("Odd/Even", "kEvenOdd"),
]
#: only in the spectral oscillator
_WARP_SPECTRAL: list[tuple[str, str]] = [
    ("Detune +/-", "kDetune"), ("Smear", "kSmear"), ("Spread +/-", "kSpread"),
    ("Harmonics", "kAddharmonics"), ("Subharm", "kAddsubharmonics"), ("Gate", "kGate"),
    ("Robotize", "kRobotize"), ("Shift", "kSpectralShift"), ("Mirror", "kMirror"),
    ("Peak Follow", "kPeakFollow"), ("Peak Oct +12", "kPeakOctaveUp"),
    ("Peak Oct -12", "kPeakOctaveDown"), ("Peak Hmx +12", "kPeakHarmUp"),
    ("Peak Hmx -12", "kPeakHarmDown"), ("Harm Sweep", "kPeakHarmSweep"),
    ("Shepard", "kShepardNarrow"), ("Shepard W", "kShepardFilter"), ("Comb", "kSpectralComb"),
    ("Pitch Blend", "kSpectralPitchShift"), ("Pitch Shift", "kSpectralPitchShiftNew"),
    ("Phase Twist", "kSpectralPhaseTwist"), ("Formant", "kSpectralFormantShift"),
    ("Mask (B)", "kMask_OSC"), ("Mask (C)", "kMask_OSC2"), ("Mask (Noise)", "kMask_NOISE"),
    ("Mask (Sub)", "kMask_SUB"), ("Mask (Filter 1)", "kMask_FILT1"),
    ("Mask (Filter 2)", "kMask_FILT2"), ("Voc (B)", "kVocode_OSC"), ("Voc (C)", "kVocode_OSC2"),
    ("Voc (Noise)", "kVocode_NOISE"), ("Voc (Sub)", "kVocode_SUB"),
    ("Voc (Filter 1)", "kVocode_FILT1"), ("Voc (Filter 2)", "kVocode_FILT2"),
]
WARP_MENU: dict[str, dict[str, str]] = {
    "WTOsc": dict(_WARP_WT + _WARP_COMMON), "SpectralOsc": dict(_WARP_SPECTRAL + _WARP_COMMON),
    **{m: dict(_WARP_COMMON) for m in ("GranularOsc", "SampleOsc", "MultiSampleOsc")},
}
for _m, _menu in WARP_MENU.items():
    ENUMS[_m + ".WarpMenu"] = ENUMS[_m + ".WarpMenu2"] = list(_menu.values())

#: enums whose value list is complete: anything else is refused (Serum ignores it silently)
CLOSED_ENUMS = {("Osc", "LoopMode"), ("GranularOsc", "WindowShape"),
                ("GranularOsc", "UnisonTrigPattern"),
                *((m, p) for m in WARP_MENU for p in ("WarpMenu", "WarpMenu2"))}
ENUM_ALIASES = {
    ("Osc", "LoopMode"): {"off": "kNone", "oneshot": "kNone", "false": "kNone", "0": "kNone",
                          "on": "kForward", "true": "kForward", "1": "kForward",
                          "fwd": "kForward", "fwdloop": "kForward", "forwardloop": "kForward",
                          "rev": "kReverse", "revloop": "kReverse", "fwdrev": "kPingPong",
                          "fwdrevloop": "kPingPong"},
    ("GranularOsc", "WindowShape"): {v[7:].lower(): v
                                     for v in ENUMS["GranularOsc.WindowShape"]},
}

#: grain density: plain = 1000 x^4 (x = knob 0..1). Free shows it as Hz, Grains as 30 x grains
#: (the default, 3.9 = 7.5 grains), BPM as a division. Grain length: plain = 10 x^4 seconds;
#: Percent shows 800 x^2 % (5 + 795 x^2 below x = 0.5), BPM a division.
DENSITY_MAX_HZ = 1000.0
DENSITY_MAX_GRAINS = 30.0
GRAIN_LENGTH_MAX_S = 10.0
DENSITY_MODES = {"grains": "kDensityGrains", "free": "kDensityFree", "hz": "kDensityFree",
                 "bpm": "kDensityBPM", "sync": "kDensityBPM"}
LENGTH_MODES = {"free": "kLengthFree", "time": "kLengthFree", "ms": "kLengthFree",
                "bpm": "kLengthBPM", "sync": "kLengthBPM", "percent": "kLengthPercent",
                "%": "kLengthPercent"}
#: x where each length division starts (density uses LFO_SYNC_BANDS)
LENGTH_SYNC_BANDS = [
    (0.0, "fast"), (0.0125, "1/256"), (0.085, "1/128"), (0.155, "1/64"), (0.2275, "1/32"),
    (0.3, "1/16"), (0.37, "1/8"), (0.4425, "1/4"), (0.5125, "1/2"), (0.585, "1 bar"),
    (0.655, "2 bar"), (0.7275, "4 bar"), (0.8, "8 bar"), (0.87, "16 bar"), (0.9425, "32 bar"),
]
#: kParamScanBPMRate 0..6
SCAN_DIVISIONS = ["8 bar", "4 bar", "2 bar", "1 bar", "1/2", "1/4", "1/8"]

#: (module, kParam suffix) -> plain range, read from the parameter displays of 2.0.23. Serum
#: clamps or ignores what is outside without a message, so the builder refuses it.
_PCT, _BI = (0.0, 100.0), (-100.0, 100.0)
RANGES: dict[tuple[str, str], tuple[float, float]] = {
    ("Osc", "Volume"): (0.0, 1.0), ("Osc", "Pan"): (-50.0, 50.0), ("Osc", "Octave"): (-4.0, 4.0),
    ("Osc", "Pitch"): (-12.0, 12.0), ("Osc", "Fine"): _BI, ("Osc", "CoarsePit"): (-64.0, 64.0),
    ("Osc", "PitchRatio"): (-1.0, 64.0), ("Osc", "HzOffset"): (-1000.0, 1000.0),
    ("Osc", "Unison"): (1.0, 16.0), ("Osc", "Detune"): (0.0, 1.0),
    ("Osc", "ScanRate"): (-200.0, 200.0), ("Osc", "ScanBPMRate"): (0.0, 6.0),
    ("Osc", "SlicingSingleSlice"): _PCT,
    **{("Osc", p): _PCT for p in ("DetuneWid", "Start", "End", "Position", "LoopStart",
                                  "LoopEnd", "LoopCrossfade", "RandomStart")},
    **{("Osc", p): _BI for p in ("UnisonStereo", "UnisonSpan", "UnisonWarp", "UnisonWarp2")},
    ("WTOsc", "TablePos"): (1.0, 256.0), ("WTOsc", "InitialPhase"): (0.0, 360.0),
    ("WTOsc", "RandomPhase"): _PCT, ("WTOsc", "UnisonWTPos"): _BI,
    **{(m, p): (0.0, 1.0) for m in WARP_MENU for p in ("Warp", "WarpVar", "Warp2", "WarpVar2")},
    ("GranularOsc", "Density"): (0.0, DENSITY_MAX_HZ),
    ("GranularOsc", "GrainLength"): (0.0, GRAIN_LENGTH_MAX_S),
    ("GranularOsc", "WindowParam"): _PCT, ("GranularOsc", "WindowSkew"): _BI,
    ("GranularOsc", "RandomPitch"): (0.0, 12.0),
    **{("GranularOsc", p): _PCT for p in (
        "RandomOffset", "RandomDir", "RandomGrainLength", "RandomPan", "RandomGain",
        "RandomWindowAmount", "RandomWindowSkew", "RandomWarp", "RandomWarp2")},
    ("MultiSampleOsc", "TimbreShift"): (-64.0, 64.0), ("MultiSampleOsc", "RandomPhase"): _PCT,
    ("MultiSampleOsc", "EnvDelay"): (0.0, 8.0), ("MultiSampleOsc", "EnvSustain"): (0.0, 1.0),
    ("MultiSampleOsc", "VelTrack"): _PCT,
    **{("MultiSampleOsc", p): (0.0, 32.0) for p in ("EnvAttack", "EnvHold", "EnvDecay",
                                                    "EnvRelease")},
    ("SpectralOsc", "SpecFltShift"): _BI, ("SpectralOsc", "SpecFltWetDry"): _PCT,
    ("SpectralOsc", "FreqLo"): (10.0, 22050.0), ("SpectralOsc", "FreqHi"): (10.0, 22050.0),
}
