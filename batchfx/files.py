"""Leitura validada e exportação segura de PNGs."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .resources import MEMORY_MESSAGE, check_image_size

SUPPORTED = {".png", ".jpg", ".jpeg", ".webp"}
PIL_FORMATS = ("PNG", "JPEG", "WEBP")
EXTENSION_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


class PNGSaveError(OSError):
    """A PNG write failed; includes the selected path and cleanup result."""

    def __init__(self, path: Path, cause: Exception, incomplete_removed: bool):
        self.path = path
        self.cause = cause
        self.incomplete_removed = incomplete_removed
        super().__init__(f"Não foi possível gravar {path.name}: {cause}")


class ExportError(Exception):
    """Export ended before all requested variants were written."""

    def __init__(self, written_paths: list[Path], failed_path: Path, cause: Exception):
        self.written_paths = written_paths
        self.failed_path = failed_path
        self.cause = cause
        super().__init__(str(cause))


def load_image(path: str | Path) -> Image.Image:
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED:
        raise ValueError("Formato não aceito. Selecione PNG, JPG, JPEG ou WebP estático.")
    if not path.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")
    expected_format = EXTENSION_FORMATS[path.suffix.lower()]
    try:
        with Image.open(path, formats=PIL_FORMATS) as im:
            check_image_size(im.size)
            if im.format != expected_format:
                raise ValueError("A extensão do arquivo não corresponde ao formato real da imagem.")
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError("Imagens animadas não são aceitas.")
            im.verify()
        with Image.open(path, formats=PIL_FORMATS) as im:
            check_image_size(im.size)
            if im.format != expected_format:
                raise ValueError("A extensão do arquivo não corresponde ao formato real da imagem.")
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError("Imagens animadas não são aceitas.")
            im.load()
            return ImageOps.exif_transpose(im).convert("RGBA")
    except MemoryError as exc:
        raise ValueError(MEMORY_MESSAGE) from exc
    except Image.DecompressionBombError as exc:
        raise ValueError("Imagem excede a proteção de pixels do Pillow.") from exc
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Não foi possível decodificar a imagem: {exc}") from exc


def unique_path(path: str | Path) -> Path:
    """Return an available-looking candidate; writers must reserve it exclusively."""
    path = Path(path)
    if not path.exists():
        return path
    i = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def save_png(image: Image.Image, path: str | Path) -> Path:
    requested = Path(path)
    target = requested
    stream = None
    identity = None
    try:
        requested.parent.mkdir(parents=True, exist_ok=True)
        rgba = image.convert("RGBA")
        index = 0
        while True:
            target = (requested if index == 0 else
                      requested.with_name(f"{requested.stem}_{index}{requested.suffix}"))
            try:
                stream = target.open("xb")
                identity = os.fstat(stream.fileno())
                break
            except FileExistsError:
                index += 1
        with stream:
            rgba.save(stream, format="PNG")
        return target
    except Exception as exc:
        removed = True
        if stream is not None and not stream.closed:
            try:
                stream.close()
            except OSError:
                pass
        if identity is not None:
            try:
                current = target.stat(follow_symlinks=False)
                if (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino):
                    target.unlink()
                else:
                    removed = False
            except FileNotFoundError:
                pass
            except OSError:
                removed = False
        raise PNGSaveError(target, exc, removed) from exc


def export_variants(source_path: str | Path, output_dir: str | Path,
                    variants: dict[str, Image.Image]) -> list[Path]:
    stem = Path(source_path).stem
    written = []
    for suffix, image in variants.items():
        requested = Path(output_dir) / f"{stem}_{suffix}.png"
        try:
            written.append(save_png(image, requested))
        except Exception as exc:
            failed_path = exc.path if isinstance(exc, PNGSaveError) else requested
            raise ExportError(written.copy(), failed_path, exc) from exc
    return written
