# Serum 2 state format

How Ableton Dark MCP reads and writes Serum 2 sounds (`mcp_server/darklive_mcp/serum2`). It was reverse-engineered
from Serum's own files (626 factory presets, 240 Effect Chains) and calibrated on Serum 2.0.23 in Live 12.4.6
by loading known plain values and reading the VST3 display. Tools: `live_serum_patch`,
`live_serum_describe`, and the `patch` field of a Serum step in `live_chain_apply`.

## Container

The VST3 processor and controller states and `.SerumPreset` / `.SerumFX` files all use one layout:

```
b"XferJson\0" + u64 header length + JSON header
             + u32 raw size + u32 format (2) + zstd frame of a CBOR map
```

- **Header.** `{component | fileType, hash, product, productVersion, version, preset*...}`.
  `hash` is the MD5 of the zstd frame.
- **CBOR.** Serum writes floats as float32 when that is exact and as float64 otherwise. The codec does
  the same, so decode → encode is byte-identical on every factory preset.
- **Legacy files.** Serum 2 beta files (version 2.001, NUL-terminated header, zlib + UBJSON body) are
  refused.
- **Version.** Serum 2.0.23 writes state version 9.0. 2.1.x writes 11.0. Serum 2.0.x rejects the 11.0
  format (Live logs "couldn't hand processor state of Serum 2 to controller"). Ableton Dark MCP therefore
  ships Init in the 9.0 format (`serum2/init_state.json`), and newer versions migrate it.
- **What 2.1 changed.** In 9.0, an empty `plainParams` is the string `"default"`, and
  `modMatrixLocked` / `scalarCurvesLocked` do not exist.
- **Loading.** The patch goes into a `.vstpreset` (chunk `Comp` = processor, `Cont` = controller, class
  id `56534558667350736572756D20320000`). That file is the `preset_file` of `plugin_racks.expose`.
- **Splitting a `.SerumPreset`.** The preset holds both halves in one map:
  - controller only: `ClipPlayer`, `Filter`, `GranularOsc`, `MultiSampleOsc`, `Osc`, `SerumGUI`,
    `SpectralOsc`, `WTOsc`, `preset*`, `*BankDisplayName`;
  - split across both: `displayName` of `FXRack#` and `VoicePanel0` goes to the controller, the rest to
    the processor.

## Modules (processor map)

Each module keeps only its non-default values in `plainParams` (`kParam<Name>`). The values are in
Serum's own units.

| Key | Content |
|---|---|
| `Oscillator0..4` | A, B, C, Noise, Sub. Holds `plainParams` plus a sub-module: `WTOsc<n>` (`relativePathToWT`, `numFrames`, `numChannels`, `sampleRate`, `flex`), `NoiseOsc3` (`relativePathToNoiseSample`), `SubOsc4`, and Granular / MultiSample / Sample / Spectral (see "Oscillator types") |
| `VoiceFilter0..1` | Filter 1 and 2 |
| `Env0..3` | Envelopes 1–4 |
| `LFO0..9` | `curveData` {xVals, yVals, curveVals, numPoints}, `pathData`, `plainParams` |
| `ModSlot0..63` | `{source: [main, aux], destModuleTypeString, destModuleID, destModuleParamID, destModuleParamName, plainParams}` |
| `FXRack0..2` | Main, Bus 1, Bus 2: `{FX: [entry...], plainParams}` |
| `Macro0..7` | `{name, plainParams.kParamValue 0..100}` |
| `Global0` | Main vol, tuning, porta, bend, mono/legato/poly, quality, bus volumes |
| `VoicePanel0` | Voice Control: `GlobalRandomOscDetune/OscPan/EnvTime/FilterCutoff`, `GlobalScalingEnvTime/LfoTime`, per-voice `Voice<n>Detune/Pan/FilterCutoff/EnvTime/Mod1/Mod2` |
| `RoutingSlot0..6` | Routing for A, B, C, Noise, Sub, Filter 1, Filter 2: `RoutingDest` (`kRoutingDestFilter/Direct/None/Master`), `FilterBalance` (−100 = F1 only, the default; 100 = F2; 0 = both), `FXBus1Level`, `FXBus2Level` |

Routing defaults: Osc A goes to the filters by default. B, C, Noise and Sub need
`kRoutingDestFilter`.

A FX entry looks like this:

```json
{"FXDelay": {"plainParams": {...}}, "kUIParamMixOrGain": 0.0, "type": 4}
```

- Distortion also has `"flex": [{}, {}]`.
- Chorus, Flanger and Phaser carry an `lfophasor`.
- Convolve carries `relativePathToIR`, `numFrames`, `numChannels` and `sampleRate`.

