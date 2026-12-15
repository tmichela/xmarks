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
)


@pytest.fixture
def cube():
    return xr.DataArray(np.zeros((3, 4, 5)), dims=("time", "y", "x"), name="image",
                        coords={"time": [1, 2, 3], "edge_x": ("time", [10, 11, 12])})


def test_shared_and_local_marks_follow_labels(cube):
    (annotate(cube)
     .rule("x", 10)
     .point(("x", "y"), (2, 3), sel={"time": np.int64(2)})
     .text(("x", "y"), (3, 1), "Spot", sel={"time": 2}))
    doc = get_annotations(cube)
    reordered = cube.isel(time=[1, 0])
    frame = reordered.isel(time=0)
    assert get_annotations(frame, validate_coords=True) == doc
    assert resolve_annotations(reordered.isel(time=1))["annotations"] == doc["annotations"][:1]
    resolved = resolve_annotations(frame)
    assert resolved == {"version": 1, "annotations": [
        {"type": "rule", "coord": "x", "value": 10},
        {"type": "point", "coords": ["x", "y"], "at": [2, 3]},
        {"type": "text", "coords": ["x", "y"], "at": [3, 1], "label": "Spot"},
    ]}
    resolved["annotations"][1]["at"][0] = 99
    assert get_annotations(frame) == get_annotations(cube) == doc


def test_override_inherits_presentation_and_uses_winning_slot(cube):
    marks = (annotate(cube)
             .rule("x", track("edge_x"), id="edge", label="Edge", stroke_width=1,
                   stroke_color="#003366", label_style={"font_size": 14, "side": "positive"})
             .rule("y", 7)
             .rule("x", 15, id="edge", sel={"time": 2}, stroke_width=3, label_style={"side": "negative"}))
    assert marks.document["annotations"][0]["value"] == {"track": "edge_x"}
    frame = cube.sel(time=2)
    assert resolve_annotations(frame)["annotations"] == [
        {"type": "rule", "coord": "y", "value": 7},
        {"type": "rule", "coord": "x", "value": 15, "id": "edge", "label": "Edge",
         "style": {"stroke_width": 3, "stroke_color": "#003366"},
         "label_style": {"font_size": 14, "side": "negative"}},
    ]
    with pytest.raises(KeyError):
        marks.remove("edge", sel={"time": 3})
    marks.remove("edge", sel={"time": 2})
    assert [a["value"] for a in resolve_annotations(cube.sel(time=2))["annotations"]] == [11, 7]
    marks.rule("x", 14, id="edge", sel={"time": 1}).remove("edge")
    assert marks.document["annotations"] == [{"type": "rule", "coord": "y", "value": 7}]


def test_most_specific_selector_then_last_match(cube):
    stack = cube.expand_dims(run=[4, 5])
    (annotate(stack)
     .rule("x", 10, id="edge")
     .rule("x", 40, id="edge", sel={"run": 4, "time": 2})
     .rule("x", 20, id="edge", sel={"time": 2}, label="Time")
     .rule("x", 30, id="edge", sel={"run": 4}))
    assert [resolve_annotations(stack.sel(run=r, time=t))["annotations"][0]["value"]
            for r, t in [(5, 1), (5, 2), (4, 1), (4, 2)]] == [10, 20, 30, 40]
    annotate(stack).remove("edge", sel={"time": 2, "run": 4})
    winner, = resolve_annotations(stack.sel(run=4, time=2))["annotations"]
    assert winner["value"] == 30 and winner["label"] == "Time"


def test_inherited_label_must_exist_on_every_matching_frame(cube):
    stack = cube.expand_dims(channel=[1, 2])
    marks = annotate(stack).rule("x", 1, id="a", label="First", sel={"channel": 1})
    with pytest.raises(AnnotationError, match="label_style"):
        marks.rule("x", 2, id="a", sel={"time": 1}, label_style={"font_size": 14})
    marks.rule("x", 3, id="a", sel={"time": 1, "channel": 1}, label_style={"font_size": 14})
    with pytest.raises(AnnotationError, match="label_style"):
        marks.remove("a", sel={"channel": 1})
    rule, = resolve_annotations(stack.sel(channel=1, time=1))["annotations"]
    assert rule["label"] == "First" and rule["label_style"] == {"font_size": 14}


def test_resolution_requires_scalar_context(cube):
    annotate(cube).rule("x", 1, sel={"time": 2})
    for obj in [cube, cube.isel(time=[1]), cube.isel(time=1, drop=True)]:
        with pytest.raises(AnnotationError):
            resolve_annotations(obj)
    stack = cube.expand_dims(run=[4, 5])
    annotate(stack).rule("y", 1, sel={"run": 5, "time": 3})
    assert resolve_annotations(stack.sel(time=1))["annotations"] == []


