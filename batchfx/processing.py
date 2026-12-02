"""Operações de imagem do BatchFX. Entradas e saídas são RGBA em resolução original."""

from __future__ import annotations

import math
import re

import cv2
import numpy as np
from PIL import Image, ImageColor, ImageFilter

from .resources import check_image_size


DEFAULT_RADIUS = 2.5
DEFAULT_OPACITY = 25
DEFAULT_COLOR_PRESERVATION = 0
TYPE_A_MODES = ("lum_branca", "lum_preta", "translucida")
MOTION_DISTANCES = (10, 15, 20, 25, 30, 35, 40, 45, 50)


def _rgba(image: Image.Image) -> Image.Image:
    check_image_size(image.size)
    return image if image.mode == "RGBA" else image.convert("RGBA")


def luminance_masks(image: Image.Image, radius: float = DEFAULT_RADIUS,
                    opacity: float = DEFAULT_OPACITY) -> tuple[Image.Image, Image.Image]:
    """Return white and black luminosity masks; opacity is expressed as percent."""
    if radius < 0 or not math.isfinite(radius):
        raise ValueError("O raio deve ser um número finito maior ou igual a zero.")
    if not 0 <= opacity <= 100 or not math.isfinite(opacity):
        raise ValueError("A opacidade deve estar entre 0 e 100%. ")
    rgba = _rgba(image)
    arr = np.asarray(rgba, dtype=np.uint8)
    # Fully transparent RGB is undefined and must not leak into the luminance blur.
    # Alpha itself remains the original per-pixel A in the requested formula.
    rgb = arr[:, :, :3].astype(np.float32)
    lum = np.clip(rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32), 0, 255)
    lum = np.where(arr[:, :, 3] == 0, 0, lum).astype(np.uint8)
    lum_img = Image.fromarray(lum, "L").filter(ImageFilter.GaussianBlur(radius))
    l = np.asarray(lum_img, dtype=np.float32) / 255.0
    a = arr[:, :, 3].astype(np.float32) / 255.0
    scale = opacity / 100.0
    aw = np.rint(np.clip(l * a * scale, 0, scale) * 255).astype(np.uint8)
    ab = np.rint(np.clip((1 - l) * a * scale, 0, scale) * 255).astype(np.uint8)
    white = np.empty((*aw.shape, 4), dtype=np.uint8)
    white[:, :, :3] = 255
    white[:, :, 3] = aw
    black = np.zeros((*ab.shape, 4), dtype=np.uint8)
    black[:, :, 3] = ab
    return Image.fromarray(white, "RGBA"), Image.fromarray(black, "RGBA")