Type numbers: 0 Distortion, 1 Flanger, 2 Phaser, 3 Chorus, 4 Delay, 5 Comp, 6 Reverb, 7 EQ, 8 Filter,
9 HyperD, 10 Bode, 11 Conv, 12 Utils, 13 Split, 14 Split3, 15 SplitMS.

## Mod matrix

**Sources** (`source[0]`, aux in `source[1]`):

| Code | Source |
|---|---|
| 0 | none |
| 1 | Mod Wheel |
| 2–5 | Env 1–4 |
| 6–15 | LFO 1–10 |
| 16 | Velocity |
| 17 | Note |
| 18 | Aftertouch (seen in presets as an aux, not confirmed in the GUI) |
| 21 | Note-on Random 1? (per-note Fine and WT Pos in 146 factory slots) |
| 22 | Note-on Random 2? (Fine) |
| 23 | Alternate? (Pan) |
| 25–32 | Macro 1–8 |
| 38 | Pitch Bend? (Master Tuning, Osc Pitch) |

Env 2 = 3 and LFO 1 = 6 were confirmed in the Serum GUI. Codes with "?" are guesses from what they
modulate in the factory presets; `live_serum_describe` shows them as `source 21 (Note-on Random 1?)`.
Codes 19, 20, 24 and 33–59 are rare (≤ 50 slots each) and stay `source N`.

**Destinations.** The VST3 ParameterId is `block*1000000 + instance*1000 + index`, and `index` is
`destModuleParamID`.

| Module | `destModuleParamID` → parameter |
|---|---|
| Oscillator | 0 Enable, 1 Volume, 2 Pan, 3 Octave, 4 Pitch (semi), 5 Fine, 6 CoarsePit, 7 PitchRatio, 8 HzOffset, 10 Start, 11 End, 12 Reverse, 13 ScanRate, 14 ScanBPMRate, 15 ScanKeyTrack, 16 Position, 17 LoopStart, 18 LoopEnd, 19 LoopCrossfade, 20 LoopMode, 21 LoopStartLink, 22 SlicingSingleSlice, 23 SlicingPlayToEnd, 24 Unison, 26 Detune, 27 DetuneWid (blend), 28 UnisonStereo (width), 29 UnisonSpan, 30 RandomStart, 31/32 UnisonWarp / UnisonWarp2 |
| WTOsc (`destModuleID` = osc) | 0 Warp, 1 WarpVar, 3 Warp2, 4 WarpVar2, 6 TablePos, 7 UnisonWTPos, 8 InitialPhase, 9 RandomPhase |
| GranularOsc | 0–5 as WTOsc, 6 Density, 7 GrainLength, 8 GrainReverse, 9 WindowParam, 10 WindowSkew, 11 WindowShape, 12 RandomOffset, 13 RandomDir, 14 RandomPitch, 15 RandomGrainLength, 16 RandomPan, 17 RandomGain, 18 RandomWindowAmount, 19 RandomWindowSkew, 20 RandomWarp, 21 RandomWarp2 |
| SampleOsc | 0–5 as WTOsc |
| MultiSampleOsc | 0–5 as WTOsc, 6 TimbreShift, 7 RandomPhase, 8 EnvOverride, 9–14 EnvDelay / Attack / Hold / Decay / Sustain / Release, 15 VelTrackOverride, 16 VelTrack |
| SpectralOsc | 0–5 as WTOsc, 6 SpecFltShift, 7 SpecFltWetDry, 8 FreqLo, 9 FreqHi |
| NoiseOsc | 0 Color (noise pitch), 1 Fine, 2 InitialPhase, 3 RandomPhase |
| VoiceFilter | 1 Wet, 3 Freq, 4 Reso, 5 Drive, 6 Var, 7 Stereo, 8 LevelOut, 9 X, 10 Y |
| Env | 0–4 A/H/D/S/R, 5–7 curves |
| LFO | 0 Rate, 1 Smooth, 2 Rise, 3 Delay, 4 Phase |
| Macro | 0 Value |
| RoutingSlot | 0 FilterBalance, 1 FXBus1Level, 2 FXBus2Level |
| Global | 0 MasterVolume, 1 MasterTuning, 2 VoiceAmp, 3 PortamentoTime, 14 Swing, 16 Transpose |
| VoicePanel | 58 GlobalScalingEnvTime, 59 GlobalScalingLfoTime |

FX destinations: `destModuleTypeString` is the module (`FXDelay`, …) and `destModuleID` = rack × 100 +
position. Parameter ids per module are in `serum2/schema.py: FX_PARAMS`.

