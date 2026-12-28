"""Synthetic Live 12 XML only. No library content or running Live required."""

import gzip
import xml.etree.ElementTree as ET

import pytest

from darklive_mcp.native_clip import build_curve_clip


_XML = b"""<Ableton MinorVersion="12.0_12402"><LiveSet><Tracks><MidiTrack>
  <DeviceChain>
    <Mixer><Pan><AutomationTarget Id="37"/></Pan>
      <Volume><AutomationTarget Id="48"/></Volume></Mixer>
    <DeviceChain><Devices><PluginDevice/></Devices>
      <SignalModulations><SignalModulation/></SignalModulations></DeviceChain>
    <MainSequencer><ClipSlotList><ClipSlot><ClipSlot><Value>
      <MidiClip Time="2">
        <Name Value="Old"/><CurrentStart/><CurrentEnd/>
        <Loop><LoopStart/><StartRelative/><HiddenLoopStart/>
          <LoopEnd/><OutMarker/><HiddenLoopEnd/></Loop>
        <Notes><KeyTracks><KeyTrack><Notes><MidiNoteEvent/></Notes></KeyTrack></KeyTracks>
          <PerNoteEventStore><EventLists><EventList/></EventLists></PerNoteEventStore>
          <NoteProbabilityGroups><Group/></NoteProbabilityGroups></Notes>
        <BankSelectCoarse/><BankSelectFine/><ProgramChange Value="12"/>
        <FollowAction><FollowActionEnabled Value="true"/></FollowAction>
        <Envelopes><Envelopes>
          <ClipEnvelope Id="9"><EnvelopeTarget><PointeeId Value="99"/></EnvelopeTarget>
            <Automation><Events><EnumEvent/></Events></Automation>
            <LoopSlot><Value><Loop/></Value></LoopSlot></ClipEnvelope>
          <ClipEnvelope Id="10"><Automation><Events><FloatEvent/></Events></Automation></ClipEnvelope>
        </Envelopes></Envelopes>
      </MidiClip>
    </Value></ClipSlot></ClipSlot></ClipSlotList></MainSequencer>
  </DeviceChain>
</MidiTrack></Tracks><MainTrack><AutomationEnvelopes><Envelopes>
  <AutomationEnvelope><Automation><Events><EnumEvent/></Events></Automation></AutomationEnvelope>
</Envelopes></AutomationEnvelopes></MainTrack></LiveSet></Ableton>"""


def _build(**kwargs):
    args = dict(template=gzip.compress(_XML, mtime=0), name="Дуга & <1>", parameter="pan",
                length=8, points=[[1.5, 0], [8, 1]], bend=.75)
    return build_curve_clip(**{**args, **kwargs})


def test_silent_clip_and_length():
    data = _build()
    assert data == _build()
    root = ET.fromstring(gzip.decompress(data))
    clip, = root.findall(".//MidiClip")
    assert clip.find("Name").get("Value") == "Дуга & <1>"
    assert clip.get("Time") == "0"
    for path in ("CurrentStart", "Loop/LoopStart", "Loop/HiddenLoopStart", "Loop/StartRelative"):
        assert float(clip.find(path).get("Value")) == 0
    for path in ("CurrentEnd", "Loop/LoopEnd", "Loop/HiddenLoopEnd", "Loop/OutMarker"):
        assert float(clip.find(path).get("Value")) == 8
    for tag in ("Devices", "SignalModulations", "KeyTracks", "NoteProbabilityGroups",
                "PerNoteEventStore/EventLists", "LoopSlot/Value"):
        assert len(root.find(".//" + tag)) == 0
    for tag in ("MidiNoteEvent", "AutomationEnvelope", "EnumEvent", "PluginDevice"):
        assert root.find(".//" + tag) is None
    for tag in ("ProgramChange", "BankSelectCoarse", "BankSelectFine"):
        assert clip.find(tag).get("Value") == "-1"
    assert clip.find("FollowAction/FollowActionEnabled").get("Value") == "false"


@pytest.mark.parametrize("parameter,target,bend,start,end,handles", [
    ("Pan", "37", .75, -1, .2, [.8, .2, .8, .2]),
    ("volume", "48", -1, 1, 0, [.1, .9, .1, .9]),
    ("pan", "37", 0, 0, 1, []),
])
def test_native_events(parameter, target, bend, start, end, handles):
    data = _build(parameter=parameter, points=[[0, start], [6.25, end]], bend=bend)
    root = ET.fromstring(gzip.decompress(data))
    lane, = root.findall(".//ClipEnvelope")
    assert lane.get("Id") == "9"
    assert lane.find("EnvelopeTarget/PointeeId").get("Value") == target
    events = lane.findall("Automation/Events/*")
    assert events == root.findall(".//FloatEvent")
    assert [e.get("Id") for e in events] == ["0", "1", "2"]
    assert [float(e.get("Time")) for e in events] == [-63072000, 0, 6.25]
    expected = [10 ** (6 / 20), 10 ** (6 / 20), 0] if parameter == "volume" else [start, start, end]
    assert [float(e.get("Value")) for e in events] == expected
    assert [set(e.attrib) for e in events[::2]] == [{"Id", "Time", "Value"}] * 2
    keys = ("CurveControl1X", "CurveControl1Y", "CurveControl2X", "CurveControl2Y")
    assert [float(events[1].get(k)) for k in keys if k in events[1].attrib] == handles


@pytest.mark.parametrize("kwargs", [
    {"name": " "}, {"name": "x\0"}, {"parameter": "send"}, {"parameter": None},
    {"length": 0}, {"length": float("inf")}, {"length": True}, {"length": 7},
    {"bend": False}, {"bend": float("nan")}, {"bend": -1.01}, {"bend": 1.01},
    {"points": None}, {"points": [[0, 1]]}, {"points": [[0, 1], [1]]},
    {"points": [[0, 1], [1, 1]]}, {"points": [[1, 0], [1, 1]]},
    {"points": [[2, 0], [1, 1]]}, {"points": [[-1, 0], [1, 1]]},
    {"points": [[0, True], [1, 1]]}, {"points": [[0, 0], [1, 2]]},
    {"points": [[0, 0], [1, float("nan")]]},
    {"parameter": "Volume", "points": [[0, -.1], [1, 1]]},
    {"template": b"bad"}, {"template": gzip.compress(b"<broken")},
    {"template": gzip.compress(b"<!DOCTYPE Ableton>" + _XML)},
])
def test_invalid_input(kwargs):
    with pytest.raises(ValueError):
        _build(**kwargs)


@pytest.mark.parametrize("old,new", [
    (b"12.0_", b"11.0_"), (b'Id="37"', b'Id="bad"'),
    (b'Id="48"', b'Id="37"'),
    (b"<KeyTracks>", b"<KeyTracks/><KeyTracks>"),
    (b"<PointeeId Value=\"99\"/>", b""), (b"<Devices>", b"<Devices/><Devices>"),
    (b"</Tracks>", b"<MidiTrack/></Tracks>"), (b"</Value>", b"<MidiClip/></Value>"),
    (b"</LiveSet>", b"<AudioClip/></LiveSet>"), (b"</LiveSet>", b"<MidiNoteEvent/></LiveSet>"),
])
def test_refuse_ambiguous_or_unsafe_template(old, new):
    with pytest.raises(ValueError):
        _build(template=gzip.compress(_XML.replace(old, new)))