def _validate_type_a_parameters(radius, opacity, color_preservation):
    if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or not 0 <= radius <= 100:
        raise ValueError("O raio deve estar entre 0 e 100 px.")
    for value, label in ((opacity, "A opacidade"), (color_preservation, "A preservação de cores")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError(f"{label} deve estar entre 0 e 100%.")


def prepare_type_a(image: Image.Image, radius: float = DEFAULT_RADIUS) -> dict:
    """Cache source-dependent Type A channels so sliders only rerender pixels."""
    _validate_type_a_parameters(radius, 0, 0)
    rgba = _rgba(image)
    arr = np.asarray(rgba, dtype=np.uint8)
    alpha = arr[:, :, 3].astype(np.float32) / 255.0
    rgb = arr[:, :, :3].astype(np.float32) / 255.0

    # Keep the legacy luminosity route byte-for-byte compatible at P=0.
    lum = np.clip(arr[:, :, :3].astype(np.float32) @
                  np.array([0.2126, 0.7152, 0.0722], dtype=np.float32), 0, 255)
    lum = np.where(arr[:, :, 3] == 0, 0, lum).astype(np.uint8)
    lum = np.asarray(Image.fromarray(lum, "L").filter(ImageFilter.GaussianBlur(radius)),
                     dtype=np.float32) / 255.0

    # Blur premultiplied color and alpha independently; hidden RGB contributes
    # nothing, and division restores the unassociated color for interpolation.
    if radius == 0:
        alpha_blurred = alpha.copy()
        color_blurred = np.where(alpha[:, :, None] > 0, rgb, 0)
    else:
        # Float Gaussian filtering retains chroma from very low-alpha pixels;
        # an 8-bit premultiplied intermediate could round that color to black.
        alpha_blurred = cv2.GaussianBlur(alpha, (0, 0), sigmaX=radius,
                                         borderType=cv2.BORDER_REPLICATE)
        premul_blurred = cv2.GaussianBlur(rgb * alpha[:, :, None], (0, 0), sigmaX=radius,
                                          borderType=cv2.BORDER_REPLICATE)
        color_blurred = np.divide(premul_blurred, alpha_blurred[:, :, None],
                                  out=np.zeros_like(premul_blurred),
                                  where=alpha_blurred[:, :, None] > 1e-8)
        color_blurred = np.clip(color_blurred, 0, 1)
    return {"alpha": alpha, "lum": lum, "color": color_blurred}


def render_type_a(prepared: dict, opacity: float = DEFAULT_OPACITY,
                  color_preservation: float = DEFAULT_COLOR_PRESERVATION) -> dict[str, Image.Image]:
    """Render the two legacy masks and translucent photo from cached channels."""
    _validate_type_a_parameters(0, opacity, color_preservation)
    alpha = prepared["alpha"]
    lum = prepared["lum"]
    color = prepared["color"]
    strength = opacity / 100.0
    preserve = color_preservation / 100.0
    white_alpha = np.rint(np.clip(lum * alpha * strength, 0, strength) * 255).astype(np.uint8)
    black_alpha = np.rint(np.clip((1 - lum) * alpha * strength, 0, strength) * 255).astype(np.uint8)
    translucent_alpha = np.rint(np.clip(alpha * strength, 0, strength) * 255).astype(np.uint8)

    white_rgb = np.rint(((1 - preserve) + color * preserve) * 255).astype(np.uint8)
    black_rgb = np.rint((color * preserve) * 255).astype(np.uint8)
    gray = np.clip(color @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32), 0, 1)
    photo_rgb = np.rint((gray[:, :, None] * (1 - preserve) + color * preserve) * 255).astype(np.uint8)

    outputs = {}
    for key, rgb, a in (("lum_branca", white_rgb, white_alpha),
                        ("lum_preta", black_rgb, black_alpha),
                        ("translucida", photo_rgb, translucent_alpha)):
        outputs[key] = Image.fromarray(np.dstack((rgb, a)), "RGBA")
    return outputs


def process_type_a(image: Image.Image, radius: float = DEFAULT_RADIUS,
                   opacity: float = DEFAULT_OPACITY,
                   color_preservation: float = DEFAULT_COLOR_PRESERVATION) -> dict[str, Image.Image]:
    return render_type_a(prepare_type_a(image, radius), opacity, color_preservation)


def motion_kernel(distance: int, angle: float = 0) -> np.ndarray:
    """Build a normalized line kernel; distance is the support length in pixels."""
    if not isinstance(distance, int) or distance < 1:
        raise ValueError("A distância deve ser um inteiro positivo.")
    size = distance if distance % 2 else distance + 1
    kernel = np.zeros((size, size), dtype=np.float32)
    center = (size - 1) / 2
    half = (distance - 1) / 2
    radians = math.radians(angle)
    dx, dy = math.cos(radians), math.sin(radians)
    if angle % 180 == 0:
        # Even lengths span an integer number of pixel intervals: half-weight
        # endpoints make the n+1 taps symmetric around the geometric center.
        row = size // 2
        if distance % 2:
            kernel[row, :] = 1
        else:
            kernel[row, :] = 1
            kernel[row, 0] = kernel[row, -1] = 0.5
    else:
        for i in range(distance):
            t = i - half
            x = int(round(center + t * dx))
            y = int(round(center + t * dy))
            kernel[y, x] += 1
    kernel /= kernel.sum()
    return kernel