**Slot values.** `kParamAmount` is −100..100 % of the destination's full span. A bipolar slot spreads
the same span over both sides (Fine ±100 ct, so 10 bipolar gives ±10 ct). The other values are `kParamBipolar`, `kParamCurveIn/Out`, `kParamOut`,
`kParamAuxInverted`, `kParamBypass` and `kParamSmoothRise/Fall`.

**Pitch amounts.** For pitch destinations a patch may give the amount in st, ct or oct; it is the
shift at the source's maximum (for a bipolar slot, the peak of the swing, so the % is doubled):

| Destination (patch name) | kParam | Span | 1 unit = |
|---|---|---|---|
| `A Coarse` / `A Crs` | `CoarsePit` | −64..+64 st (128) | 1 st = 0.78125 % (most factory Coarse amounts sit on this 1/128 grid) |
| `A Semi` / `A Sem` | `Pitch` (the SEM knob) | −12..+12 st (24) | 1 st = 4.1667 %: "-12 st" = −50 % |
| `A Octave` | `Octave` | −4..+4 oct (96 st) | 1 st = 1.0417 %, 1 oct = 12.5 % |
| `A Fine` | `Fine` | −100..+100 ct (2 st) | 1 ct = 0.5 % |
| `Master Tuning` | Global 1 | unknown | % only (st is refused) |

The spans come from the knob ranges (`params.json`) and the factory amounts; the bipolar doubling is
inferred from Serum's centered range display and was not measured in the Serum window.
`live_serum_describe` adds `amount_pitch` ("-12 st", "±10 ct") to these slots.
## Units (plain values, calibrated)

| Parameter | Plain value |
|---|---|
| Filter cutoff (voice and FX Filter) | 0..1 = the VST3 normalized value, f = 8.1758 · 2^(x · 136.81 / 12) Hz: 0.1 → 18, 0.3 → 88, 0.5 → 425, 0.7 → 2064, 0.9 → 10025 Hz, 1.0 → 22.1 kHz (Live shows 22050). Read from Serum's parameter display through Live at 11 points for each of the 107 filter types (Filter 1 Type is a 0..1 parameter, type n = n/106): one law for all of them except Add Bass, f = 40 · (771/40)^x. Serum's own window may label some types differently (MG Low 6, see Limits) |
| Res / Drive / Var / Wet / FX mix | 0..100 % |
| Filter Level, FX `LevelOut` | dB = 40 · log10(2x): 0.5 = 0 dB, 0.25 = −12 dB, 1.0 = +12.04 dB (read from the Filter Level display; the FX slots show no units in Live) |
| Env A / H / D / R | seconds |
| Env Sustain | s with amplitude = s² (dB → 10^(dB/40)) |
| Osc / Noise / Sub level | linear amplitude (−6 dB = 0.501) |
| Main Vol | dB = 10 · log10(plain) |
| Octave / Semi | numbers |
| Fine | ct |
| Pan | −50..50 |
| Unison | voices |
| Detune | 0..1 |
| Blend | 0..100 |
| WT Pos | 1..256 |
| Warp | 0..1 |
| LFO rate, BeatSync off (`kParamBeatSync` 0) | Hz |
| LFO rate, synced (default) | 0..100, normalized = (plain/100)^0.25. Bands (normalized start): 32 bar 0, 16 bar .06, 8 bar .1325, 4 bar .2025, 2 bar .275, bar .3475, 1/2 .4175, 1/4 .49, 1/8 .56, 1/16 .6325, 1/32 .7025, 1/64 .775, 1/128 .8475, 1/256 .9175. `kParamTriplets` / `kParamDotted` |
| LFO rise / delay | seconds |
| LFO smooth | 0..100 |
| LFO phase | degrees |
| LFO shape | `curveData` with `kParamDefaultMode` 0. `{}` = triangle (default). `kParamType` Lorenz / Rossler / RandomSH / Path. `kParamMode` Free / Envelope (default: retrig) |
| Delay BPM/MS switch | `kParamBeatSync`: absent = BPM (default), 0.0 = MS. Factory chains in ms all carry 0.0, synced ones leave it out; confirmed in the Serum window (310 ms showed MS, the calibration patches BPM) |
| Delay TimeL/R, sync off (`kParamBeatSync` 0) | seconds |
| Delay TimeL/R, synced (default) | stepped: 1/128 0.002, 1/64 0.005, 1/32 0.0125, 1/16 0.025, 1/8 0.0387, 1/4 0.0832, 1/2 0.135, bar 0.25, 2 bars 0.35, 4 bars 0.75 (each value read back in the Serum window; 1/8 shows for 0.0325–0.06, 1/4 for 0.07–0.1) |
| Delay OffsetL/R | multiplier of the time: 1.5 shows as "Dot", 1.3333 "Trip", 0.6667 "Trip 1/2" (= a true triplet, 2/3 of the division) |
| Delay Freq | Hz |
| Reverb `PreDelay` | seconds |
| Reverb `Delay` | ms |
| Reverb `Type` | kHall / kVintage / kAbyss / kSpace |
| Porta time | seconds |
| Transpose / Bend | semitones |
| Tuning | A4 in Hz |
| Mono / Legato | 1.0 |
| Poly | count |

