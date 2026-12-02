import numpy as np
import pytest
from PIL import Image

from batchfx.processing import (
    MOTION_DISTANCES, align_motion_results, apply_drop_shadow,
    apply_drop_shadow_expanded, luminance_masks, motion_blur,
    motion_blur_expanded, motion_kernel, prepare_type_a, render_type_a,
    process_type_a,
)


def test_masks_channels_alpha_and_formula():
    px = np.array([[[255, 255, 255, 255], [0, 0, 0, 255], [255, 0, 0, 255]]], dtype=np.uint8)
    white, black = luminance_masks(Image.fromarray(px), radius=0, opacity=25)
    w, b = np.asarray(white), np.asarray(black)
    assert white.size == (3, 1) and white.mode == black.mode == "RGBA"
    assert np.all(w[:, :, :3] == 255) and np.all(b[:, :, :3] == 0)
    assert w[0, 0, 3] == 64 and b[0, 0, 3] == 0
    assert w[0, 1, 3] == 0 and b[0, 1, 3] == 64
    assert 0 < w[0, 2, 3] < 64


def test_opacity_limits_and_transparent_hidden_rgb():
    image = Image.new("RGBA", (3, 1))
    image.putdata([(255, 255, 255, 0), (0, 0, 0, 255), (255, 255, 255, 255)])
    w0, b0 = luminance_masks(image, 2, 0)
    assert max(np.asarray(w0)[:, :, 3].flat) == max(np.asarray(b0)[:, :, 3].flat) == 0
    white, black = luminance_masks(image, 0, 100)
    assert np.asarray(white)[0, 0, 3] == np.asarray(black)[0, 0, 3] == 0
    assert np.asarray(white)[0, 2, 3] == 255 and np.asarray(black)[0, 1, 3] == 255
    assert np.asarray(white)[0, 1, 3] == 0 and np.asarray(black)[0, 2, 3] == 0


def test_gaussian_blur_changes_neighboring_luminance():
    a = np.zeros((21, 21, 4), dtype=np.uint8); a[:, :, 3] = 255
    a[10, 10, :3] = 255
    sharp, blurred = luminance_masks(Image.fromarray(a), 0, 100)[0], luminance_masks(Image.fromarray(a), 2.5, 100)[0]
    assert np.asarray(sharp)[10, 9, 3] == 0
    assert np.asarray(blurred)[10, 9, 3] > 0


