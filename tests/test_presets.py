import json

import pytest

from batchfx.presets import (
    DEFAULT_PRESET_NAME, PresetError, add_preset, config_file_path, default_settings,
    delete_preset, load_presets, save_presets, update_preset, validate_settings,
)
from batchfx.presets_a import (
    add_type_a_preset, delete_type_a_preset, load_type_a_presets,
    save_type_a_presets, type_a_config_file_path, type_a_default_settings,
    update_type_a_preset, validate_type_a_settings,
)


def test_presets_round_trip_and_explicit_update_delete(tmp_path):
    path = tmp_path / "xdg" / "BatchFX" / "presets.json"
    settings = default_settings()
    settings["variations"][0]["motion_distance"] = 20
    settings["variations"][1]["motion_distance"] = 45
    settings["variations"][0]["shadow"].update(color="#336699", offset_x=17, opacity=42)
    presets = add_preset({}, "Produto", settings)
    assert load_presets(path) == {}
    save_presets(presets, path)
    assert path.is_file()
    assert load_presets(path) == presets
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "image" not in raw and "path" not in raw

    changed = default_settings()
    changed["variations"][0]["shadow"]["enabled"] = False
    updated = update_preset(presets, "Produto", changed)
    assert updated["Produto"]["variations"][0]["shadow"]["enabled"] is False
    assert presets["Produto"]["variations"][0]["shadow"]["enabled"] is True
    save_presets(updated, path)
    assert load_presets(path) == updated
    assert delete_preset(updated, "Produto") == {}


def test_presets_validate_names_ranges_defaults_and_motion_uniqueness():
    defaults = default_settings()
    assert [v["motion_distance"] for v in validate_settings(defaults)["variations"]] == [10, 15]
    with pytest.raises(PresetError): add_preset({}, "  ", defaults)
    with pytest.raises(PresetError): add_preset({}, DEFAULT_PRESET_NAME, defaults)
    with pytest.raises(PresetError): add_preset({"Studio": defaults}, "studio", defaults)
    same = default_settings(); same["variations"][1]["motion_distance"] = 10
    with pytest.raises(PresetError): validate_settings(same)
    bad = default_settings(); bad["variations"][0]["shadow"]["offset_x"] = 51
    with pytest.raises(PresetError): validate_settings(bad)
    bad = default_settings(); bad["variations"][1]["motion_distance"] = 20.0
    with pytest.raises(PresetError): validate_settings(bad)
    with pytest.raises(PresetError): delete_preset({}, DEFAULT_PRESET_NAME)


@pytest.mark.parametrize("name", ["__default__", " __DEFAULT__ ", "__type_a_default__", " __TYPE_A_DEFAULT__ "])
def test_reserved_selector_ids_cannot_be_created(name):
    with pytest.raises(PresetError):
        add_preset({}, name, default_settings())
    with pytest.raises(PresetError):
        add_type_a_preset({}, name, type_a_default_settings())


def test_legacy_reserved_id_names_load_and_remain_editable(tmp_path):
    motion = {"__default__": default_settings(), "__type_a_default__": default_settings()}
    path = tmp_path / "presets.json"
    save_presets(motion, path)
    loaded = load_presets(path)
    changed = default_settings()
    changed["variations"][0]["shadow"]["color"] = "#123456"
    updated = update_preset(loaded, "__default__", changed)
    assert updated["__default__"]["variations"][0]["shadow"]["color"] == "#123456"
    save_presets(updated, path)
    assert "__type_a_default__" in load_presets(path)
    assert delete_preset(updated, "__type_a_default__") == {"__default__": changed}

    type_a = {"__type_a_default__": type_a_default_settings()}
    a_path = tmp_path / "presets_tipo_a.json"
    save_type_a_presets(type_a, a_path)
    loaded_a = load_type_a_presets(a_path)
    changed_a = dict(type_a_default_settings(), color_preservation=71)
    updated_a = update_type_a_preset(loaded_a, "__type_a_default__", changed_a)
    assert updated_a["__type_a_default__"] == changed_a
    assert delete_type_a_preset(updated_a, "__type_a_default__") == {}


