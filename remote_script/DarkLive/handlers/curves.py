"""Native Arrangement bends on existing FloatEvents in a saved Live 12 set."""
import gzip
import hashlib
import math
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

from ..registry import BridgeError, command


_LIMIT = 64 * 1024 * 1024
_KEYS = ("CurveControl1X", "CurveControl1Y", "CurveControl2X", "CurveControl2Y")
_TAG = re.compile(rb'<FloatEvent\s[^<>]*/>')
_ATTR = re.compile(rb'\s+CurveControl[12][XY]="[^"]*"')


def _read(path):
    with gzip.open(path, "rb") as stream:
        xml = stream.read(_LIMIT + 1)
    if len(xml) > _LIMIT or b"<!DOCTYPE" in xml or b"\0" in xml:
        raise ValueError("Expected Live XML under 64 MiB without a DTD")
    return xml


def _controls(event):
    """Return saved handles in Live's X1,Y1,X2,Y2 order. None means a line."""
    if not any(key in event.attrib for key in _KEYS):
        return None
    return [float(event.get(key, "0.5")) for key in _KEYS]


def _plan(xml, track, target_id, segment_starts, bend):
    root = ET.fromstring(xml)
    if not root.get("MinorVersion", "").startswith("12."):
        raise ValueError("Requires a Live 12 set")
    tracks = root.findall("LiveSet/Tracks/*")
    if isinstance(track, bool) or not isinstance(track, int) or not 0 <= track < len(tracks):
        raise ValueError("Use a zero-based track index from the saved set")
    tr = tracks[track]
    lanes = []
    for lane in tr.findall("AutomationEnvelopes/Envelopes/AutomationEnvelope"):
        target = lane.find("EnvelopeTarget/PointeeId")
        if target is None:
            continue
        events = lane.findall("Automation/Events/*")
        if not events or any(e.tag != "FloatEvent" for e in events):
            continue
        ident = int(target.attrib["Value"])
        if target_id is None:
            lanes.append({"target_id": ident, "points": len(events),
                          "curves": [{"start": float(x.get("Time")), "controls": _controls(x)}
                                     for x in events[:-1] if float(x.get("Time")) >= 0
                                     and any(k in x.attrib for k in _KEYS)][:64],
                          "starts": [float(x.attrib["Time"]) for x in events[:-1]
                                     if float(x.attrib["Time"]) >= 0][:64]})
        elif ident == target_id:
            lanes.append(events)
    name = tr.find("Name/EffectiveName")
    report = {"track": track, "name": name.get("Value") if name is not None else ""}
    if target_id is None:
        if segment_starts:
            raise ValueError("Choose a target_id first")
        return dict(report, lanes=lanes), xml
    if (isinstance(target_id, bool) or not isinstance(target_id, int) or len(lanes) != 1
            or not isinstance(segment_starts, list) or not 1 <= len(segment_starts) <= 512):
        raise ValueError("Choose one continuous lane and 1..512 segment starts")
    if isinstance(bend, bool) or not isinstance(bend, (int, float)) or not -1 <= bend <= 1:
        raise ValueError("bend must be in -1..1")
    events = lanes[0]
    times = [float(e.attrib["Time"]) for e in events]
    controls = [round(.5 + .4 * bend, 12), round(.5 - .4 * bend, 12)] * 2
    selected = set()
    changed = set()
    segments = []
    for beat in segment_starts:
        if isinstance(beat, bool) or not isinstance(beat, (float, int)) or not math.isfinite(beat) or beat < 0:
            raise ValueError("Use non-negative beat positions")
        found = [i for i, t in enumerate(times) if abs(t-beat) < 1e-6]
        if len(found) != 1 or found[0] == len(events)-1:
            raise ValueError("Expected a unique breakpoint followed by another point at %s" % beat)
        i = found[0]
        left, right = events[i:i+2]
        if times[i+1] <= times[i] or float(left.attrib["Value"]) == float(right.attrib["Value"]):
            raise ValueError("A bend needs different values and a positive duration")
        if left in selected:
            raise ValueError("Duplicate beat")
        old = _controls(left)
        selected.add(left)
        segments.append({"start": times[i], "end": times[i+1],
                         "previous_controls": old,
                         "values": [left.get("Value"), right.get("Value")]})
        if (old is None and not bend) or (old and bend and all(
                abs(a - b) < 1e-10 for a, b in zip(old, controls))):
            continue
        changed.add(left)
    # Keep plug-in data, whitespace, encodings and every other lane byte-identical.
    tags = list(_TAG.finditer(xml))
    nodes = root.findall(".//FloatEvent")
    if len(tags) != len(nodes):
        raise ValueError("Unsupported FloatEvent layout")
    edits = []
    for tag, node in zip(tags, nodes):
        if node not in changed:
            continue
        if ET.fromstring(tag.group()).attrib != node.attrib:
            raise ValueError("Unrecognised breakpoint")
        raw = _ATTR.sub(b"", tag.group())
        if b"CurveControl" in raw:
            raise ValueError("Unsupported control attributes")
        attrs = b""
        if bend:
            attrs = "".join(' %s="%.15g"' % pair for pair in zip(_KEYS, controls)).encode("ascii")
        edits.append((tag.start(), tag.end(), raw[:-2].rstrip() + attrs + b" />"))
    if len(edits) != len(changed):
        raise ValueError("Incomplete event match")
    parts = []
    cursor = 0
    for start, stop, data in edits:
        parts.extend((xml[cursor:start], data))
        cursor = stop
    parts.append(xml[cursor:])
    result = b"".join(parts)
    ET.fromstring(result)
    return dict(report, target_id=target_id, segments=segments, changed=len(edits),
                controls=controls if bend else None), result