def motion_blur(image: Image.Image, distance: int, angle: float = 0) -> Image.Image:
    """Blur RGBA via premultiplied color; border pixels are replicated."""
    arr = np.asarray(_rgba(image), dtype=np.float32) / 255.0
    alpha = arr[:, :, 3:4]
    premul = arr[:, :, :3] * alpha
    kernel = motion_kernel(distance, angle)
    # OpenCV's centered anchor handles odd/even line lengths; replicate borders
    # to avoid artificial dark/transparent frames at the image boundary.
    bgr = premul[:, :, ::-1].copy()
    blurred_bgr = cv2.filter2D(bgr, -1, kernel, borderType=cv2.BORDER_REPLICATE)
    blurred_alpha = cv2.filter2D(alpha[:, :, 0], -1, kernel, borderType=cv2.BORDER_REPLICATE)
    blurred_rgb = blurred_bgr[:, :, ::-1]
    safe_alpha = blurred_alpha[:, :, None]
    rgb = np.divide(blurred_rgb, safe_alpha, out=np.zeros_like(blurred_rgb), where=safe_alpha > 1e-8)
    out = np.dstack((np.clip(rgb, 0, 1), np.clip(blurred_alpha, 0, 1)))
    out = np.rint(out * 255).astype(np.uint8)
    # Hidden RGB in zero-alpha pixels has no visual meaning and must not survive
    # into later filters or exported PNGs.
    out[out[:, :, 3] == 0, :3] = 0
    return Image.fromarray(out, "RGBA")


def _alpha_bbox(image: Image.Image):
    """Bounding box of alpha values that can actually be represented in PNG."""
    return image.convert("RGBA").getchannel("A").getbbox()


def _crop_to_alpha(image: Image.Image, origin: tuple[int, int]):
    bbox = _alpha_bbox(image)
    if bbox is None:
        return Image.new("RGBA", (1, 1)), origin
    return image.crop(bbox), (origin[0] + bbox[0], origin[1] + bbox[1])


def motion_blur_expanded(image: Image.Image, distance: int, guard: int = 2):
    """Blur in a minimally padded temporary canvas; return crop and origin."""
    rgba = _rgba(image)
    bbox = _alpha_bbox(rgba)
    if bbox is None:
        return Image.new("RGBA", (1, 1)), (0, 0)
    # Current motion kernel is horizontal, centered, and has at most this
    # many pixels of support on either side (including the even-distance case).
    support = distance // 2
    left = max(0, support - bbox[0])
    right = max(0, bbox[2] + support - rgba.width)
    left = left + guard if left else 0
    right = right + guard if right else 0
    if left or right:
        check_image_size((rgba.width + left + right, rgba.height))
        temp = Image.new("RGBA", (rgba.width + left + right, rgba.height))
        temp.alpha_composite(rgba, (left, 0))
        origin = (-left, 0)
    else:
        temp, origin = rgba, (0, 0)
    return _crop_to_alpha(motion_blur(temp, distance), origin)


