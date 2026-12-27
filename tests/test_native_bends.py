"""Round-trip checks for native Live 12 automation segments."""
import gzip
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from DarkLive.handlers.curves import _plan, automation_bend
from DarkLive.registry import BridgeError


XML = b"""<Ableton MinorVersion="12.0_12402"><LiveSet><Tracks><MidiTrack>
<Name><EffectiveName Value="Keys" /></Name>
<AutomationEnvelopes><Envelopes><AutomationEnvelope>
<EnvelopeTarget><PointeeId Value="17" /></EnvelopeTarget>
<Automation><Events>
<FloatEvent Id="0" Time="-63072000" Value="12" />
<FloatEvent Id="1" Time="0" Value="12" />
<FloatEvent Id="2" Time="32" Value="31" />
<FloatEvent Id="3" Time="64" Value="12" />
</Events></Automation></AutomationEnvelope></Envelopes></AutomationEnvelopes>
<MidiClip><FloatEvent Id="1" Time="0" Value="12" /></MidiClip>
</MidiTrack></Tracks></LiveSet></Ableton>"""


@pytest.mark.parametrize("bend", [-0.75, 0.75])
def test_native_bend_roundtrip(tmp_path, bend):
    path = tmp_path / "Test.als"
    path.write_bytes(gzip.compress(XML))
    ctx = SimpleNamespace(song=SimpleNamespace(file_path=str(path), is_playing=False))
    assert automation_bend(ctx, 0)["lanes"][0]["starts"] == [0, 32]
    preview = automation_bend(ctx, 0, 17, [0], bend)
    assert preview["confirm_required"] and gzip.decompress(path.read_bytes()) == XML
    with pytest.raises(BridgeError):
        automation_bend(ctx, 0, 17, [32], bend, True, preview["sha256"])
    result = automation_bend(ctx, 0, 17, [0], bend, True, preview["sha256"])
    assert result["written"] and result["reopen_required"]
    backup = tmp_path / (path.name + "." + preview["sha256"][:12] + ".bak")
    assert gzip.decompress(backup.read_bytes()) == XML
    content = gzip.decompress(path.read_bytes())
    events = ET.fromstring(content).findall(".//FloatEvent")
    assert len(events) == 5
    assert [i for i, ev in enumerate(events) if "CurveControl1X" in ev.attrib] == [1]
    assert float(events[1].get("CurveControl1Y")) == pytest.approx(.5 - .4*bend)
    assert _plan(content, 0, 17, [0], 0)[1] == XML
    assert _plan(content, 0, 17, [0], bend)[1] == content


@pytest.mark.parametrize("track,target,beats,bend", [
    (-1, 17, [0], 1), (0, 100, [0], 1), (0, 17, [0, 0], 1),
    (0, 17, [1], 1), (0, 17, [64], 1), (0, 17, [0], 2),
    (0, 17, [-63072000], 1), (0, 17, [float("nan")], 1),
])
def test_bad_bends(track, target, beats, bend):
    with pytest.raises(ValueError):
        _plan(XML, track, target, beats, bend)


def test_stale_preview_and_playing(tmp_path):
    path = tmp_path / "Test.als"
    path.write_bytes(gzip.compress(XML))
    ctx = SimpleNamespace(song=SimpleNamespace(file_path=str(path), is_playing=False))
    token = automation_bend(ctx, 0, 17, [0])["sha256"]
    changed = gzip.compress(XML.replace(b"Keys", b"Bass"))
    path.write_bytes(changed)
    with pytest.raises(BridgeError):
        automation_bend(ctx, 0, 17, [0], confirm=True, sha256=token)
    ctx.song.is_playing = True
    with pytest.raises(BridgeError):
        automation_bend(ctx, 0)
    assert path.read_bytes() == changed


def test_multiple_segments_and_live_precision(tmp_path):
    path = tmp_path / "Multi.als"
    path.write_bytes(gzip.compress(XML))
    ctx = SimpleNamespace(song=SimpleNamespace(file_path=str(path), is_playing=False))
    args = dict(track=0, target_id=17, segment_starts=[32, 0], bend=.75)
    plan = automation_bend(ctx, **args)
    assert plan["changed"] == 2
    automation_bend(ctx, **args, confirm=True, sha256=plan["sha256"])
    data = gzip.decompress(path.read_bytes())
    # Live writes a longer decimal on save than the preview.
    path.write_bytes(gzip.compress(data.replace(b'"0.8"', b'"0.800000000000000044"')))
    lanes = automation_bend(ctx, 0)["lanes"]
    assert [event["start"] for event in lanes[0]["curves"]] == [0, 32]
    same = automation_bend(ctx, **args)
    assert same["changed"] == 0 and not same["written"]
    assert _plan(data, 0, 17, [0, 32], 0)[1] == XML


def test_noop_preserves_original_layout():
    compact = XML.replace(b' />', b'/>')
    assert _plan(compact, 0, 17, [0], 0)[1] == compact
    with pytest.raises(ValueError):
        _plan(XML, 0, 17, "0", 1)