@command("automation.bend", mutating=True,
         doc="Preview or bend existing Arrangement segments in the saved Live 12 set")
def automation_bend(ctx, track, target_id=None, segment_starts=None, bend=0.75, confirm=False, sha256=None):
    """Edit the current saved set on disk. Reload it in Live before saving again."""
    path = getattr(ctx.song, "file_path", None)
    if not path or not path.lower().endswith(".als") or os.path.islink(path) or not os.path.isfile(path):
        raise BridgeError("invalid_state", "Save the Live Set to a regular .als first")
    if ctx.song.is_playing:
        raise BridgeError("invalid_state", "Stop playback before processing a saved set")
    try:
        stamp = os.stat(path)
        original = _read(path)
        report, result = _plan(original, track, target_id, segment_starts, bend)
        report["file"] = path
        # Bind confirmation to the exact set, original data and proposed changes.
        digest = hashlib.sha256(os.fsencode(path))
        digest.update(hashlib.sha256(original).digest())
        digest.update(hashlib.sha256(result).digest())
        report["sha256"] = digest.hexdigest()
        if target_id is None or result == original:
            return dict(report, written=False)
        report["recovery"] = path + "." + report["sha256"][:12] + ".bak"
        if confirm is not True:
            return dict(report, written=False, confirm_required=True,
                        message="Save first. Confirm the file and segments with the user. "
                                "Reopen immediately after writing. Live undo cannot revert file edits.")
        if sha256 != report["sha256"]:
            raise ValueError("Saved set changed or missing preview hash. Preview again")
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path), suffix=".tmp",
                                         delete=False) as tmp:
            temp = tmp.name
        try:
            with gzip.open(temp, "wb", compresslevel=3) as out:
                out.write(result)
            if (_read(temp) != result or ctx.song.file_path != path or ctx.song.is_playing
                    or _read(path) != original):
                raise ValueError("Set changed during verification. Preview again")
            # Keep the original stream recoverable outside Live's Undo history.
            backup = report["recovery"]
            if not os.path.lexists(backup):
                with open(path, "rb") as src, open(backup, "xb") as dst:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    os.fsync(dst.fileno())
            if os.path.islink(backup) or not os.path.isfile(backup) or _read(backup) != original:
                raise ValueError("Recovery file does not match the saved set")
            latest = os.stat(path)
            if (not os.path.samestat(stamp, latest) or stamp.st_mtime_ns != latest.st_mtime_ns
                    or stamp.st_size != latest.st_size or ctx.song.is_playing
                    or ctx.song.file_path != path):
                raise ValueError("Set changed before replacement. Preview again")
            os.replace(temp, path)
            temp = None
        finally:
            if temp is not None:
                os.unlink(temp)
        return dict(report, written=True, reopen_required=True,
                    message="Reopen the set now. Saving from the old window overwrites the bends.")
    except (OSError, EOFError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        raise BridgeError("bad_args", "Cannot bend saved automation: %s" % exc)
