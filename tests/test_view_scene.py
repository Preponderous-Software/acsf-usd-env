"""Frame content for ``acsf-usd view``, with no Strata involved."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from acsf_usd.schematic import CAPTION_ASCII, Vec3, spiral_point
from acsf_usd.view.model import Channel, InstanceView, Interlocutor, RunView, load_run
from acsf_usd.view.scene import (
    Layout,
    OrbitCamera,
    ViewState,
    build_frame,
    clip_lines,
    fold_ascii,
    frame_camera,
    panel_text,
    pick,
    ray_sphere,
    wrap,
)
from acsf_usd.view.strata import PRIMITIVE_CUBE, PRIMITIVE_SPHERE

W, H = 1280, 720


def test_fold_ascii() -> None:
    assert fold_ascii("a — b – c") == "a - b - c"
    assert fold_ascii("“quoted” it’s…") == '"quoted" it\'s...'
    assert fold_ascii("café naïve") == "cafe naive"
    assert fold_ascii("漢字 ok") == "?? ok"
    assert fold_ascii("tab\there\nnew") == "tab here new"


def test_wrap_at_panel_width_over_pixel_size() -> None:
    lines = wrap("word " * 100, 1248, 16)
    assert all(len(line) <= 78 for line in lines)
    assert len(lines) > 5
    clipped = clip_lines(lines, 3)
    assert len(clipped) == 3 and clipped[-1].endswith("...")
    assert clip_lines(["a"], 3) == ["a"]


def test_camera_project_and_ray_agree() -> None:
    cam = OrbitCamera(target=(0.0, -2.0, -1.4), distance=16.5, yaw=20.0, pitch=44.0)
    for p in [(0.0, 0.0, 0.0), (3.0, -0.4, 2.0), (-4.0, 1.5, -3.0)]:
        px = cam.project(p, W, H)
        assert px is not None
        origin, d = cam.ray(px[0], px[1], W, H)
        # the ray through the projected pixel passes through the point
        v = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
        t = sum(a * b for a, b in zip(v, d, strict=True))
        closest = tuple(o + t * k for o, k in zip(origin, d, strict=True))
        assert math.dist(closest, p) < 1e-6
    assert cam.project(cam.eye, W, H) is None


def test_view_matrix_maps_eye_to_origin_and_target_ahead() -> None:
    cam = OrbitCamera(target=(1.0, 2.0, 3.0), distance=10.0, yaw=33.0, pitch=21.0)
    m = cam.view_matrix()

    def apply(p: tuple[float, float, float]) -> tuple[float, float, float]:
        x, y, z = p
        return (
            m[0] * x + m[4] * y + m[8] * z + m[12],
            m[1] * x + m[5] * y + m[9] * z + m[13],
            m[2] * x + m[6] * y + m[10] * z + m[14],
        )

    assert apply(cam.eye) == pytest.approx((0, 0, 0), abs=1e-9)
    assert apply(cam.target) == pytest.approx((0, 0, -10.0))
    assert cam.orbit(0, 500).pitch == 85.0 and cam.zoom(1e-6).distance == 2.0


def test_ray_sphere() -> None:
    assert ray_sphere((0, 0, 5), (0, 0, -1), (0, 0, 0), 1.0) == pytest.approx(4.0)
    assert ray_sphere((0, 0, 5), (0, 0, 1), (0, 0, 0), 1.0) is None
    assert ray_sphere((0, 3, 5), (0, 0, -1), (0, 0, 0), 1.0) is None
    assert ray_sphere((0, 0, 0), (0, 0, -1), (0, 0, 0), 1.0) == pytest.approx(1.0)


@pytest.fixture(scope="module")
def echo(view_stages: dict[str, Path]):  # type: ignore[no-untyped-def]
    return load_run(view_stages["echo"])


def _labels(frame) -> str:  # type: ignore[no-untyped-def]
    return "\n".join(lb.text for lb in frame.labels)


def test_only_thoughts_up_to_the_cycle_are_nodes(echo) -> None:  # type: ignore[no-untyped-def]
    layout = Layout.of(echo)
    cam = frame_camera(echo)
    frame = build_frame(echo, layout, ViewState(cycle=116), cam, W, H)
    inst = echo.instances[0]
    nodes = [p for p in frame.prims if p.kind == PRIMITIVE_SPHERE and p.position != inst.stimulus]
    assert len(nodes) == sum(1 for c in inst.thoughts if c <= 116)
    # R1: node positions are the shared spiral, in cycle order
    assert nodes[0].position == spiral_point(0, 200, inst.origin)
    # R3: one ring (24 segments) per reflection so far, two for the current cycle's
    rings = sum(1 for c in inst.reflections if c <= 116) + (1 if 116.0 in inst.reflections else 0)
    ring_lines = [ln for ln in frame.lines if ln.color[:3] == (1.0, 0.55, 0.12)]
    assert len(ring_lines) == 24 * rings
    text = _labels(frame)
    assert CAPTION_ASCII in text
    assert "cycle: not journaled in this run" in text  # R4: absent channel says so
    assert "mood (final value only)" in text
    assert "cycle 116 / 200" in text


def test_stimulus_lights_only_on_perception_cycles(echo) -> None:  # type: ignore[no-untyped-def]
    inst = echo.instances[0]
    layout = Layout.of(echo)
    cam = frame_camera(echo)
    on = min(inst.perceptions)
    off = next(c for c in inst.thoughts if c not in inst.perceptions)
    for cycle, lit in ((on, True), (off, False)):
        frame = build_frame(echo, layout, ViewState(cycle=int(cycle)), cam, W, H)
        (stim,) = [p for p in frame.prims if p.position == inst.stimulus]
        assert (stim.color[1] > 0.5) is lit
        assert any(ln.a == inst.stimulus for ln in frame.lines) is lit


def test_panel_and_pick(echo) -> None:  # type: ignore[no-untyped-def]
    inst = echo.instances[0]
    heading, body = panel_text(inst, 116.0, "thought")
    assert heading == "thought at cycle 116" and body == inst.thoughts[116.0]
    assert panel_text(inst, 2.0, "reflection")[1].startswith("(no reflection")
    layout = Layout.of(echo)
    cam = frame_camera(echo)
    target = layout.positions[0][50.0]
    px = cam.project(target, W, H)
    assert px is not None
    assert pick(echo, layout, cam, px[0], px[1], W, H, 116.0) == (0, 50.0)
    # nodes after the shown cycle cannot be picked
    assert pick(echo, layout, cam, px[0], px[1], W, H, 10.0) != (0, 50.0)
    assert pick(echo, layout, cam, 2.0, 2.0, W, H, 200.0) is None


def test_replies_and_per_cycle_channels(view_stages: dict[str, Path]) -> None:
    run = load_run(view_stages["pair"])
    layout = Layout.of(run)
    cam = frame_camera(run)
    frame = build_frame(run, layout, ViewState(cycle=2, instance=1, panel="reply"), cam, W, H)
    nova = run.instances[1]
    lit = [p for p in frame.prims if p.kind == PRIMITIVE_CUBE and p.scale == (0.5, 0.5, 0.5)]
    assert any(p.color[2] > 0.9 for p in lit)
    text = _labels(frame)
    assert "reply to" in text and "HOT-2 metacognitive-surprised" in text
    assert "to " + nova.interlocutors[0].sender in text or "to Dana" in text
    assert "mood (per cycle)" in text  # Lumen journaled mood per cycle
    assert "Lumen" in text and "Nova" in text


def test_text_panel_has_one_backing_behind_its_text(echo) -> None:  # type: ignore[no-untyped-def]
    frame = build_frame(echo, Layout.of(echo), ViewState(cycle=116), frame_camera(echo), W, H)
    (panel,) = frame.panels
    assert 0 <= panel.x and panel.x + panel.width <= W
    assert 0 <= panel.y and panel.y + panel.height <= H
    assert panel.color[3] < 1.0  # alpha blended over the scene
    heading = next(lb for lb in frame.labels if lb.text.startswith("thought at cycle 116"))
    below = [lb for lb in frame.labels if lb.y >= heading.y]
    assert below and all(
        panel.x <= lb.x and panel.y <= lb.y < panel.y + panel.height for lb in below
    )


# Hand-built views (no stage): the synthetic schematic positions below are arbitrary.


def _interlocutor(sender: str, said: dict[float, str]) -> Interlocutor:
    return Interlocutor(
        name=sender,
        sender=sender,
        position=(0.0, 0.0, 0.0),
        utterance=Channel(samples=said),
        in_reply_to=Channel(),
    )


def _instance(
    origin: Vec3 = (0.0, 0.0, 0.0), interlocutors: list[Interlocutor] | None = None
) -> InstanceView:
    return InstanceView(
        name="Synthetic",
        prim_name="Synthetic",
        origin=origin,
        stimulus=(origin[0], origin[1] + 1.5, origin[2]),
        stimulus_radius=0.4,
        thoughts={1.0: "first thought"},
        reflections={2.0: "a reflection"},
        perceptions={3.0: "a perception"},
        perception_source=Channel(),
        interlocutors=interlocutors or [],
        mood={},
        mood_baseline={},
        mood_sampling="final",
        attention={},
        cycle={},
        memory={},
        cycle_indexing=None,
    )


def _run(*instances: InstanceView) -> RunView:
    return RunView(
        path=Path("synthetic.usda"),
        start=1.0,
        end=3.0,
        time_codes_per_second=1.0,
        exporter_version="0.1.0",
        instances=list(instances),
    )


def test_wrap_keeps_paragraphs_and_folds_each() -> None:
    assert wrap("", 1000, 10) == [""]
    assert wrap("one\n\ntwo", 1000, 10) == ["one", "", "two"]
    assert wrap("café — ok", 1000, 10) == ["cafe - ok"]


def test_wrap_is_never_narrower_than_eight_columns() -> None:
    # 10 px at 16 px per character is 0 columns; the floor is 8, and long words are broken
    assert wrap("abcdefghij klm", 10, 16) == ["abcdefgh", "ij klm"]


def test_clip_lines_marks_the_cut_and_leaves_the_input_alone() -> None:
    lines = ["aaaa", "bbbbbbbb", "c"]
    assert clip_lines(lines, 2) == ["aaaa", "bbbb ..."]
    assert lines == ["aaaa", "bbbbbbbb", "c"]
    assert clip_lines(["ab", "cd", "ef"], 2) == ["ab", " ..."]
    exact = ["a", "b"]
    assert clip_lines(exact, 2) is exact


def test_eye_and_basis_at_yaw_zero_look_north() -> None:
    cam = OrbitCamera(target=(0.0, 0.0, 0.0), distance=10.0, yaw=0.0, pitch=0.0)
    assert cam.eye == pytest.approx((0.0, 0.0, 10.0))
    fwd, right, up = cam.basis()
    assert fwd == pytest.approx((0.0, 0.0, -1.0))
    assert right == pytest.approx((1.0, 0.0, 0.0))
    assert up == pytest.approx((0.0, 1.0, 0.0))
    east = OrbitCamera(target=(1.0, 2.0, 3.0), distance=10.0, yaw=90.0, pitch=0.0)
    assert east.eye == pytest.approx((11.0, 2.0, 3.0))


def test_project_centres_the_target_and_hides_points_behind_the_near_plane() -> None:
    cam = OrbitCamera(target=(0.0, 0.0, 0.0), distance=10.0, yaw=0.0, pitch=0.0)
    assert cam.project(cam.target, W, H) == pytest.approx((W / 2, H / 2))
    right = cam.project((1.0, 0.0, 0.0), W, H)
    above = cam.project((0.0, 1.0, 0.0), W, H)
    assert right is not None and right[0] > W / 2 and right[1] == pytest.approx(H / 2)
    assert above is not None and above[1] < H / 2 and above[0] == pytest.approx(W / 2)
    assert cam.project((0.0, 0.0, 20.0), W, H) is None  # behind the eye
    assert cam.project((0.0, 0.0, 9.95), W, H) is None  # in front, but nearer than `near`


def test_orbit_wraps_yaw_and_clamps_pitch_and_zoom() -> None:
    cam = OrbitCamera(target=(0.0, 0.0, 0.0), distance=10.0, yaw=350.0, pitch=38.0)
    turned = cam.orbit(20.0, -100.0)
    assert turned.yaw == pytest.approx(10.0) and turned.pitch == 5.0
    assert turned.orbit(-20.0, 0.0).yaw == pytest.approx(350.0)
    assert cam.yaw == 350.0 and cam.pitch == 38.0  # orbit returns a new camera
    assert cam.zoom(1000.0).distance == 200.0
    assert cam.zoom(0.5).distance == 5.0


def test_projection_matrix_maps_near_and_far_planes_to_the_depth_range() -> None:
    cam = OrbitCamera(target=(0.0, 0.0, 0.0), distance=10.0)
    m = cam.projection_matrix(W / H)
    f = 1.0 / math.tan(math.radians(cam.fov_y) / 2)
    assert m[5] == pytest.approx(f) and m[0] == pytest.approx(f / (W / H))
    for z_view, ndc in ((-cam.near, -1.0), (-cam.far, 1.0)):
        clip_z = m[10] * z_view + m[14]
        clip_w = m[11] * z_view
        assert clip_z / clip_w == pytest.approx(ndc)


def test_ray_grazing_a_sphere_touches_it_once() -> None:
    hit = ray_sphere((0.0, 1.0, 5.0), (0.0, 0.0, -1.0), (0.0, 0.0, 0.0), 1.0)
    assert hit == pytest.approx(5.0)


def test_frame_camera_centres_on_every_instance_and_backs_off_with_their_span() -> None:
    cam = frame_camera(_run(_instance((-4.0, 0.0, 0.0)), _instance((4.0, 1.0, 2.0))))
    assert cam.target == pytest.approx((0.0, -1.5, -0.4))
    assert cam.distance == pytest.approx(16.5 + 0.95 * 8.0)
    assert cam.pitch == 44.0
    single = frame_camera(_run(_instance((2.0, 0.0, 0.0))))
    assert single.target == pytest.approx((2.0, -2.0, -1.4))
    assert single.distance == pytest.approx(16.5)


def test_panel_text_for_each_panel() -> None:
    inst = _instance(
        interlocutors=[
            _interlocutor("Dana", {2.0: "hi"}),
            _interlocutor("Eli", {2.0: "yo"}),
            _interlocutor("Quiet", {3.0: "later"}),
        ]
    )
    assert panel_text(inst, 1.0, "thought") == ("thought at cycle 1", "first thought")
    assert panel_text(inst, 2.0, "reflection") == ("reflection at cycle 2", "a reflection")
    assert panel_text(inst, 3.0, "perception") == ("perception at cycle 3", "a perception")
    assert panel_text(inst, 2.0, "reply") == ("replies at cycle 2", "to Dana: hi  to Eli: yo")
    # an unrecognised panel name falls back to the thought panel
    assert panel_text(inst, 1.0, "bogus") == ("thought at cycle 1", "first thought")


def test_panel_text_says_when_nothing_was_journaled() -> None:
    inst = _instance()
    assert panel_text(inst, 2.0, "thought")[1] == "(no thought journaled at this cycle)"
    assert panel_text(inst, 1.0, "reflection")[1] == "(no reflection journaled at this cycle)"
    assert panel_text(inst, 1.0, "perception")[1] == "(no perception journaled at this cycle)"
    assert panel_text(inst, 1.0, "reply") == (
        "replies at cycle 1",
        "(no reply journaled at this cycle)",
    )
