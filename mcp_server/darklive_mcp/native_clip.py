"""Build a silent Live 12 Session clip from a local gzip MIDI clip template."""

import gzip
import io
import math
import xml.etree.ElementTree as ET
import zlib


_LIMIT = 64 * 1024 * 1024
_CONTROLS = ("CurveControl1X", "CurveControl1Y", "CurveControl2X", "CurveControl2Y")


def _one(parent, path):
    matches = parent.findall(path)
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {path} in {parent.tag}")
    return matches[0]


def _template(data):
    if not isinstance(data, bytes):
        raise ValueError("Expected gzip .alc bytes")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            xml = stream.read(_LIMIT + 1)
        if len(xml) > _LIMIT or b"<!DOCTYPE" in xml or b"\0" in xml:
            raise ValueError("Expected Live XML under 64 MiB without a DTD")
        root = ET.fromstring(xml.decode("utf-8"))
    except (OSError, EOFError, zlib.error, ET.ParseError) as exc:
        raise ValueError("Invalid gzip .alc or XML") from exc
    if root.tag != "Ableton" or not root.get("MinorVersion", "").startswith("12."):
        raise ValueError("Expected a Live 12 clip")
    return root


def _number(value, low, high, label):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not low <= value <= high or not math.isfinite(value)):
        raise ValueError(f"{label} must be in {low}..{high}")
    return float(value)


def _volume_gain(value):
    """Convert Live's fader to the linear gain stored in a FloatEvent.

    Follow the Live 12 calibration in remote_script/DarkLive/handlers/mixer.py.
    The MCP host runs independently of the installed Remote Script.
    """
    if value == 0:
        return 0.0
    if value >= .4:
        db = 40 * value - 34
    elif value >= .03:
        db = -66.8 + 202 * value - 200 * value ** 2
    else:
        tail = ((0, -70), (.001, -69.565), (.002, -69.151), (.005, -68.015),
                (.0075, -67.17), (.01, -66.4), (.02, -63.373), (.03, -60.92))
        for (x0, y0), (x1, y1) in zip(tail, tail[1:]):
            if value <= x1:
                db = y0 + (y1 - y0) * (value - x0) / (x1 - x0)
                break
    return 10 ** (db / 20)


def build_curve_clip(template: bytes, name: str, parameter: str, length: float,
                     points: list, bend: float) -> bytes:
    """Return gzip .alc bytes. Beats are clip-relative, values are raw mixer values.

    Requires a single Session MIDI clip with an existing ClipEnvelope. Pan is
    bipolar, volume is 0..1. A zero bend creates a straight segment.
    """
    if (not isinstance(name, str) or not name.strip() or not name.isprintable()
            or len(name) > 255):
        raise ValueError("Expected a printable clip name of 1..255 characters")
    if not isinstance(parameter, str) or parameter.lower() not in ("pan", "volume"):
        raise ValueError("Expected pan or volume")
    mixer = parameter.capitalize()
    length = _number(length, 0, 1576800, "length")
    bend = _number(bend, -1, 1, "bend")
    if not isinstance(points, list) or len(points) != 2 or any(
            not isinstance(p, (list, tuple)) or len(p) != 2 for p in points):
        raise ValueError("Expected two [beat, value] points")
    (t0, v0), (t1, v1) = [
        (_number(t, 0, length, "beat"), _number(v, -1 if mixer == "Pan" else 0, 1, mixer))
        for t, v in points
    ]
    if t0 >= t1 or v0 == v1:
        raise ValueError("A bend needs increasing beats and different values")
    if mixer == "Volume":
        v0, v1 = _volume_gain(v0), _volume_gain(v1)

    root = _template(template)
    track = _one(root, "LiveSet/Tracks/*")
    if track.tag != "MidiTrack":
        raise ValueError("Expected one MIDI track")
    chain = _one(track, "DeviceChain")
    clip = _one(chain, "MainSequencer/ClipSlotList/ClipSlot/ClipSlot/Value/MidiClip")
    if _one(root, ".//MidiClip") is not clip or root.find(".//AudioClip") is not None:
        raise ValueError("Unexpected additional clip")
    target = _one(chain, f"Mixer/{mixer}/AutomationTarget").get("Id", "")
    if not target.isascii() or not target.isdecimal() or len(target) > 10:
        raise ValueError("Invalid mixer AutomationTarget Id")

    # Strip devices before inspecting events, including any nested racks.
    _one(chain, "DeviceChain/Devices")
    for path in (".//Devices", ".//SignalModulations", ".//AutomationEnvelopes/Envelopes"):
        for container in root.findall(path):
            container.clear()
    if sum(node.get("Id") == target for node in root.iter("AutomationTarget")) != 1:
        raise ValueError("Ambiguous mixer AutomationTarget Id")
    notes = _one(clip, "Notes")
    for tag in ("KeyTracks", "PerNoteEventStore", "NoteProbabilityGroups"):
        _one(notes, tag).clear()
    ET.SubElement(notes.find("PerNoteEventStore"), "EventLists")
    for counter in notes.findall("*/NextId"):
        counter.set("Value", "1")
    for tag in ("BankSelectCoarse", "BankSelectFine", "ProgramChange"):
        for item in clip.findall(tag):
            item.set("Value", "-1")
    for flag in clip.findall("FollowAction/FollowActionEnabled"):
        flag.set("Value", "false")

    clip.set("Time", "0")
    _one(clip, "Name").set("Value", name)
    for path in ("CurrentStart", "Loop/LoopStart", "Loop/StartRelative", "Loop/HiddenLoopStart"):
        _one(clip, path).set("Value", "0")
    for path in ("CurrentEnd", "Loop/LoopEnd", "Loop/OutMarker", "Loop/HiddenLoopEnd"):
        _one(clip, path).set("Value", str(length))

    lanes = _one(clip, "Envelopes/Envelopes")
    if not len(lanes) or lanes[0].tag != "ClipEnvelope":
        raise ValueError("Missing ClipEnvelope")
    del lanes[1:]
    lane = lanes[0]
    _one(lane, "EnvelopeTarget/PointeeId").set("Value", target)
    for slot in lane.findall("LoopSlot/Value"):
        slot.clear()
    events = _one(lane, "Automation/Events")
    events.clear()
    if (_one(root, ".//ClipEnvelope") is not lane
            or any(node.tag in ("KeyTrack", "AutomationEnvelope") or node.tag.endswith("Event")
                   for node in root.iter())):
        raise ValueError("Unexpected residual automation or MIDI data")
    for index, (beat, value) in enumerate(((-63072000, v0), (t0, v0), (t1, v1))):
        event = ET.SubElement(events, "FloatEvent", Id=str(index), Time=str(beat), Value=str(value))
        if index == 1 and bend:
            # Match remote_script/DarkLive/handlers/curves.py without importing Live.
            handles = [round(.5 + .4 * bend, 12), round(.5 - .4 * bend, 12)] * 2
            event.attrib.update(zip(_CONTROLS, map(str, handles)))
    return gzip.compress(ET.tostring(root, encoding="utf-8", xml_declaration=True), mtime=0)
