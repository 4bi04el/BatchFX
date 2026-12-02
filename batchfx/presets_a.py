"""Separate, validated and atomic persistence for Type A presets."""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path

from .presets import PRESET_VERSION, PresetError, _unique_json_object, _validate_name
from .processing import DEFAULT_COLOR_PRESERVATION, DEFAULT_OPACITY, DEFAULT_RADIUS, TYPE_A_MODES


def type_a_default_settings() -> dict:
    return {
        "radius": DEFAULT_RADIUS,
        "opacity": DEFAULT_OPACITY,
        "color_preservation": DEFAULT_COLOR_PRESERVATION,
        "mode": "lum_branca",
    }


def type_a_config_file_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return base / "BatchFX" / "presets_tipo_a.json"


def validate_type_a_settings(settings: dict) -> dict:
    expected = {"radius", "opacity", "color_preservation", "mode"}
    if not isinstance(settings, dict) or set(settings) != expected:
        raise PresetError("Configuração de preset do Tipo A incompleta ou inválida.")
    radius = settings["radius"]
    if (isinstance(radius, bool) or not isinstance(radius, (int, float))
            or not math.isfinite(radius) or not 0 <= radius <= 100):
        raise PresetError("O raio gaussiano deve estar entre 0 e 100 px.")
    opacity = settings["opacity"]
    preserve = settings["color_preservation"]
    for value, label in ((opacity, "Opacidade"), (preserve, "Preservação de cores")):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise PresetError(f"{label} deve ser um inteiro entre 0 e 100%.")
    mode = settings["mode"]
    if mode not in TYPE_A_MODES:
        raise PresetError("Modo de tratamento do Tipo A inválido.")
    return {"radius": float(radius), "opacity": opacity,
            "color_preservation": preserve, "mode": mode}


def validate_type_a_presets(presets: dict) -> dict:
    if not isinstance(presets, dict):
        raise PresetError("A lista de presets do Tipo A precisa ser um objeto JSON.")
    cleaned = {}
    names = set()
    for raw_name, settings in presets.items():
        name = _validate_name(raw_name)
        folded = name.casefold()
        if folded in names:
            raise PresetError(f"Nome de preset duplicado: {name}.")
        names.add(folded)
        cleaned[name] = validate_type_a_settings(settings)
    return cleaned


def load_type_a_presets(path: str | Path | None = None) -> dict:
    target = Path(path) if path is not None else type_a_config_file_path()
    try:
        if not target.exists():
            return {}
        data = json.loads(target.read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object)
    except PresetError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PresetError(f"Não foi possível ler presets do Tipo A: {exc}") from exc
    if (not isinstance(data, dict) or set(data) != {"version", "presets"}
            or isinstance(data["version"], bool) or not isinstance(data["version"], int)
            or data["version"] != PRESET_VERSION):
        raise PresetError("Arquivo de presets do Tipo A incompleto ou com versão não suportada.")
    return validate_type_a_presets(data["presets"])


def save_type_a_presets(presets: dict, path: str | Path | None = None) -> Path:
    target = Path(path) if path is not None else type_a_config_file_path()
    cleaned = validate_type_a_presets(presets)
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
        raise PresetError(f"Não foi possível salvar presets do Tipo A: {exc}") from exc


def add_type_a_preset(presets: dict, name: str, settings: dict) -> dict:
    result = validate_type_a_presets(presets)
    cleaned_name = _validate_name(name, reject_reserved=True)
    if any(existing.casefold() == cleaned_name.casefold() for existing in result):
        raise PresetError(f"Já existe um preset chamado “{cleaned_name}”.")
    result[cleaned_name] = validate_type_a_settings(settings)
    return result


def update_type_a_preset(presets: dict, name: str, settings: dict) -> dict:
    result = validate_type_a_presets(presets)
    cleaned_name = _validate_name(name)
    if cleaned_name not in result:
        raise PresetError("Somente um preset personalizado do Tipo A existente pode ser atualizado.")
    result[cleaned_name] = validate_type_a_settings(settings)
    return result


def delete_type_a_preset(presets: dict, name: str) -> dict:
    result = validate_type_a_presets(presets)
    cleaned_name = name.strip() if isinstance(name, str) else ""
    if cleaned_name not in result:
        raise PresetError("O preset padrão do Tipo A não pode ser excluído ou o preset não existe.")
    del result[cleaned_name]
    return result