The names and ranges seen in the factory presets are in `serum2/params.json`. The enum values are in
`serum2/schema.py`.

**Value types.** A kParam is either always a number or always a string. Strings live only in the
parameters of `STRING_PARAMS` (`serum2/schema.py`, read from all factory presets): enum-like ones
such as `Type`, `Mode`, `WarpMenu`, `RoutingDest`. Serum 2.0.23 loads a state with one string (or
NaN/inf) in a numeric kParam as Init, with no message. `build_patch` checks every kParam before it
writes (`check_types`) and fails with the path of the bad value. "-inf dB" is 0 for a level,
sustain or volume; any other text that is not a number is an error.

**Delay times in a patch.** `"time"` sets both channels unless `"timer"` is given too. A time in
ms or s turns sync off. A division (`"1/8"`, `"1/8D"` or `"1/8 dotted"`, `"1/4T"`, `"1 bar"`,
`"2 bars"`, `"4 bars"`) turns sync on and sets the channel offset (dotted 1.5, triplet 2/3). One
channel synced and the other in ms is refused, because Serum has one BPM/MS switch. `"sync": true`
/ `false` sets the switch explicitly and must agree with the time if one is given.
`live_serum_describe` shows `units.sync` = BPM or MS.

## Oscillator types

`Oscillator<n>.plainParams.kParamType` picks the type of osc A, B or C. Absent = wavetable;
`kOsc_Granular`, `kOsc_Sample`, `kOsc_Spectral`, `kOsc_MultiSample` use the sub-module `GranularOsc<n>`,
`SampleOsc<n>`, `SpectralOsc<n>`, `MultiSampleOsc<n>`. The factory presets hold 64, 107, 53 and 241 of
them. The displays below were read from Serum 2.0.23 itself (parameter written, text and state read
back).

**The sample** (Granular, Sample, Spectral) is stored as a path, not embedded:

| Key | Content |
|---|---|
| `samplePathRelative` | path with `/`, relative to `<Serum 2 Presets>/Samples` (`../Multisamples/...` works) |
| `samplePath` | absolute path, for a file anywhere else, also on another drive and with non-ASCII names. Serum turns a relative path that leaves its folder into this. An absolute path inside `samplePathRelative` fails |
| `numChannels`, `numFrames`, `sampleRate` | optional: Serum fills them in when it loads the file |
| `baseNote` | root key, MIDI note, C3 = 60. Without it the sample plays at its own pitch on C3 (measured: 72 plays a 440 Hz sample at 220 Hz on note 60). Serum's window takes it from a name that ends in a note (`DX Brass2 C2.flac`); a loaded state does not, so Ableton Dark MCP writes it |
| `baseDetune`, `gain`, `trimHead`, `trimTail`, `edgeFadeMs` | rare; reachable through `raw` |

WAV, FLAC, AIFF and OGG play. An `.mp3` loads and stays silent. With a file that does not exist Serum
did not finish loading in an offline host (it logs `can't open`), so Ableton Dark MCP refuses a missing file. The
patch only points at the file: moving or deleting the sample breaks the sound. SpectralOsc also needs
`flex` (its filter curve).

**MultiSample** takes an `.sfz`: `sfzPathRelative` (under `Multisamples`) or `sfzPath` (absolute).
Serum fills in `embedded_sfz` and `files` itself. The regions' samples must exist next to the `.sfz`.

