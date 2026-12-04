"""
Tests for Eraser primitive.

Structure
---------
- TestEraserBasics   — draw() returns OpsSet, contains SET_PEN and LINE_TO ops
- TestEraserCoverage — zigzag motion covers the bounding box of erased objects
"""


from handanim.animations.sketch import SketchAnimation
from handanim.core.cache import DrawableCache
from handanim.core.draw_ops import OpsSet, OpsType
from handanim.core.scene import Scene
from handanim.core.styles import SketchStyle, StrokeStyle
from handanim.primitives.eraser import Eraser
from handanim.primitives.polygons import Rectangle

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_rect(top_left=(100, 100), width=200, height=150):
    return Rectangle(
        top_left=top_left,
        width=width,
        height=height,
        stroke_style=StrokeStyle(color=(0, 0, 0), width=2),
        sketch_style=SketchStyle(roughness=0, disable_multi_stroke=True),
    )


def _make_eraser(objects, width=10):
    cache = DrawableCache()
    for obj in objects:
        cache.set_drawable_opsset(obj)
    return Eraser(
        objects_to_erase=objects,
        drawable_cache=cache,
        stroke_style=StrokeStyle(color=(1, 1, 1), width=width),
        sketch_style=SketchStyle(),
    )


# ---------------------------------------------------------------------------
# Basics
# ---------------------------------------------------------------------------

class TestEraserBasics:
    def test_draw_returns_opsset(self):
        rect = _make_rect()
        eraser = _make_eraser([rect])
        assert isinstance(eraser.draw(), OpsSet)

    def test_draw_non_empty(self):
        rect = _make_rect()
        eraser = _make_eraser([rect])
        assert len(eraser.draw().opsset) > 0

    def test_draw_starts_with_set_pen(self):
        rect = _make_rect()
        result = _make_eraser([rect]).draw()
        assert result.opsset[0].type == OpsType.SET_PEN

    def test_draw_contains_line_to(self):
        rect = _make_rect()
        result = _make_eraser([rect]).draw()
        types = [op.type for op in result.opsset]
        assert OpsType.LINE_TO in types

    def test_draw_starts_with_move_to(self):
        rect = _make_rect()
        result = _make_eraser([rect]).draw()
        types = [op.type for op in result.opsset]
        assert OpsType.MOVE_TO in types

    def test_pen_width_expanded(self):
        # Eraser pen width should be 10× the stroke width
        rect = _make_rect()
        result = _make_eraser([rect], width=5).draw()
        set_pen = next(op for op in result.opsset if op.type == OpsType.SET_PEN)
        assert set_pen.data["width"] == 50  # 5 * 10


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------

class TestEraserCoverage:
    def test_lines_span_object_x_range(self):
        rect = _make_rect(top_left=(200, 100), width=300, height=200)
        result = _make_eraser([rect], width=5).draw()
        pts = []
        for op in result.opsset:
            if op.type in (OpsType.MOVE_TO, OpsType.LINE_TO):
                pts.extend(op.data)
        xs = [p[0] for p in pts]
        # The eraser should reach at least close to the right edge of the rect
        assert max(xs) >= 450  # 200 + 300 - tolerance

    def test_multiple_objects_merged(self):
        r1 = _make_rect(top_left=(50, 50), width=100, height=100)
        r2 = _make_rect(top_left=(400, 300), width=100, height=100)
        result = _make_eraser([r1, r2], width=5).draw()
        pts = []
        for op in result.opsset:
            if op.type in (OpsType.MOVE_TO, OpsType.LINE_TO):
                pts.extend(op.data)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert max(xs) >= 450
        assert max(ys) >= 350


def test_eraser_defaults_to_scene_background_and_removes_erased_objects():
    cream = (0.98, 0.96, 0.90)
    scene = Scene(background_color=cream)
    rect = _make_rect()
    scene.add(SketchAnimation(start_time=0.0, duration=1.0), rect)

    eraser = Eraser(objects_to_erase=[rect], drawable_cache=scene.drawable_cache)
    scene.add(SketchAnimation(start_time=1.0, duration=1.0), eraser)

    # Default pen color should match the scene's cream background, not white.
    eraser_ops = scene.drawable_cache.get_drawable_opsset(eraser.id)
    set_pen = next(op for op in eraser_ops.opsset if op.type == OpsType.SET_PEN)
    assert set_pen.data["color"] == cream

    # During erase (t=1.5), rect and eraser are active; after erase (t=2.0+), rect is removed.
    assert rect.id in scene.get_active_objects(1.5)
    assert rect.id not in scene.get_active_objects(2.0)
    assert rect.id not in scene.get_active_objects(2.5)


def test_colored_eraser_draws_visible_stroke_mid_erase_and_clears_after():
    import cairo
    import numpy as np

    from handanim.primitives.text import Text
    from handanim.utils.geometry import cairo_surface_to_numpy

    scene = Scene(width=400, height=300, fps=10, background_color=(0.98, 0.96, 0.90))
    word = Text(
        "EraseMe",
        position=(120, 140),
        font_size=48,
        stroke_style=StrokeStyle(color=(0.0, 0.0, 0.0), width=3),
    )
    scene.add(SketchAnimation(start_time=0.0, duration=1.0), word)

    eraser = Eraser(
        objects_to_erase=[word],
        stroke_style=StrokeStyle(color=(1.0, 0.0, 0.0), width=10),
    )
    scene.add(SketchAnimation(start_time=1.0, duration=1.0), eraser)

    ops_list = scene.create_event_timeline(max_length=2.2)

    def _render_frame_np(frame_idx: int) -> np.ndarray:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, scene.width, scene.height)
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(*scene.background_color)
        ctx.paint()
        scene._render_opsset_on_context(ctx, ops_list[frame_idx], frame_idx / scene.fps)
        return np.asarray(cairo_surface_to_numpy(surface))

    # Mid-erase (frame 15 -> t=1.5s): red eraser stroke must leave visible red pixels
    mid_frame = _render_frame_np(15)
    red_mask = (mid_frame[:, :, 0] > 200) & (mid_frame[:, :, 1] < 60) & (mid_frame[:, :, 2] < 60)
    assert int(np.sum(red_mask)) > 50

    # After erase (frame 21 -> t=2.1s): both word and red eraser are gone
    end_frame = _render_frame_np(21)
    end_red_mask = (end_frame[:, :, 0] > 200) & (end_frame[:, :, 1] < 60) & (end_frame[:, :, 2] < 60)
    end_black_mask = (end_frame[:, :, 0] < 60) & (end_frame[:, :, 1] < 60) & (end_frame[:, :, 2] < 60)
    assert int(np.sum(end_red_mask)) == 0
    assert int(np.sum(end_black_mask)) == 0


