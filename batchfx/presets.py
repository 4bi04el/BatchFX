"""Persistent, validated user presets for the two motion variations."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path

from .processing import MOTION_DISTANCES

DEFAULT_PRESET_NAME = "Padrão BatchFX"
RESERVED_PRESET_IDS = {"__default__", "__type_a_default__"}
PRESET_VERSION = 1
_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class PresetError(ValueError):
    """A preset file or setting is invalid or could not be persisted."""


def default_settings() -> dict:
    shadow = {
        "enabled": True,
        "color": "#000000",
        "opacity": 60,
        "offset_x": -3,
        "offset_y": 10,
        "blur": 4,
    }
    return {
        "variations": [
            {"motion_distance": 10, "shadow": dict(shadow)},
            {"motion_distance": 15, "shadow": dict(shadow)},
        ]
    }


def config_file_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return base / "BatchFX" / "presets.json"


def _integer(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise PresetError(f"{label} deve ser um inteiro entre {low} e {high}.")
    return value


def validate_settings(settings: dict) -> dict:
    if not isinstance(settings, dict) or set(settings) != {"variations"}:
        raise PresetError("Configuração do preset incompleta ou inválida.")
    variations = settings["variations"]
    if not isinstance(variations, list) or len(variations) != 2:
        raise PresetError("O preset precisa conter as duas variações.")
    cleaned = []
    distances = []
    shadow_keys = {"enabled", "color", "opacity", "offset_x", "offset_y", "blur"}
    for index, variation in enumerate(variations, 1):
        if not isinstance(variation, dict) or set(variation) != {"motion_distance", "shadow"}:
            raise PresetError(f"Configuração incompleta na variação {index}.")
        distance = variation["motion_distance"]
        if isinstance(distance, bool) or not isinstance(distance, int) or distance not in MOTION_DISTANCES:
            raise PresetError(f"Intensidade de movimento inválida na variação {index}.")
        distances.append(distance)
        shadow = variation["shadow"]
        if not isinstance(shadow, dict) or set(shadow) != shadow_keys:
            raise PresetError(f"Configuração de sombra incompleta na variação {index}.")
        if not isinstance(shadow["enabled"], bool):
            raise PresetError(f"Ativação de sombra inválida na variação {index}.")
        color = shadow["color"]
        if not isinstance(color, str) or not _HEX_COLOR.fullmatch(color):
            raise PresetError(f"Cor de sombra inválida na variação {index}.")
        opacity = _integer(shadow["opacity"], 0, 100, "Opacidade")
        offset_x = _integer(shadow["offset_x"], -50, 50, "Deslocamento X")
        offset_y = _integer(shadow["offset_y"], -50, 50, "Deslocamento Y")
        blur = shadow["blur"]
        if (isinstance(blur, bool) or not isinstance(blur, (int, float))
                or not math.isfinite(blur) or not 0 <= blur <= 50):
            raise PresetError("Desfoque da sombra deve estar entre 0 e 50 px.")
        cleaned.append({
            "motion_distance": distance,
            "shadow": {"enabled": shadow["enabled"], "color": color.upper(),
                       "opacity": opacity, "offset_x": offset_x,
                       "offset_y": offset_y, "blur": blur},
        })
    if distances[0] == distances[1]:
        raise PresetError("As intensidades do preset devem ser diferentes.")
    return {"variations": cleaned}


def _validate_name(name: str, *, reject_reserved: bool = False) -> str:
    if not isinstance(name, str):
        raise PresetError("O nome do preset precisa ser texto.")
    name = name.strip()
    if not name or len(name) > 60:
        raise PresetError("O nome deve conter de 1 a 60 caracteres.")
    if name.casefold() == DEFAULT_PRESET_NAME.casefold():
        raise PresetError("Esse nome é reservado para o preset padrão interno.")
    if reject_reserved and name.casefold() in RESERVED_PRESET_IDS:
        raise PresetError("Esse nome é reservado para um preset padrão interno.")
    return name


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PresetError(f"Chave duplicada no arquivo de presets: {key}.")
        result[key] = value
    return result


def validate_presets(presets: dict) -> dict:
    if not isinstance(presets, dict):
        raise PresetError("A lista de presets precisa ser um objeto JSON.")
    cleaned = {}
    normalized_names = set()
    for raw_name, settings in presets.items():
        # Legacy files may contain these names; preserving them keeps old presets usable.
        name = _validate_name(raw_name)
        folded = name.casefold()
        if folded in normalized_names:
            raise PresetError(f"Nome de preset duplicado: {name}.")
        normalized_names.add(folded)
        cleaned[name] = validate_settings(settings)
    return cleaned


def load_presets(path: str | Path | None = None) -> dict:
    target = Path(path) if path is not None else config_file_path()
    try:
        if not target.exists():
            return {}
        data = json.loads(target.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object)
    except PresetError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PresetError(f"Não foi possível ler os presets: {exc}") from exc
    if (not isinstance(data, dict) or set(data) != {"version", "presets"}
            or isinstance(data["version"], bool) or not isinstance(data["version"], int)
            or data["version"] != PRESET_VERSION):
        raise PresetError("Arquivo de presets incompleto ou com versão não suportada.")
    return validate_presets(data["presets"])


def save_presets(presets: dict, path: str | Path | None = None) -> Path:
    target = Path(path) if path is not None else config_file_path()
    cleaned = validate_presets(presets)
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.name}.", suffix=".tmp",
                                         delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"version": PRESET_VERSION, "presets": cleaned}, stream,
                      ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        return target
    except (OSError, TypeError, ValueError) as exc:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        raise PresetError(f"Não foi possível salvar os presets: {exc}") from exc


def add_preset(presets: dict, name: str, settings: dict) -> dict:
    result = validate_presets(presets)
    cleaned_name = _validate_name(name, reject_reserved=True)
    if any(existing.casefold() == cleaned_name.casefold() for existing in result):
        raise PresetError(f"Já existe um preset chamado “{cleaned_name}”.")
    result[cleaned_name] = validate_settings(settings)
    return result


def update_preset(presets: dict, name: str, settings: dict) -> dict:
    result = validate_presets(presets)
    cleaned_name = _validate_name(name)
    if cleaned_name not in result:
        raise PresetError("Somente um preset personalizado existente pode ser atualizado.")
    result[cleaned_name] = validate_settings(settings)
    return result


def delete_preset(presets: dict, name: str) -> dict:
    result = validate_presets(presets)
    cleaned_name = name.strip() if isinstance(name, str) else ""
    if cleaned_name not in result:
        raise PresetError("O preset padrão não pode ser excluído ou o preset não existe.")
    del result[cleaned_name]
    return result
