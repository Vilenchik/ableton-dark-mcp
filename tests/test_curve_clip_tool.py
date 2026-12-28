"""MCP -> TCP stub integration with a synthetic local User Library."""

import asyncio
import gzip
import xml.etree.ElementTree as ET

import pytest

import Live
from live_stub import factory
from live_stub_ext import arrangement_live
from test_consistency import call_tool
from test_native_clip import _XML
from darklive_mcp.client import BridgeClient
from darklive_mcp.server import create_app
from darklive_mcp.tools import curve_clip


TOOL = "live_automation_curve_clip"
ARGS = dict(parameter="pan", points=[[0, -.5], [4, .75]])


@pytest.mark.parametrize("profile", ["automation", "production", "all", "production,-automation"])
def test_profiles(profile):
    app = create_app(BridgeClient(port=9), toolsets=profile)
    names = [tool.name for tool in asyncio.run(app.list_tools())]
    assert names.count(TOOL) == (0 if "-automation" in profile else 1)


@pytest.fixture
def library(tmp_path):
    template = tmp_path / curve_clip._TEMPLATE
    template.parent.mkdir(parents=True)
    template.write_bytes(gzip.compress(_XML))
    return {"core_library": {"path": str(tmp_path), "exists": True},
            "user_library": [{"path": str(tmp_path), "exists": True}]}


@pytest.mark.parametrize("keep_envelope", [True, False])
def test_tcp_session_and_arrangement(tcp_bridge, browser, song, tmp_path, library, monkeypatch,
                                     keep_envelope):
    client = BridgeClient(host="127.0.0.1", port=tcp_bridge.port, timeout=5)
    app = create_app(client, toolsets="automation")
    request = client.request
    calls = []
    tracks = list(song.tracks)
    old = tracks[0].clip_slots[0].clip
    clips = tmp_path / "Clips"
    clips.mkdir()
    keep = clips / "PLG_existing.alc"
    keep.write_bytes(b"keep")

    def stub(cmd, args, timeout):
        calls.append(cmd)
        if cmd == "samples.locations":
            return library
        if cmd == "browser.search":
            assert args["refresh"] and args["root"] == "user_library"
            path = clips / (args["query"] + ".alc")
            assert path.is_file() and path.name.startswith("PLG_")
            if calls.count(cmd) == 2:
                factory.add_browser_item(browser.user_library, path.name, uri="query:Curve#1",
                                         is_loadable=True, load_kind="clip")
        if cmd == "arrangement.duplicate_clip":
            assert args["replace"] is False and args["time"] == 0
        reply = request(cmd, args, timeout=timeout)
        if cmd == "browser.load":
            assert args == {"uri": "query:Curve#1"}
            # The stub creates the track but has no .alc parser. Import the generated events.
            path, = [p for p in clips.iterdir() if p != keep]
            xml = ET.fromstring(gzip.decompress(path.read_bytes()))
            assert xml.find(".//MidiNoteEvent") is None
            track = song.tracks[-1]
            clip = track.clip_slots[0].clip
            clip.name = xml.find(".//MidiClip/Name").get("Value")
            env = clip.create_automation_envelope(track.mixer_device.panning)
            env._points = [[float(e.get("Time")), float(e.get("Value"))]
                           for e in xml.findall(".//FloatEvent")]
        return reply

    monkeypatch.setattr(client, "request", stub)
    uninstall = arrangement_live.install(Live, copy_envelopes=keep_envelope)
    try:
        result = call_tool(app, TOOL, dict(ARGS, time=0))
        assert result.get("verified") and result["partial"] is not keep_envelope, result
        assert result["arrangement"]["envelopes"]["copied"] is keep_envelope
        assert result["automation"]["events"] == ARGS["points"]
        assert calls.count("browser.search") == 2 and calls.count("browser.load") == 1
        assert len(song.tracks) == len(tracks) + 1
        assert song.tracks[0].clip_slots[0].clip is old
        assert len(song.tracks[-1].arrangement_clips) == 1
        assert list(clips.iterdir()) == [keep] and keep.read_bytes() == b"keep"
    finally:
        uninstall()
        client.close()


