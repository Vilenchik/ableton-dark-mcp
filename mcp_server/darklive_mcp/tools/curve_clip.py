"""Native two-point mixer and device automation on a new MIDI track."""

import math
import os
from pathlib import Path
import re
import time as clock
from typing import Any
from uuid import uuid4

from ..native_clip import build_curve_clip
from . import bridge_call, tool_error

_TEMPLATE = Path("MIDI Clips/Tonal/Single Chords/Staggered/Chord C Sus7 Spread.alc")
_INDEX_SECONDS = 12


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _validate(parameter, points, length, bend, time, name):
    if parameter not in ("pan", "volume", "device"):
        raise ValueError("parameter must be pan, volume or device")
    if not name.strip() or any(ord(c) < 32 for c in name):
        raise ValueError("Use a nonempty clip name without control characters")
    if not _number(length) or length <= 0 or not _number(bend) or not -1 <= bend <= 1:
        raise ValueError("length must be positive and bend in -1..1")
    if time is not None and (not _number(time) or time < 0):
        raise ValueError("time must be a nonnegative beat")
    if len(points) != 2 or not all(isinstance(p, list) and len(p) == 2 and
                                   all(_number(x) for x in p) for p in points):
        raise ValueError("Expected exactly two finite [beat, value] pairs")
    (start, a), (end, b) = points
    if parameter == "device":
        if not 0 <= start < end <= length or a == b:
            raise ValueError("Use increasing beats in 0..length and two different values")
        return
    low = -1 if parameter == "pan" else 0
    if not 0 <= start < end <= length or not low <= a <= 1 or not low <= b <= 1:
        raise ValueError(f"Require 0 <= start < end <= length and raw {parameter} in {low}..1")


def _clip_path(locations):
    library = next((Path(p["path"]) for p in locations["user_library"] if p["exists"]), None)
    if library is None or not library.is_absolute() or not library.is_dir():
        raise FileNotFoundError("No local User Library found")
    return library / "Clips" / f"PLG_{uuid4().hex}.alc"


def _prepare(locations, template, name, parameter, length, points, bend):
    if template is None:
        core = locations.get("core_library")
        if not core or not core["exists"]:
            raise FileNotFoundError("Core Library unavailable. Supply a local .alc template")
        source = Path(core["path"]) / _TEMPLATE
    else:
        source = Path(template).expanduser()
    if not source.is_absolute() or source.suffix.lower() != ".alc":
        raise ValueError("template must be an absolute local .alc path")
    if not source.is_file():
        raise FileNotFoundError(f"Missing template: {source}")
    data = build_curve_clip(source.read_bytes(), name, parameter, length, points, bend)
    return _clip_path(locations), data


def _find(call, path):
    deadline = clock.monotonic() + _INDEX_SECONDS
    while True:
        result = call("browser.search", root="user_library", query=path.stem, refresh=True)
        matches = [item for item in result["results"]
                   if item["name"] in (path.name, path.stem) and item.get("uri")
                   and not item.get("is_folder") and item.get("is_loadable", True)]
        if len(matches) == 1:
            return matches[0]["uri"]
        if matches:
            raise RuntimeError("Ambiguous User Library results. Nothing loaded")
        if clock.monotonic() >= deadline:
            raise TimeoutError("Live did not index the temporary clip in time")
        clock.sleep(0.5)


def _new_clip(load):
    tracks, clips = load.get("new_tracks", []), load.get("clips", [])
    if len(tracks) == len(clips) == 1:
        path = clips[0].get("path", "")
        match = re.fullmatch(r"(song\.tracks\[\d+\])\.clip_slots\[\d+\]\.clip", path)
        if match and match[1] == tracks[0].get("path"):
            return path
    raise RuntimeError("Cannot confirm one Session clip on one new track. Inspect Session")


def _verify(readback, points, parameter):
    events, values = readback.get("events"), readback.get("values")
    if not readback.get("has_envelope") or not events or not values or not all(
            _number(v) for v in values):
        raise RuntimeError("Missing automation envelope, events or samples")
    # mixer.py estimates ~0.2 dB calibration error at a minimum slope of 40 dB/unit.
    tolerance = 0.0051 if parameter == "volume" else 0.0001
    low, high = sorted(p[1] for p in points)
    if any(v < low - tolerance or v > high + tolerance for v in values):
        raise RuntimeError("Automation samples outside the requested curve range")
    for beat, value in points:
        if not any(abs(t - beat) <= 1e-4 and _number(v) and abs(v - value) <= tolerance
                   for t, v in events):
            raise RuntimeError(f"Automation readback mismatch at beat {beat}")


class _BridgeFailure(Exception):
    pass