def test_corrupt_or_invalid_preset_file_is_not_overwritten(tmp_path):
    path = tmp_path / "presets.json"
    path.write_text("{not-json", encoding="utf-8")
    original = path.read_bytes()
    with pytest.raises(PresetError): load_presets(path)
    assert path.read_bytes() == original

    path.write_text('{"version":1,"version":1,"presets":{}}', encoding="utf-8")
    with pytest.raises(PresetError): load_presets(path)

    invalid = {"version": 1, "presets": {"Broken": {"variations": []}}}
    path.write_text(json.dumps(invalid), encoding="utf-8")
    original = path.read_bytes()
    with pytest.raises(PresetError): load_presets(path)
    assert path.read_bytes() == original


def test_config_path_respects_xdg_without_touching_real_user(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "custom-config"))
    assert config_file_path() == tmp_path / "custom-config" / "BatchFX" / "presets.json"
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative-config")
    assert config_file_path().name == "presets.json"
    assert config_file_path().parent == __import__("pathlib").Path.home() / ".config" / "BatchFX"


def test_atomic_save_failure_preserves_existing_presets(tmp_path, monkeypatch):
    import batchfx.presets as preset_module
    path = tmp_path / "BatchFX" / "presets.json"
    original = {"Seguro": default_settings()}
    save_presets(original, path)
    original_bytes = path.read_bytes()
    changed = default_settings()
    changed["variations"][0]["shadow"]["opacity"] = 13
    monkeypatch.setattr(preset_module.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("sem permissão")))
    with pytest.raises(PresetError): save_presets({"Seguro": changed}, path)
    assert path.read_bytes() == original_bytes
    assert list(path.parent.iterdir()) == [path]


def test_type_a_presets_are_separate_persistent_and_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    path = type_a_config_file_path()
    motion_path = config_file_path()
    assert path.name == "presets_tipo_a.json"
    assert motion_path.name == "presets.json" and motion_path != path
    motion_data = {"version": 1, "presets": {"untouched": "sentinel"}}
    motion_path.parent.mkdir(parents=True)
    motion_path.write_text(json.dumps(motion_data), encoding="utf-8")

    settings = type_a_default_settings()
    settings.update(radius=7.5, opacity=42, color_preservation=68, mode="translucida")
    presets = add_type_a_preset({}, "Foto produto", settings)
    save_type_a_presets(presets, path)
    assert load_type_a_presets(path) == presets
    changed = dict(settings, color_preservation=25)
    updated = update_type_a_preset(presets, "Foto produto", changed)
    assert presets["Foto produto"]["color_preservation"] == 68
    save_type_a_presets(updated, path)
    assert load_type_a_presets(path)["Foto produto"]["color_preservation"] == 25
    assert delete_type_a_preset(updated, "Foto produto") == {}
    assert json.loads(motion_path.read_text(encoding="utf-8")) == motion_data


def test_type_a_presets_reject_invalid_settings_and_preserve_corrupt_file(tmp_path):
    defaults = type_a_default_settings()
    for changes in ({"radius": -1}, {"opacity": 101}, {"color_preservation": 101},
                    {"mode": "motion"}, {"color_preservation": True}):
        with pytest.raises(PresetError):
            validate_type_a_settings(dict(defaults, **changes))
    with pytest.raises(PresetError): add_type_a_preset({"Studio": defaults}, "studio", defaults)
    with pytest.raises(PresetError): delete_type_a_preset({}, "Padrão BatchFX")

    path = tmp_path / "presets_tipo_a.json"
    path.write_text('{"version":1,"presets":{"Bad":{"radius":2,"opacity":25}}}', encoding="utf-8")
    original = path.read_bytes()
    with pytest.raises(PresetError): load_type_a_presets(path)
    assert path.read_bytes() == original


def test_type_a_preset_atomic_write_failure_keeps_previous_file(tmp_path, monkeypatch):
    import batchfx.presets_a as type_a_module
    path = tmp_path / "presets_tipo_a.json"
    initial = {"Seguro": type_a_default_settings()}
    save_type_a_presets(initial, path)
    original = path.read_bytes()
    changed = {"Seguro": dict(type_a_default_settings(), color_preservation=75)}
    monkeypatch.setattr(type_a_module.os, "replace",
                        lambda *_: (_ for _ in ()).throw(OSError("sem permissão")))
    with pytest.raises(PresetError): save_type_a_presets(changed, path)
    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]