**Playback** (outer module): Start / End / LoopStart / LoopEnd / LoopCrossfade / Position 0..100 %,
ScanRate −200..200 % (100 = real time, 0 = frozen at Start), LoopMode `kNone` (default, one-shot: the note
stops at the end of the sample), `kForward`, `kReverse`, `kPingPong`, `kTailed`. Granular and Spectral play
the fixed Position only with `kParamManualPositionMode` 1 (a patch's `position` sets it); Sample ignores
it. ScanBPMRate 0..6 = 8, 4, 2, 1 bar, 1/2, 1/4, 1/8, used with `kParamScanTempoLock` 1.

**Grain parameters**, x = knob 0..1:

| Parameter | Plain value |
|---|---|
| Density | 1000 · x⁴, 0..1000. `kParamDensityMode`: `kDensityGrains` (default) shows 30 · x grains (default 3.906 = 7.5 grains), `kDensityFree` shows Hz, `kDensityBPM` a division with the bands of the synced LFO rate |
| GrainLength | seconds = 10 · x⁴, default 0.625. `kParamLengthMode`: `kLengthFree` (default), `kLengthPercent` = 5 + 795 · x² % (800 · x² from x = 0.5), `kLengthBPM` = division, bands from x: fast 0, 1/256 .0125, 1/128 .085, 1/64 .155, 1/32 .2275, 1/16 .3, 1/8 .37, 1/4 .4425, 1/2 .5125, bar .585, 2 .655, 4 .7275, 8 .8, 16 .87, 32 bar .9425 |
| WindowParam, WindowSkew | 0..100 (default 100), −100..100 |
| WindowShape | `kWindow` + Hann (default), Welch, Gaussian, BlackmanHarris, Sinc, Tukey, Triangle, Trapezoid, ExpDec, ExpDecRev |
| RandomPitch | semitones, 0..12 |
| RandomOffset, Dir, GrainLength, Pan, Gain, WindowAmount, WindowSkew, Warp, Warp2 | 0..100 |
| GrainReverse | 0 / 1 |

Other types: SpectralOsc FreqLo / FreqHi 10..22050 Hz, SpecFltShift −100..100, SpecFltWetDry 0..100;
MultiSampleOsc TimbreShift −64..64, Env times 0..32 s (Delay 8 s), EnvSustain like Env Sustain; the
Env and VelTrack values work only with `EnvOverride` / `VelTrackOverride` 1 (a patch sets them).

**In Live.** The VST3 slots 33 + n are shared by all types and Serum renames them with the type: `A WT Pos`
is `A Density` on a granular osc, `A Uni WT Pos` is `A Grain Length`, `A Param44`... the rest. The
`parameters` of `live_serum_patch` and `expose` of a `live_chain_apply` step with a `patch` take the
renamed ones.

**Warp menus.** Granular, Sample and MultiSample have the filter, distortion, FM / FME / FML / PD / AM / RM
modes; Spectral has its own first (Smear, Gate, Shepard, Formant...); the lists are `WARP_MENU` in
`serum2/schema.py`. `_OSC` / `_OSC2` are the other two oscillators in order: on osc B, `kFM_OSC` is
"FM (A)" and `kFM_OSC2` "FM (C)".

Serum ignores an unknown menu value and clamps an out-of-range number, both without a message.
`build_patch` refuses them.

## Content files

- **Wavetables.** `relativePathToWT` is relative to `<Serum 2 Presets>/Tables`, for example
  `S2 Tables/Analog/DM - OSCAR.wav`. `numFrames` = total sample frames of the wav.
- **Noise samples.** Relative to `Samples/Factory Non-Tonal/Noises`.
- **Convolve IRs.** Relative to `Impulses`, for example `Factory/Long/Digital Chamber.flac`.

Ableton Dark MCP looks in `~/Documents/Xfer/Serum 2 Presets` (and the `%PUBLIC%` / `/Library` folders). Set
`DARKLIVE_SERUM2_CONTENT` to use another folder.

## Limits

- Verified on Serum 2.0.23 (Windows). Migration on 2.1.x is expected but not tested.
- Synced delay times are the values read in the Serum window, not a formula: an in-between raw
  value is shown as the nearest division (`~1/8` in `live_serum_describe`). Mod sources 19, 20,
  24 and 33+ are not decoded, and 21/22/23/38 are guesses. The FX output level law is the
  Filter Level law (the FX knobs show no units through Live). The `raw` section reaches any key.
- Cutoff: the law above is what Serum's VST3 parameter displays. A report from Live says the Serum
  window shows other numbers for MG Low 6 (plain 0.58 shown as 3000 Hz, where the parameter says
  800 Hz); that window was not read here, so per-type labels of the GUI are not mapped yet. FX
  Filter uses the same plain scale (its slots show no Hz through Live).
- Sample slicing, sample gain / trim, the Spectral filter curve, the arpeggiator and the clip player
  are reachable only through `raw`. Tempo-locked scanning (`scan_tempo_lock`) is written as in the
  factory presets, but its speed was not measured: the offline host has no running tempo.