def register(mcp, bridge):
    @mcp.tool()
    def live_automation_curve_clip(parameter: str, points: list, length: float = 4,
                                   bend: float = 0.75, name: str = "Curve",
                                   template: str | None = None, time: float | None = None,
                                   source_track: int = 0, source_slot: int = 0,
                                   target_id: int | None = None) -> Any:
        """Create an empty MIDI clip with native automation on a NEW Session track.

        Pass exactly two [[beat,value],[beat,value]] points in 0..length beats.
        Raw pan is -1..1, volume 0..1. Bend is -1..1. Use a trusted absolute local
        .alc template or the factory Chord C Sus7 Spread. Requires a local User Library.
        Switches to Session and waits for indexing. Optional time copies the verified
        clip to Arrangement in beats without replacement. Check partial results before
        retrying. No track is rolled back. Readback checks endpoints, not curve handles.

        For parameter="device", supply a trusted local Live 12 .als or .alc template
        and zero-based source_track and source_slot. Pass points=[] without target_id
        to list saved device targets. Repeat with target_id and two points to import
        a new track with the saved device chain. Use raw file values (Serum macros
        0..100). Source files are read only. The imported chain can load plug-ins.
        """
        result = {"stage": "validate", "partial": False}
        owned = None

        def call(cmd, **args):
            result["stage"] = cmd
            reply = bridge_call(bridge, cmd, args, timeout=30)
            if "error" in reply:
                raise _BridgeFailure(reply)
            return reply

        try:
            if parameter == "device":
                from ..native_clip import build_device_clip, device_targets

                source = Path(template or "").expanduser()
                if not source.is_absolute() or source.suffix.lower() not in (".als", ".alc"):
                    raise ValueError("Supply an absolute path to a trusted .als or .alc")
                if source_track < 0 or source_slot < 0:
                    raise ValueError("Use zero-based source_track and source_slot")
                if source.stat().st_size > 64 * 1024 * 1024:
                    raise ValueError("The Live template exceeds 64 MiB")
                saved = source.read_bytes()
                if target_id is None:
                    return {"source_track": source_track, "targets": device_targets(saved, source_track)}
            elif target_id is not None or source_track or source_slot:
                raise ValueError("Source indices and target_id require parameter='device'")
            _validate(parameter, points, length, bend, time, name)
            if call("system.status")["config"]["read_only"]:
                return tool_error("DarkLive is read-only", "forbidden", "browser.load")
            locations = call("samples.locations")
            result["stage"] = "prepare"
            if parameter == "device":
                path = _clip_path(locations)
                data = build_device_clip(saved, name, source_track, source_slot, target_id,
                                         length, points, bend)
            else:
                path, data = _prepare(locations, template, name, parameter, length, points, bend)
            result["stage"] = "stage_file"
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as file:
                owned = os.fstat(file.fileno())
                file.write(data)
            call("view.show", view="Session")
            uri = _find(call, path)
            # A timed-out load can still create a track. Never retry a mutation.
            result["partial"] = True
            load = call("browser.load", uri=uri)
            result["load"] = load
            clip = result["clip"] = _new_clip(load)
            address = parameter
            if parameter == "device":
                envelopes = call("automation.list", clip=clip)["envelopes"]
                if len(envelopes) != 1 or not envelopes[0].get("path"):
                    raise RuntimeError("Expected one imported device envelope")
                address = envelopes[0]["path"]
            readback = call("automation.get", clip=clip, parameter=address,
                            start=0, end=length + 0.0001, points=16, include_events=True)
            result["automation"] = readback
            expected = points
            if parameter == "device":
                info = readback["parameter"]
                # The exposed VST3 parameter reports a fraction of the saved percentage.
                if (re.fullmatch(r"Macro [1-8]", info["name"])
                        and "Serum" in info["device"] and info["max"] == 1):
                    expected = [[beat, value / 100] for beat, value in points]
            _verify(readback, expected, parameter)
            result["verified"] = True
            if time is not None:
                result["arrangement"] = call("arrangement.duplicate_clip", clip=clip,
                                             time=time, replace=False)
                transfer = result["arrangement"].get("envelopes", {})
                if not transfer.get("copied") or transfer.get("without_automation"):
                    raise RuntimeError("Arrangement automation transfer not confirmed")
            result.update(stage="done", partial=False)
        except _BridgeFailure as exc:
            result.update(exc.args[0])
        except Exception as exc:
            kind = "invalid_state"
            if isinstance(exc, FileNotFoundError):
                kind = "not_found"
            elif isinstance(exc, ValueError):
                kind = "bad_args"
            elif isinstance(exc, TimeoutError):
                kind = "timeout"
            result.update(tool_error(str(exc), kind))
        finally:
            if owned is not None:
                try:
                    if os.path.samestat(owned, path.lstat()):
                        path.unlink()
                    else:
                        result["cleanup_warning"] = "Temporary file was replaced. Left untouched"
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    result["cleanup_warning"] = str(exc)
        return result
