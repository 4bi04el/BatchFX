"""Structural allocation checks, without an arbitrary RAM or resolution budget."""
import sys

import cv2
from PIL import Image


MEMORY_MESSAGE = ("Memória insuficiente para concluir a operação. "
                  "Feche outros aplicativos e tente novamente; a imagem original foi preservada.")


def check_image_size(size):
    width, height = size
    # Pillow/OpenCV use signed 32-bit dimensions; NumPy sizes use Py_ssize_t.
    # The largest individual working array is RGBA float32 (16 bytes/pixel).
    if (width <= 0 or height <= 0 or max(width, height) > 2**31 - 1
            or width * height > sys.maxsize // 16):
        raise ValueError("Dimensões excedem a capacidade das bibliotecas de imagem.")
    # Preserve Pillow's existing hard bomb threshold, also for generated canvases.
    # Do not lower the warning threshold or disable Pillow's own open checks.
    if Image.MAX_IMAGE_PIXELS is not None and width * height > 2 * Image.MAX_IMAGE_PIXELS:
        raise ValueError("Imagem ou canvas expandido excede a proteção de pixels do Pillow.")


def allocation_message(exc):
    if isinstance(exc, MemoryError) or (isinstance(exc, cv2.error) and exc.code == -4):
        return MEMORY_MESSAGE
    return str(exc)