@pytest.fixture
def mock_tool(library, monkeypatch, tmp_path):
    client = BridgeClient(port=9)
    app = create_app(client, toolsets="automation")
    calls = []
    track = "song.tracks[7]"
    replies = {
        "system.status": {"config": {"read_only": False}},
        "samples.locations": library, "view.show": {},
        "browser.load": {"new_tracks": [{"path": track}],
                         "clips": [{"path": track + ".clip_slots[0].clip"}]},
        "automation.get": {"has_envelope": True, "values": [.2, .5],
                           "events": [[0, .204], [3, .801515]]},
        "arrangement.duplicate_clip": {"type": "invalid_state", "error": "occupied"},
    }

    def request(cmd, args, timeout):
        calls.append(cmd)
        if cmd == "browser.search" and cmd not in replies:
            return {"results": [{"name": args["query"], "uri": "query:Curve"}]}
        return replies[cmd]

    monkeypatch.setattr(client, "request", request)
    monkeypatch.setattr(curve_clip, "_INDEX_SECONDS", 0)

    def invoke(**kwargs):
        result = call_tool(app, TOOL, {**ARGS, **kwargs})
        assert not list((tmp_path / "Clips").glob("PLG_*.alc"))
        return result

    return invoke, replies, calls


@pytest.mark.parametrize("bad", [dict(parameter="send"), dict(points=[[0, 0]]),
                                 dict(points=[[0, False], [1, 1]]), dict(time=-1),
                                 dict(bend=2), dict(points=[[2, 1], [1, 0]]),
                                 dict(parameter="volume", points=[[0, -.1], [4, 1]])])
def test_invalid(mock_tool, bad):
    invoke, _, calls = mock_tool
    assert invoke(**bad)["type"] == "bad_args"
    assert not calls


def test_read_only(mock_tool):
    invoke, replies, calls = mock_tool
    replies["system.status"]["config"]["read_only"] = True
    assert invoke()["type"] == "forbidden"
    assert calls == ["system.status"]


def test_device_preview_and_nested_serum_macro(mock_tool, tmp_path):
    from test_native_device_clip import _XML as device_xml

    invoke, replies, calls = mock_tool
    source = tmp_path / "source.als"
    source.write_bytes(gzip.compress(device_xml))
    args = dict(parameter="device", template=str(source), source_track=1, source_slot=1)
    assert invoke(**args, points=[])["targets"][0]["target_id"] == 24295
    assert not calls
    parameter = "song.tracks[7].devices[0].chains[0].devices[0].parameters[1]"
    replies["automation.list"] = {"envelopes": [{"path": parameter}]}
    replies["automation.get"] = {
        "parameter": {"name": "Macro 1", "device": "Rack > Serum 2", "max": 1},
        "has_envelope": True, "events": [[0, .12], [3, .7]], "values": [.12, .62, .7],
    }
    replies["arrangement.duplicate_clip"] = {"envelopes": {"copied": True}}
    result = invoke(**args, target_id=24295, points=[[0, 12], [3, 70]], time=8)
    assert result["verified"] and result["stage"] == "done"
    assert gzip.decompress(source.read_bytes()) == device_xml


def test_timeout(mock_tool):
    invoke, replies, calls = mock_tool
    replies["browser.search"] = {"results": [{"name": "PLG_other.alc", "uri": "wrong"}]}
    assert invoke()["type"] == "timeout"
    assert "browser.load" not in calls


def test_wrong_track(mock_tool):
    invoke, replies, calls = mock_tool
    replies["browser.load"]["new_tracks"][0]["path"] = "song.tracks[3]"
    assert invoke(time=4)["partial"]
    assert calls[-1] == "browser.load"


def test_volume_and_partial_copy(mock_tool, tmp_path):
    invoke, replies, calls = mock_tool
    template = tmp_path / "custom.alc"
    template.write_bytes(gzip.compress(_XML))
    replies["samples.locations"]["core_library"] = None
    args = dict(template=str(template), parameter="volume", points=[[0, .2], [3, .8]])
    assert invoke(**args)["verified"] and calls[-1] == "automation.get"
    result = invoke(**args, time=8)
    assert result["verified"] and result["partial"] and result["error"] == "occupied"
    replies["arrangement.duplicate_clip"] = {"envelopes": {"copied": False}}
    result = invoke(**args, time=8)
    assert result["partial"] and result["arrangement"]["envelopes"]["copied"] is False
    replies["automation.get"]["events"][0][1] = .500504
    assert invoke(**args, time=8)["partial"] and calls[-1] == "automation.get"
    assert calls.count("arrangement.duplicate_clip") == 2
    assert gzip.decompress(template.read_bytes()) == _XML


@pytest.mark.parametrize("values", [[], [None], [1.0]])
def test_invalid_samples_block_copy(mock_tool, values):
    invoke, replies, calls = mock_tool
    replies["automation.get"].update(values=values, events=ARGS["points"])
    assert invoke(time=0)["partial"] and calls[-1] == "automation.get"
