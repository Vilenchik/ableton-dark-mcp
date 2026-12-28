"""Synthetic Live 12 rack, VST3 parameter and Session slot structure."""

import gzip
import xml.etree.ElementTree as ET

import pytest

from darklive_mcp.native_clip import build_device_clip, device_targets


_XML = b"""<Ableton MinorVersion="12.0_12402"><LiveSet><Tracks>
<AudioTrack><AutomationTarget Id="5"/></AudioTrack>
<MidiTrack Id="8"><AutomationEnvelopes><Envelopes><AutomationEnvelope/>
</Envelopes></AutomationEnvelopes><DeviceChain>
<Mixer><Sends><TrackSendHolder/></Sends><Pan><AutomationTarget Id="6"/></Pan></Mixer>
<MainSequencer><ClipSlotList>
<ClipSlot Id="1"><ClipSlot><Value/></ClipSlot></ClipSlot>
<ClipSlot Id="15"><ClipSlot><Value><MidiClip Time="8">
<CurrentStart/><CurrentEnd/><Loop><LoopStart/><StartRelative/><HiddenLoopStart/>
<LoopEnd/><OutMarker/><HiddenLoopEnd/></Loop><Name/><Color Value="7"/>
<Envelopes><Envelopes><ClipEnvelope><Automation><Events><EnumEvent/></Events>
</Automation></ClipEnvelope></Envelopes></Envelopes>
<Notes><KeyTracks><KeyTrack><MidiNoteEvent/></KeyTrack></KeyTracks>
<PerNoteEventStore><EventLists><EventList/></EventLists></PerNoteEventStore>
<NoteProbabilityGroups><Group/></NoteProbabilityGroups></Notes>
<ProgramChange Value="12"/><FollowAction><FollowActionEnabled Value="true"/></FollowAction>
</MidiClip></Value></ClipSlot></ClipSlot>
<ClipSlot Id="0"><ClipSlot><Value><MidiClip/></Value></ClipSlot></ClipSlot>
</ClipSlotList><ClipTimeable><ArrangerAutomation><Events><MidiClip/></Events>
</ArrangerAutomation></ClipTimeable></MainSequencer>
<FreezeSequencer><ClipSlotList><ClipSlot><ClipSlot><Value><AudioClip/></Value></ClipSlot>
</ClipSlot></ClipSlotList></FreezeSequencer>
<DeviceChain><Devices><InstrumentGroupDevice><Branches><InstrumentBranch>
<DeviceChain><MidiToAudioDeviceChain><Devices><PluginDevice>
<PluginDesc><Vst3PluginInfo><Name Value="Serum 2"/><Preset>STATE</Preset></Vst3PluginInfo></PluginDesc>
<ParameterList><PluginFloatParameter Id="0"><ParameterName Value="Macro 1"/>
<ParameterId Value="7000000"/><ParameterValue><Manual Value="12"/>
<MidiControllerRange><Min Value="0"/><Max Value="100"/></MidiControllerRange>
<AutomationTarget Id="24295"/><ModulationTarget Id="24296"/></ParameterValue>
<LastInternalRange><First Value="0"/><Last Value="1"/></LastInternalRange>
</PluginFloatParameter></ParameterList></PluginDevice></Devices></MidiToAudioDeviceChain>
</DeviceChain></InstrumentBranch></Branches></InstrumentGroupDevice>
<Compressor2><Threshold><Manual Value=".5"/><MidiControllerRange><Min Value=".01"/>
<Max Value="2"/></MidiControllerRange><AutomationTarget Id="33"/></Threshold></Compressor2>
</Devices></DeviceChain></DeviceChain></MidiTrack><ReturnTrack/></Tracks>
<MainTrack><Devices><PluginDevice/></Devices></MainTrack><PreHearTrack/>
<Scenes><Scene/><Scene/><Scene/></Scenes></LiveSet></Ableton>"""


def _build(**kwargs):
    args = dict(template=gzip.compress(_XML), name="A & B", track=1, slot=1,
                target_id=24295, length=32, points=[[0, 12], [32, 31]], bend=.75)
    return build_device_clip(**{**args, **kwargs})


def test_preview_and_round_trip():
    source = gzip.compress(_XML)
    rows = device_targets(source, 1)
    assert rows == [
        dict(target_id=24295, device="Serum 2", parameter="Macro 1", min=0, max=100, manual=12),
        dict(target_id=33, device="Compressor2", parameter="Threshold", min=.01, max=2, manual=.5),
    ]
    data = _build(template=source)
    assert gzip.decompress(source) == _XML
    assert data == _build()
    assert device_targets(data, 0) == rows
    root = ET.fromstring(gzip.decompress(data))
    assert root.find("LiveSet/GroovePool/Grooves") is not None
    track, = root.find("LiveSet/Tracks")
    assert track.tag == "MidiTrack"
    assert root.find(".//Preset").text == "STATE"
    assert len(root.find(".//MainSequencer/ClipSlotList")) == len(root.find("LiveSet/Scenes")) == 1
    clip, = root.iter("MidiClip")
    assert clip.find("Color").get("Value") == "7"
    assert clip.find("Name").get("Value") == "A & B"
    assert clip.find("Loop/LoopEnd").get("Value") == "32.0"
    assert clip.find("ProgramChange").get("Value") == "-1"
    assert clip.find("FollowAction/FollowActionEnabled").get("Value") == "false"
    for tag in ("MainTrack", "PreHearTrack", "ReturnTrack", "TrackSendHolder", "AudioClip",
                "AutomationEnvelope", "EnumEvent", "MidiNoteEvent", "KeyTrack", "EventList", "Group"):
        assert root.find(".//" + tag) is None
    lane, = root.iter("ClipEnvelope")
    assert lane.find("EnvelopeTarget/PointeeId").get("Value") == "24295"
    events = list(root.iter("FloatEvent"))
    assert [(float(e.get("Time")), float(e.get("Value"))) for e in events] == [
        (-63072000, 12), (0, 12), (32, 31)]
    assert events[1].get("CurveControl1X") == "0.8"
    assert events[1].get("CurveControl2Y") == "0.2"
    again = _build(template=data, track=0, slot=0, target_id=33, points=[[0, 2], [4, .01]], bend=0)
    assert b"CurveControl" not in gzip.decompress(again)


def test_no_previous_envelope_required():
    root = ET.fromstring(_XML)
    root.find(".//MidiClip/Envelopes/Envelopes").clear()
    data = _build(template=gzip.compress(ET.tostring(root)), points=[[0, 0], [32, 100]])
    assert b'Value="100.0"' in gzip.decompress(data)


@pytest.mark.parametrize("kwargs", [
    {"track": 0}, {"track": -1}, {"track": 2}, {"track": True},
    {"slot": 0}, {"slot": -1}, {"slot": 3}, {"slot": True},
    {"target_id": 5}, {"target_id": 6}, {"target_id": 24296}, {"target_id": 7000000},
    {"target_id": 24295.0}, {"points": [[0, -1], [1, 0]]}, {"points": [[0, 0], [1, 101]]},
    {"template": gzip.compress(_XML.replace(b'Id="5"', b'Id="24295"'))},
])
def test_invalid_device_selection(kwargs):
    with pytest.raises(ValueError):
        _build(**kwargs)