@pytest.mark.parametrize("sel", [
    {}, {"unknown": 2}, {"$value": 1}, {"time": [1, 2]}, {"time": True}, {"y": 2}, {"x": 1},
    {"time": np.nan}, {"time": "2026-01-01T00:00:00Z"},
])
def test_invalid_selector_is_atomic(cube, sel):
    cube = cube.assign_coords(x=np.arange(cube.sizes["x"]))
    marks = annotate(cube).rule("x", 10)
    before = cube.attrs[ATTR_NAME]
    with pytest.raises(AnnotationError):
        marks.rule("x", 11, sel=sel)
    assert cube.attrs[ATTR_NAME] == before


def test_missing_track_values_and_sparse_correction(cube):
    cube = cube.assign_coords(edge_x=("time", [np.nan, np.nan, 2]))
    (annotate(cube)
     .rule("x", track("edge_x"), id="edge", label="Edge")
     .rule("x", 15, id="edge", sel={"time": 2}))
    assert resolve_annotations(cube.sel(time=1))["annotations"] == []
    assert resolve_annotations(cube.sel(time=2))["annotations"][0]["value"] == 15
    with pytest.raises(AnnotationError):
        resolve_annotations(cube.sel(time=3).drop_vars("edge_x"))


@pytest.mark.parametrize("replacement", [
    {"type": "rule", "coord": "y", "value": 11},
    {"type": "band", "coord": "x", "range": [1, 2]},
    {"type": "rule", "coord": "x", "value": 11, "sel": {"time": 1.0}},
])
def test_invalid_series_is_atomic(cube, replacement):
    marks = annotate(cube).rule("x", 10, id="edge", sel={"time": 1})
    before = cube.attrs[ATTR_NAME]
    with pytest.raises(AnnotationError):
        marks.extend([{"type": "rule", "coord": "y", "value": 2},
                      {"id": "edge", "sel": {"time": 2}, **replacement}])
    assert cube.attrs[ATTR_NAME] == before


def test_timestamp_selectors_preserve_ns_and_compare_utc_instants(cube):
    times = np.arange(3).astype("datetime64[ns]")
    cube = cube.assign_coords(time=times)
    marks = annotate(cube).rule("x", 10, id="edge", sel={"time": times[1]})
    equivalent = {"time": "1970-01-01T01:00:00.000000001+01:00"}
    with pytest.raises(AnnotationError):
        marks.rule("x", 11, id="edge", sel=equivalent)
    assert [len(resolve_annotations(cube.isel(time=i))["annotations"]) for i in range(3)] == [0, 1, 0]
    marks.remove("edge", sel=equivalent)
    assert marks.document["annotations"] == []


def test_duration_selectors_use_seconds(cube):
    cube = cube.assign_coords(time=np.arange(3).astype("timedelta64[ns]"))
    marks = annotate(cube).rule("x", 10, sel={"time": np.timedelta64(2, "ns")})
    assert marks.document["annotations"][0]["sel"] == {"time": 2e-9}
    assert len(resolve_annotations(cube.isel(time=2))["annotations"]) == 1


def test_duration_selector_distinguishes_adjacent_nanoseconds(cube):
    seconds = 100_000_000
    times = np.timedelta64(seconds, "s") + np.arange(-1, 2).astype("timedelta64[ns]")
    cube = cube.assign_coords(time=times)
    annotate(cube).rule("x", 10, sel={"time": seconds})
    assert [len(resolve_annotations(cube.isel(time=i))["annotations"]) for i in range(3)] == [0, 1, 0]


@pytest.mark.parametrize("engine", ["scipy", "h5netcdf"])
def test_frame_dataset_round_trip(cube, tmp_path, engine):
    pytest.importorskip(engine)
    ds = xr.Dataset({"image": cube, "other": cube.copy()})
    marks = (annotate(ds, variable="image")
             .rule("x", track("edge_x"), id="edge", label="Edge α")
             .rule("x", 15, id="edge", sel={"time": 2})
             .point(("x", "y"), (2, 3), sel={"time": 3}))
    path = tmp_path / "frames.nc"
    ds.to_netcdf(path, engine=engine)
    with xr.open_dataset(path, engine=engine) as restored:
        assert ATTR_NAME not in restored.attrs and ATTR_NAME not in restored.other.attrs
        assert get_annotations(restored, variable="image", validate_coords=True) == marks.document
        for time, value in [(1, 10), (2, 15), (3, 12)]:
            frame = restored.sel(time=time)
            resolved = resolve_annotations(frame, variable="image")["annotations"]
            assert resolved[0]["value"] == value and resolved[0]["label"] == "Edge α"
            assert len(resolved) == (2 if time == 3 else 1)
