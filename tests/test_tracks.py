"""Tracked geometry must behave exactly like the corresponding literal geometry."""

import numpy as np
import pytest
import xarray as xr

from xmarks import (
    ATTR_NAME,
    AnnotationError,
    annotate,
    get_annotations,
    resolve_annotations,
    track,
    validate_annotations,
)


def test_all_geometry_methods_support_selected_tracks():
    cube = xr.DataArray(np.zeros((2, 2, 4, 5)), dims=("time", "channel", "y", "x"),
                        coords={"time": [10, 20], "channel": [1, 2],
                                "pos": (("time", "channel"), [[1, 2], [3, 4]])})

    def add_marks(obj, value, **kw):
        xy = ("x", "y")
        (annotate(obj)
         .rule("x", value, **kw)
         .band("y", (0, value), **kw)
         .point(xy, (1, value), **kw)
         .segment(xy, (value, 1), (0, value), **kw)
         .arrow(xy, (1, 0), (value, value), **kw)
         .rectangle(xy, ((0, 0), (value, value)), **kw)
         .ellipse(xy, (value, 2), (1, value), angle_deg=value, **kw)
         .circle(xy, (1, 1), value, **kw)
         .polygon(xy, [(0, 0), (value, 1), (0, value)], **kw)
         .polyline(xy, [(1, value), (value, 0)], **kw)
         .text(xy, (value, 0), "Peak", **kw))

    add_marks(cube, track("pos"), sel={"time": 20})
    assert resolve_annotations(cube.sel(time=10, channel=2))["annotations"] == []
    for channel, value in [(1, 3), (2, 4)]:
        frame = cube.sel(time=20, channel=channel).transpose()
        expected = frame.drop_attrs()
        add_marks(expected, value)
        assert resolve_annotations(frame) == get_annotations(expected)
        validate_annotations(resolve_annotations(frame), frame)


@pytest.mark.parametrize("kind", ["band", "ellipse", "polygon", "segment"])
def test_degenerate_track_geometry_is_frame_local(kind):
    da = xr.DataArray([[1], [2]], dims=("time", "x"), coords={"pos": ("time", [2, 0])})
    axes = ("x", "$value")
    pos = track("pos")
    args = {
        "band": ("x", (0, pos)),
        "ellipse": (axes, (1, 1), (pos, 2)),
        "polygon": (axes, [(0, 0), (1, pos), (2, 0)]),
        "segment": (axes, (0, 0), (pos, 0)),
    }
    getattr(annotate(da), kind)(*args[kind])
    with pytest.raises(AnnotationError, match="/annotations/0"):
        resolve_annotations(da.isel(time=1))
    assert resolve_annotations(da.isel(time=0))["annotations"][0]["type"] == kind


def test_temporal_tracks_and_missing_samples():
    instants = np.array([3, "NaT"], dtype="datetime64[ns]")
    durations = np.array([7, 9], dtype="timedelta64[ns]")
    da = xr.DataArray(
        np.zeros((2, 2, 2)), dims=("frame", "time", "delay"),
        coords={"time": instants, "delay": durations, "start": ("frame", instants),
                "lag": ("frame", durations), "seconds": ("frame", [1.5, 2.5])},
    )
    (annotate(da)
     .point(("time", "delay"), (track("start"), track("lag")))
     .rule("delay", track("seconds")))
    point, rule = resolve_annotations(da.isel(frame=0))["annotations"]
    assert point["at"] == ["1970-01-01T00:00:00.000000003Z", 7e-9]
    assert rule["value"] == 1.5
    assert [a["value"] for a in resolve_annotations(da.isel(frame=1))["annotations"]] == [2.5]


@pytest.mark.parametrize("order", [("start", "end"), ("end", "start")])
def test_missing_sample_hides_partially_selected_segment_in_either_order(order):
    da = xr.DataArray([[1], [2]], dims=("channel", "x"), coords={"channel": [1, 2], "pos": np.nan})
    endpoints = {"start": [track("channel"), 0], "end": [track("pos"), 1]}
    annotate(da).add({
        "type": "segment", "coords": ["x", "$value"],
        **{key: endpoints[key] for key in order},
    })
    assert resolve_annotations(da)["annotations"] == []
    with pytest.raises(AnnotationError, match="'channel' must be scalar"):
        resolve_annotations(da.assign_coords(pos=3.0))


@pytest.mark.parametrize("source", ["missing", "frame", "wrong_type", "", "$value", 42])
def test_track_requires_compatible_coordinate(source):
    da = xr.DataArray([[1]], dims=("frame", "x"), coords={"wrong_type": ("frame", [np.datetime64("2025-01-01")])})
    with pytest.raises(AnnotationError):
        annotate(da).rule("x", track(source))
    assert ATTR_NAME not in da.attrs


def test_track_payload_and_reads_are_independent_of_length(monkeypatch):
    reads = []
    values = xr.Variable.values

    def read(variable):
        reads.append(variable.shape)
        return values.fget(variable)

    documents = []
    for n in (10, 10_000):
        cube = xr.DataArray(np.zeros((n, 2, 3)), dims=("frame", "y", "x"),
                            coords={"pos": ("frame", np.arange(n))})
        with monkeypatch.context() as patch:
            patch.setattr(xr.Variable, "values", property(read))
            annotate(cube).circle(("x", "y"), (track("pos"), 2), track("pos"))
            assert not reads
            circle, = resolve_annotations(cube.isel(frame=-1))["annotations"]
        assert reads == [()]  # One scalar read, shared by center and both radii.
        reads.clear()
        assert circle["center"] == [n - 1, 2]
        assert circle["radii"] == [n - 1, n - 1]
        documents.append(cube.attrs[ATTR_NAME])
    assert documents[0] == documents[1]