def test_motion_kernel_normalized_even_odd_horizontal():
    for n in MOTION_DISTANCES:
        k = motion_kernel(n)
        assert abs(float(k.sum()) - 1) < 1e-6
        assert np.allclose(k, np.flip(k))
        row = k[k.shape[0] // 2]
        assert np.allclose(row, row[::-1])
        assert np.count_nonzero(k.sum(axis=0)) == (n if n % 2 else n + 1)
        assert abs(float(np.dot(np.arange(k.shape[1]), k.sum(axis=0))) - (k.shape[1] - 1) / 2) < 1e-6


def test_motion_variants_premultiplied_and_independent():
    a = np.zeros((9, 31, 4), dtype=np.uint8)
    a[:, :, :3] = (0, 0, 255); a[:, :, 3] = 0  # hidden blue must not bleed
    a[4, 15] = (255, 0, 0, 255)
    source = Image.fromarray(a)
    out10, out15 = motion_blur(source, 10), motion_blur(source, 15)
    assert out10.size == out15.size == source.size
    assert out10.mode == out15.mode == "RGBA"
    assert not np.array_equal(np.asarray(out10), np.asarray(out15))
    arr = np.asarray(out15)
    assert np.all(arr[arr[:, :, 3] == 0, :3] == 0)
    assert np.max(arr[:, :, 3]) <= 255


def test_all_available_motion_distances_process():
    image = Image.new("RGBA", (24, 16), (180, 30, 90, 128))
    for distance in MOTION_DISTANCES:
        result = motion_blur(image, distance)
        assert result.size == image.size and result.mode == "RGBA"


def test_drop_shadow_uses_alpha_and_composites_behind_without_wrap():
    pixels = np.zeros((5, 8, 4), dtype=np.uint8)
    pixels[:, :, :3] = (20, 240, 50)  # hidden green must not define the shadow
    pixels[2, 3] = (210, 80, 30, 255)
    source = Image.fromarray(pixels, "RGBA")
    result = apply_drop_shadow(source, "#FF0000", 100, 1, 0, 0)
    assert result.size == source.size and result.mode == "RGBA"
    assert result.getpixel((3, 2)) == (210, 80, 30, 255)  # foreground remains intact
    assert result.getpixel((4, 2)) == (255, 0, 0, 255)
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((0, 0))[:3] != (20, 240, 50)

    edge = Image.new("RGBA", (8, 5), (0, 0, 0, 0))
    edge.putpixel((0, 2), (255, 255, 255, 255))
    moved_out = apply_drop_shadow(edge, "#000000", 100, -2, 0, 0)
    assert moved_out.getpixel((7, 2))[3] == 0  # no wrap to the opposite edge
    moved_up = apply_drop_shadow(edge, "#000000", 100, 0, -3, 0)
    assert moved_up.getpixel((0, 4))[3] == 0  # vertical offset also does not wrap


def test_drop_shadow_opacity_blur_disable_and_offsets():
    source = Image.new("RGBA", (15, 9), (0, 0, 0, 0))
    source.putpixel((7, 4), (25, 100, 220, 255))
    no_shadow = apply_drop_shadow(source, "#123456", 0, -4, 3, 0)
    disabled = apply_drop_shadow(source, "#123456", 100, -4, 3, 4, enabled=False)
    assert np.array_equal(np.asarray(no_shadow), np.asarray(source))
    assert np.array_equal(np.asarray(disabled), np.asarray(source))
    hard = apply_drop_shadow(source, "#123456", 100, -2, 1, 0)
    soft = apply_drop_shadow(source, "#123456", 100, -2, 1, 2)
    assert hard.getpixel((5, 5)) == (18, 52, 86, 255)
    assert soft.getpixel((4, 5))[3] > 0  # gaussian spread beyond the hard mask
    assert soft.size == source.size
    with pytest.raises(ValueError): apply_drop_shadow(source, "#000000", 60, 51, 0, 4)
    with pytest.raises(ValueError): apply_drop_shadow(source, "black", 60, 0, 0, 4)


def test_expanded_effect_keeps_original_canvas_and_adds_only_real_bottom_extent():
    # No effect outside the original canvas means no expansion at all.
    full = Image.new("RGBA", (12, 8), (30, 40, 50, 255))
    blurred, origin = motion_blur_expanded(full, 1)
    same, same_origin = apply_drop_shadow_expanded(
        blurred, origin, enabled=False, opacity=60, offset_x=0, offset_y=0, blur=4)
    (aligned,), bounds = align_motion_results(full.size, [(same, same_origin)])
    assert bounds == (0, 0, 12, 8)
    assert aligned.size == full.size

    point = Image.new("RGBA", (8, 6))
    point.putpixel((3, 5), (220, 70, 40, 255))
    moved, moved_origin = apply_drop_shadow_expanded(
        point, (0, 0), enabled=True, color="#000000", opacity=100,
        offset_x=0, offset_y=4, blur=0)
    (result,), bounds = align_motion_results(point.size, [(moved, moved_origin)])
    assert bounds == (0, 0, 8, 10)  # exactly the four pixels needed below
    assert result.size == (8, 10)
    assert result.getpixel((3, 9))[3] == 255
    assert np.asarray(result)[:, :, 3].max() == 255


def test_motion_expansion_is_horizontal_and_alpha_bounded():
    image = Image.new("RGBA", (10, 7))
    image.putpixel((9, 3), (255, 0, 0, 255))
    blurred, origin = motion_blur_expanded(image, 5)
    (aligned,), bounds = align_motion_results(image.size, [(blurred, origin)])
    assert bounds == (0, 0, 12, 7)
    assert aligned.size == (12, 7)
    assert aligned.getpixel((11, 3))[3] > 0
    assert aligned.getpixel((12 - 1, 0))[3] == 0
    # Zero alpha remains clean even when the input contains hidden RGB.
    alpha = np.asarray(aligned)[:, :, 3]
    rgb = np.asarray(aligned)[:, :, :3]
    assert np.all(rgb[alpha == 0] == 0)


@pytest.mark.parametrize(
    "position,offset,expected_bounds",
    [((0, 5), (-3, 0), (-3, 0, 10, 10)),
     ((9, 5), (3, 0), (0, 0, 13, 10)),
     ((5, 0), (0, -4), (0, -4, 10, 10)),
     ((5, 9), (0, 4), (0, 0, 10, 14)),
     ((9, 9), (3, 4), (0, 0, 13, 14))],
)
def test_shadow_expansion_is_directional_and_exact(position, offset, expected_bounds):
    source = Image.new("RGBA", (10, 10))
    source.putpixel(position, (200, 90, 40, 255))
    rendered, origin = apply_drop_shadow_expanded(
        source, (0, 0), color="#000000", opacity=100,
        offset_x=offset[0], offset_y=offset[1], blur=0, enabled=True)
    (aligned,), bounds = align_motion_results(source.size, [(rendered, origin)])
    assert bounds == expected_bounds
    assert aligned.size == (expected_bounds[2] - expected_bounds[0],
                            expected_bounds[3] - expected_bounds[1])


def test_blurred_shadow_matches_large_canvas_reference_without_clipping():
    source = Image.new("RGBA", (15, 13))
    source.paste((230, 60, 30, 255), (9, 7, 15, 13))
    settings = dict(color="#123456", opacity=73, offset_x=-17, offset_y=19,
                    blur=12, enabled=True)
    cropped, origin = apply_drop_shadow_expanded(source, (0, 0), **settings)

    padding = 80
    reference = Image.new("RGBA", (source.width + 2 * padding, source.height + 2 * padding))
    reference.alpha_composite(source, (padding, padding))
    reference = apply_drop_shadow(reference, **settings)
    reference_crop = reference.getchannel("A").getbbox()
    assert reference_crop is not None
    expected = reference.crop(reference_crop)
    expected_origin = (reference_crop[0] - padding, reference_crop[1] - padding)
    assert origin == expected_origin
    assert np.array_equal(np.asarray(cropped), np.asarray(expected))


def test_two_effects_share_minimal_union_without_summing_margins():
    first = Image.new("RGBA", (1, 1), (1, 2, 3, 255))
    second = Image.new("RGBA", (1, 1), (4, 5, 6, 255))
    aligned, bounds = align_motion_results((20, 12), [(first, (4, 12)), (second, (-7, 2))])
    assert bounds == (-7, 0, 20, 13)
    assert [image.size for image in aligned] == [(27, 13), (27, 13)]
    # Original coordinates are shared; each image keeps its exact position.
    assert aligned[0].getpixel((11, 12)) == (1, 2, 3, 255)
    assert aligned[1].getpixel((0, 2)) == (4, 5, 6, 255)


def test_fully_transparent_expanded_result_keeps_original_dimensions():
    empty = Image.new("RGBA", (17, 9), (245, 100, 80, 0))
    blurred, origin = motion_blur_expanded(empty, 50)
    aligned, bounds = align_motion_results(empty.size, [(blurred, origin), (blurred, origin)])
    assert bounds == (0, 0, 17, 9)
    assert all(image.size == empty.size for image in aligned)
    assert all(np.asarray(image)[:, :, 3].max() == 0 for image in aligned)


def test_type_a_zero_preservation_is_exact_legacy_mask_and_alpha_is_independent():
    pixels = np.array([
        [[210, 60, 30, 255], [0, 0, 0, 160], [245, 130, 70, 0]],
        [[20, 180, 240, 100], [255, 255, 255, 255], [70, 80, 90, 0]],
    ], dtype=np.uint8)
    source = Image.fromarray(pixels, "RGBA")
    old_white_blurred, old_black_blurred = luminance_masks(source, radius=1.5, opacity=37)
    blurred_legacy = process_type_a(source, radius=1.5, opacity=37, color_preservation=0)
    assert np.array_equal(np.asarray(blurred_legacy["lum_branca"]), np.asarray(old_white_blurred))
    assert np.array_equal(np.asarray(blurred_legacy["lum_preta"]), np.asarray(old_black_blurred))
    old_white, old_black = luminance_masks(source, radius=0, opacity=37)
    prepared = prepare_type_a(source, radius=0)
    at_zero = render_type_a(prepared, opacity=37, color_preservation=0)
    assert np.array_equal(np.asarray(at_zero["lum_branca"]), np.asarray(old_white))
    assert np.array_equal(np.asarray(at_zero["lum_preta"]), np.asarray(old_black))
    at_half = render_type_a(prepared, opacity=37, color_preservation=50)
    at_full = render_type_a(prepared, opacity=37, color_preservation=100)
    for key in ("lum_branca", "lum_preta", "translucida"):
        alphas = [np.asarray(result[key])[:, :, 3] for result in (at_zero, at_half, at_full)]
        assert np.array_equal(alphas[0], alphas[1])
        assert np.array_equal(alphas[0], alphas[2])
    white_half = np.asarray(at_half["lum_branca"])
    white_zero = np.asarray(at_zero["lum_branca"])
    white_full = np.asarray(at_full["lum_branca"])
    assert np.array_equal(white_half[:, :, 3], white_zero[:, :, 3])
    assert np.any(white_half[:, :, :3] != white_zero[:, :, :3])
    assert np.any(white_half[:, :, :3] != white_full[:, :, :3])
    assert white_full[0, 0, :3].tolist() == [210, 60, 30]


def test_type_a_translucent_mode_gray_color_and_alpha_formula():
    pixels = np.array([[[200, 60, 30, 128], [10, 180, 240, 255], [100, 40, 210, 0]]], dtype=np.uint8)
    source = Image.fromarray(pixels, "RGBA")
    prepared = prepare_type_a(source, radius=0)
    gray = render_type_a(prepared, opacity=50, color_preservation=0)["translucida"]
    color = render_type_a(prepared, opacity=50, color_preservation=100)["translucida"]
    half = render_type_a(prepared, opacity=50, color_preservation=50)["translucida"]
    g, c, h = map(np.asarray, (gray, color, half))
    assert np.all(g[:, :, 0] == g[:, :, 1]) and np.all(g[:, :, 1] == g[:, :, 2])
    assert c[0, 0, :3].tolist() == [200, 60, 30]
    assert h[0, 0, :3].tolist() == [round((int(g[0, 0, 0]) + 200) / 2),
                                    round((int(g[0, 0, 1]) + 60) / 2),
                                    round((int(g[0, 0, 2]) + 30) / 2)]
    assert g[0, 0, 3] == c[0, 0, 3] == h[0, 0, 3] == 64
    assert g[0, 1, 3] == 128
    assert g[0, 2, 3] == 0
    assert gray.size == color.size == half.size == (3, 1)


def test_type_a_premultiplied_color_blur_ignores_hidden_rgb():
    impulse = Image.new("RGBA", (9, 3), (0, 0, 0, 255))
    impulse.putpixel((4, 1), (255, 0, 0, 255))
    blurred_color = process_type_a(impulse, radius=2.5, opacity=100,
                                   color_preservation=100)["translucida"]
    assert 0 < blurred_color.getpixel((3, 1))[0] < 255
    assert blurred_color.getpixel((4, 1))[0] < 255

    left = Image.new("RGBA", (7, 1), (255, 0, 200, 0))
    left.putpixel((4, 0), (20, 180, 240, 255))
    right = Image.new("RGBA", (7, 1), (0, 255, 5, 0))
    right.putpixel((4, 0), (20, 180, 240, 255))
    first = process_type_a(left, radius=2, opacity=100, color_preservation=100)
    second = process_type_a(right, radius=2, opacity=100, color_preservation=100)
    assert np.array_equal(np.asarray(first["lum_branca"]), np.asarray(second["lum_branca"]))
    assert np.array_equal(np.asarray(first["translucida"]), np.asarray(second["translucida"]))
    assert np.all(np.asarray(first["translucida"])[np.asarray(left)[:, :, 3] == 0, 3] == 0)

    faint_a = Image.new("RGBA", (9, 9), (255, 0, 180, 0))
    faint_b = Image.new("RGBA", (9, 9), (0, 255, 10, 0))
    for image in (faint_a, faint_b):
        image.putpixel((4, 4), (30, 210, 240, 1))
    low_alpha_a = process_type_a(faint_a, radius=2.5, opacity=100,
                                 color_preservation=100)["translucida"]
    low_alpha_b = process_type_a(faint_b, radius=2.5, opacity=100,
                                 color_preservation=100)["translucida"]
    assert low_alpha_a.getpixel((4, 4)) == (30, 210, 240, 1)
    assert np.array_equal(np.asarray(low_alpha_a), np.asarray(low_alpha_b))