def apply_drop_shadow(image: Image.Image, color: str = "#000000", opacity: float = 60,
                      offset_x: int = -3, offset_y: int = 10, blur: float = 4,
                      enabled: bool = True) -> Image.Image:
    """Add a blurred, translated shadow behind an RGBA image without changing canvas size."""
    rgba = _rgba(image)
    if not enabled:
        return rgba.copy()
    if (isinstance(opacity, bool) or not isinstance(opacity, (int, float))
            or not math.isfinite(opacity) or not 0 <= opacity <= 100):
        raise ValueError("A opacidade da sombra deve estar entre 0 e 100%.")
    if isinstance(offset_x, bool) or not isinstance(offset_x, int) or not -50 <= offset_x <= 50:
        raise ValueError("O deslocamento X deve ser um inteiro entre -50 e 50 px.")
    if isinstance(offset_y, bool) or not isinstance(offset_y, int) or not -50 <= offset_y <= 50:
        raise ValueError("O deslocamento Y deve ser um inteiro entre -50 e 50 px.")
    if (isinstance(blur, bool) or not isinstance(blur, (int, float))
            or not math.isfinite(blur) or not 0 <= blur <= 50):
        raise ValueError("O desfoque da sombra deve estar entre 0 e 50 px.")
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError("Cor de sombra inválida; use o formato #RRGGBB.")
    try:
        rgb = ImageColor.getrgb(color)
    except (ValueError, TypeError) as exc:
        raise ValueError("Cor de sombra inválida; use o formato #RRGGBB.") from exc
    if len(rgb) != 3:
        raise ValueError("A cor da sombra deve ser opaca e estar no formato #RRGGBB.")
    if opacity == 0:
        return rgba.copy()

    alpha = rgba.getchannel("A").filter(ImageFilter.GaussianBlur(blur))
    strength = opacity / 100.0
    alpha = alpha.point(lambda value: round(value * strength))
    # Affine inverse mapping shifts content by (offset_x, offset_y). A zero
    # fill exposes transparent pixels at the newly uncovered edge; it cannot wrap.
    shifted = alpha.transform(
        rgba.size,
        Image.Transform.AFFINE,
        (1, 0, -offset_x, 0, 1, -offset_y),
        resample=Image.Resampling.BICUBIC,
        fillcolor=0,
    )
    alpha_array = np.asarray(shifted, dtype=np.uint8)
    shadow_array = np.zeros((*alpha_array.shape, 4), dtype=np.uint8)
    shadow_array[:, :, :3] = np.asarray(rgb, dtype=np.uint8)
    shadow_array[:, :, :3] *= (alpha_array > 0)[:, :, None]
    shadow_array[:, :, 3] = alpha_array
    shadow = Image.fromarray(shadow_array, "RGBA")
    return Image.alpha_composite(shadow, rgba)


def apply_drop_shadow_expanded(image: Image.Image, origin: tuple[int, int], **settings):
    """Apply shadow with temporary support, then trim to exported 8-bit alpha."""
    rgba = _rgba(image)
    enabled = settings.get("enabled", True)
    opacity = settings.get("opacity", 60)
    blur = settings.get("blur", 4)
    if not enabled or opacity == 0:
        return _crop_to_alpha(rgba, origin)
    bbox = _alpha_bbox(rgba)
    if bbox is None:
        return Image.new("RGBA", (1, 1)), origin
    ox, oy = settings.get("offset_x", -3), settings.get("offset_y", 10)
    # Pillow's GaussianBlur has effective support close to 2.5 sigma. The
    # additional two temporary pixels cover discretization/resampling tails.
    support = math.ceil(2.5 * blur)
    # The Gaussian is evaluated before translation, so padding must preserve
    # its full source support as well as the shifted destination support.
    extents = (support + max(0, -ox), support + max(0, ox),
               support + max(0, -oy), support + max(0, oy))
    left = max(0, extents[0] - bbox[0]); right = max(0, bbox[2] + extents[1] - rgba.width)
    top = max(0, extents[2] - bbox[1]); bottom = max(0, bbox[3] + extents[3] - rgba.height)
    left = left + 2 if left else 0; right = right + 2 if right else 0
    top = top + 2 if top else 0; bottom = bottom + 2 if bottom else 0
    if left or right or top or bottom:
        check_image_size((rgba.width + left + right, rgba.height + top + bottom))
        temp = Image.new("RGBA", (rgba.width + left + right, rgba.height + top + bottom))
        temp.alpha_composite(rgba, (left, top))
        temp_origin = (origin[0] - left, origin[1] - top)
    else:
        temp, temp_origin = rgba, origin
    return _crop_to_alpha(apply_drop_shadow(temp, **settings), temp_origin)


def align_motion_results(original_size, results):
    """Align two cropped effects over the smallest union containing original canvas."""
    width, height = original_size
    left, top, right, bottom = 0, 0, width, height
    for image, origin in results:
        bbox = _alpha_bbox(image)
        if bbox is None:
            continue
        left = min(left, origin[0] + bbox[0]); top = min(top, origin[1] + bbox[1])
        right = max(right, origin[0] + bbox[2]); bottom = max(bottom, origin[1] + bbox[3])
    size = (right - left, bottom - top)
    check_image_size(size)
    aligned = []
    for image, origin in results:
        canvas = Image.new("RGBA", size)
        canvas.alpha_composite(image.convert("RGBA"), (origin[0] - left, origin[1] - top))
        aligned.append(canvas)
    return aligned, (left, top, right, bottom)
