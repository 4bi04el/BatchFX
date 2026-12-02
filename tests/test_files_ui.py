import hashlib
import ast
import errno
import multiprocessing
from collections import Counter
from pathlib import Path

import pytest
import numpy as np
from PIL import Image

from batchfx.files import (
    ExportError, PNGSaveError, export_variants, load_image, save_png, unique_path,
)


def _concurrent_png_writer(target, barrier, result_queue, color):
    from PIL import Image
    from batchfx.files import save_png
    try:
        barrier.wait(timeout=20)
        result_queue.put(("ok", str(save_png(Image.new("RGBA", (3, 2), color), target))))
    except Exception as exc:
        result_queue.put(("error", repr(exc)))


def test_image_page_has_no_accidental_method_redefinitions():
    from pathlib import Path
    tree = ast.parse(Path("batchfx/ui.py").read_text(encoding="utf-8"))
    image_page = next(node for node in tree.body
                      if isinstance(node, ast.ClassDef) and node.name == "ImagePage")
    methods = Counter(node.name for node in image_page.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
    expected = {
        "shadow_settings", "_set_shadow_controls", "choose_shadow_color", "restore_shadow_defaults",
        "copy_shadow_settings", "current_preset_settings", "_load_preset_store", "_sync_preset_controls",
        "apply_selected_preset", "apply_settings", "_persist_presets", "_refresh_preset_combo",
        "save_preset_as", "update_selected_preset", "delete_selected_preset", "refresh_motion_previews",
    }
    assert {name: methods[name] for name in expected if methods[name] != 1} == {}
    assert all(count == 1 for count in methods.values())


def test_shadow_color_picker_updates_independent_slots_and_cancel_preserves(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-color-picker"))
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QColorDialog
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from PySide6.QtTest import QTest
    from batchfx.ui import ImagePage

    app = QApplication.instance() or QApplication([])
    page = ImagePage("b", QThreadPool.globalInstance())
    responses = iter((QColor("#12AB34"), QColor(), QColor("#ABCDEF")))
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args: next(responses))
    from PIL import Image
    pixels = np.zeros((24, 32, 4), dtype=np.uint8)
    pixels[10:14, 14:18] = (240, 120, 40, 255)
    page.source = Image.fromarray(pixels)
    page.start_motion(0); page.start_motion(1)

    def wait_ready():
        for _ in range(300):
            app.processEvents(); QTest.qWait(10)
            if page.all_btn.isEnabled(): return
        assert page.all_btn.isEnabled()

    wait_ready()
    tokens = page.motion_tokens[:]
    original = [page.shadow_settings(0)["color"], page.shadow_settings(1)["color"]]
    before = [np.asarray(result).copy() for result in page.motion_results]
    page.choose_shadow_color(0)
    assert page.shadow_settings(0)["color"] == "#12AB34"
    assert page.shadow_settings(1)["color"] == original[1]
    assert page.motion_tokens[0] == tokens[0] + 1 and page.motion_results[0] is None
    assert page.motion_results[1] is not None and page.motion_timers[0].isActive()
    wait_ready()
    after_first = [np.asarray(result).copy() for result in page.motion_results]
    assert not np.array_equal(before[0], after_first[0])
    assert np.array_equal(before[1], after_first[1])
    tokens[1] = page.motion_tokens[1]
    page.choose_shadow_color(1)
    assert page.shadow_settings(1)["color"] == original[1]
    assert page.motion_tokens[1] == tokens[1] and page.motion_results[1] is not None
    page.choose_shadow_color(1)
    assert page.shadow_settings(1)["color"] == "#ABCDEF"
    assert page.motion_tokens[1] == tokens[1] + 1 and page.motion_results[1] is None
    assert page.motion_timers[1].isActive()
    wait_ready()
    after_second = [np.asarray(result).copy() for result in page.motion_results]
    assert np.array_equal(after_first[0], after_second[0])
    assert not np.array_equal(after_first[1], after_second[1])
    assert page.shadow_settings(0)["opacity"] == 60
    assert page.shadow_settings(0)["offset_x"] == -3
    assert page.shadow_settings(0)["offset_y"] == 10
    assert page.shadow_settings(0)["blur"] == 4
    page.close(); page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); app.processEvents()


def test_legacy_reserved_presets_have_distinct_combo_identity_and_can_be_managed(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-legacy-presets"))
    from batchfx.presets import save_presets, default_settings, load_presets
    from batchfx.presets_a import save_type_a_presets, type_a_default_settings, load_type_a_presets
    from batchfx.ui import ImagePage
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.presets import config_file_path
    from batchfx.presets_a import type_a_config_file_path

    app = QApplication.instance() or QApplication([])
    motion = default_settings()
    motion["variations"][0]["motion_distance"] = 20
    motion["variations"][1]["motion_distance"] = 45
    save_presets({"__default__": motion}, config_file_path())
    a_settings = dict(type_a_default_settings(), color_preservation=83)
    save_type_a_presets({"__type_a_default__": a_settings}, type_a_config_file_path())
    page = ImagePage("b", QThreadPool.globalInstance())
    legacy_id = page.preset_combo.findData("__default__")
    internal_id = next(i for i in range(page.preset_combo.count())
                       if page.preset_combo.itemData(i) == ("default",))
    assert legacy_id >= 0 and internal_id >= 0 and legacy_id != internal_id
    page.preset_combo.setCurrentIndex(legacy_id)
    assert page.motion_distance(0) == 20 and page.motion_distance(1) == 45
    assert page.update_preset_btn.isEnabled() and page.delete_preset_btn.isEnabled()
    page.motion_selectors[0].setCurrentIndex(page.motion_selectors[0].findData(25))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    page.update_selected_preset()
    assert load_presets(config_file_path())["__default__"]["variations"][0]["motion_distance"] == 25
    page.delete_selected_preset()
    assert load_presets(config_file_path()) == {}

    page_a = ImagePage("a", QThreadPool.globalInstance())
    a_legacy_id = page_a.a_preset_combo.findData("__type_a_default__")
    assert a_legacy_id >= 0
    page_a.a_preset_combo.setCurrentIndex(a_legacy_id)
    assert page_a.color_preservation.value() == 83
    assert page_a.a_update_preset_btn.isEnabled() and page_a.a_delete_preset_btn.isEnabled()
    page_a.color_preservation.setValue(67)
    page_a.update_selected_type_a_preset()
    assert load_type_a_presets(type_a_config_file_path())["__type_a_default__"]["color_preservation"] == 67
    page_a.delete_selected_type_a_preset()
    assert load_type_a_presets(type_a_config_file_path()) == {}
    page.close(); page_a.close()
    page.deleteLater(); page_a.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); app.processEvents()


def test_obsolete_and_invalid_worker_failures_are_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-stale-failures"))
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.ui import ImagePage

    app = QApplication.instance() or QApplication([])
    page = ImagePage("b", QThreadPool.globalInstance())
    dialogs = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: dialogs.append(args))
    page.alignment_token = 9
    page.motion_tokens = [12, 14]
    preserved = [object(), object()]
    page.motion_results = preserved[:]
    page.failed(8, None, "align", "obsoleto")
    page.failed(11, 0, "motion", "obsoleto")
    page.failed(13, 1, "shadow", "obsoleto")
    for invalid_slot in (None, -1, 2, True):
        page.failed(12, invalid_slot, "motion", "slot inválido")
    page.processed(8, {"slot": None, "kind": "align", "results": {"aligned": [], "bounds": (0, 0, 0, 0)}})
    assert dialogs == []
    assert page.motion_results == preserved
    assert page.all_btn.isEnabled() is False

    page.failed(9, None, "align", "falha atual de alinhamento")
    page.failed(12, 0, "motion", "falha atual de movimento")
    assert len(dialogs) == 2
    assert page.motion_views[0].text() == "Falha no processamento"
    page.close(); page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); app.processEvents()


def test_obsolete_type_a_worker_failure_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-stale-a"))
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.ui import ImagePage

    app = QApplication.instance() or QApplication([])
    page = ImagePage("a", QThreadPool.globalInstance())
    page.token = 7
    dialogs = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: dialogs.append(args))
    page.failed(6, None, "a", "falha antiga")
    assert dialogs == []
    page.failed(7, None, "a", "falha atual")
    assert len(dialogs) == 1
    page.close(); page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); app.processEvents()


def test_load_formats_and_invalid(tmp_path):
    for ext in ("png", "jpg", "jpeg", "webp"):
        path = tmp_path / f"img.{ext}"
        Image.new("RGB", (5, 4), "red").save(path)
        loaded = load_image(path)
        assert loaded.mode == "RGBA" and loaded.size == (5, 4)
    bad = tmp_path / "bad.png"; bad.write_bytes(b"not an image")
    with pytest.raises(ValueError): load_image(bad)
    with pytest.raises(FileNotFoundError): load_image(tmp_path / "missing.png")
    with pytest.raises(ValueError): load_image(tmp_path / "whatever.gif")


def test_unique_exports_and_source_hash_unchanged(tmp_path):
    source = tmp_path / "foto.png"; Image.new("RGBA", (2, 2), (1, 2, 3, 4)).save(source)
    before = hashlib.sha256(source.read_bytes()).digest()
    target = tmp_path / "out"; target.mkdir()
    Image.new("RGBA", (1, 1)).save(target / "foto_a.png")
    assert unique_path(target / "foto_a.png").name == "foto_a_1.png"
    result = export_variants(source, target, {"a": Image.new("RGB", (2, 2)), "b": Image.new("RGBA", (2, 2))})
    assert [p.name for p in result] == ["foto_a_1.png", "foto_b.png"]
    assert all(Image.open(p).mode == "RGBA" for p in result)
    assert hashlib.sha256(source.read_bytes()).digest() == before


def test_exclusive_png_reservation_handles_existing_files_and_suffixes(tmp_path):
    target = tmp_path / "produto_motion_15.png"
    target.write_bytes(b"existing bytes must remain intact")
    existing_hash = hashlib.sha256(target.read_bytes()).digest()
    image = Image.new("RGBA", (4, 3), (12, 34, 56, 78))
    first = save_png(image, target)
    second = save_png(image, target)
    third = save_png(image, target)
    assert [first.name, second.name, third.name] == [
        "produto_motion_15_1.png", "produto_motion_15_2.png", "produto_motion_15_3.png"]
    assert hashlib.sha256(target.read_bytes()).digest() == existing_hash
    for path in (first, second, third):
        with Image.open(path) as exported:
            exported.load()
            assert exported.mode == "RGBA" and exported.size == (4, 3)


def test_png_exports_from_separate_processes_reserve_distinct_names(tmp_path):
    context = multiprocessing.get_context("spawn")
    target = tmp_path / "concorrente.png"
    target.write_bytes(b"preexisting destination")
    target_hash = hashlib.sha256(target.read_bytes()).digest()
    count = 6
    barrier, result_queue = context.Barrier(count), context.Queue()
    colors = [(i * 30, i * 20, i * 10, 255) for i in range(count)]
    workers = [context.Process(target=_concurrent_png_writer,
                              args=(str(target), barrier, result_queue, color))
               for color in colors]
    for worker in workers: worker.start()
    results = [result_queue.get(timeout=25) for _ in workers]
    for worker in workers:
        worker.join(timeout=25)
        if worker.is_alive(): worker.terminate(); worker.join()
    assert all(worker.exitcode == 0 for worker in workers)
    assert all(result[0] == "ok" for result in results), results
    paths = [Path(result[1]) for result in results]
    assert len(set(paths)) == count
    assert {p.name for p in paths} == {"concorrente_" + str(i) + ".png" for i in range(1, count + 1)}
    assert hashlib.sha256(target.read_bytes()).digest() == target_hash
    for path in paths:
        with Image.open(path) as exported:
            exported.load()
            assert exported.size == (3, 2) and exported.mode == "RGBA"


def test_failed_png_encoder_removes_only_its_incomplete_reservation(tmp_path, monkeypatch):
    import batchfx.files as files_module
    target = tmp_path / "broken.png"
    unrelated = tmp_path / "other.png"
    unrelated.write_bytes(b"unrelated output")
    original_save = Image.Image.save

    def write_partial_then_fail(image, fp, *args, **kwargs):
        fp.write(b"partial PNG")
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Image.Image, "save", write_partial_then_fail)
    with pytest.raises(PNGSaveError) as error:
        files_module.save_png(Image.new("RGBA", (2, 2)), target)
    assert isinstance(error.value.cause, OSError)
    assert error.value.cause.errno == errno.ENOSPC
    assert error.value.incomplete_removed is True
    assert not target.exists()
    assert unrelated.read_bytes() == b"unrelated output"
    monkeypatch.setattr(Image.Image, "save", original_save)


def test_failed_cleanup_is_reported_and_leaves_reserved_file_visible(tmp_path, monkeypatch):
    from pathlib import Path
    import batchfx.files as files_module
    target = tmp_path / "uncleaned.png"

    def partial_failure(_image, fp, **_kwargs):
        fp.write(b"partial")
        raise OSError(errno.ENOSPC, "No space left on device")

    def denied_unlink(_path, *args, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Image.Image, "save", partial_failure)
    monkeypatch.setattr(Path, "unlink", denied_unlink)
    with pytest.raises(PNGSaveError) as error:
        files_module.save_png(Image.new("RGBA", (1, 1)), target)
    assert not error.value.incomplete_removed
    assert target.read_bytes() == b"partial"


def test_permission_failure_during_reservation_is_reported_without_cleanup(tmp_path, monkeypatch):
    from pathlib import Path
    import batchfx.files as files_module
    target = tmp_path / "denied.png"

    def denied_open(_path, *_args, **_kwargs):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Path, "open", denied_open)
    with pytest.raises(PNGSaveError) as error:
        files_module.save_png(Image.new("RGBA", (1, 1)), target)
    assert isinstance(error.value.cause, PermissionError)
    assert error.value.incomplete_removed is True
    assert not target.exists()


def test_load_image_opens_only_authorized_decoders_and_checks_both_opens(tmp_path, monkeypatch):
    import batchfx.files as files_module
    image_path = tmp_path / "safe.PNG"
    Image.new("RGB", (5, 4), (30, 60, 90)).save(image_path)
    calls = []
    real_open = files_module.Image.open

    def checked_open(fp, *args, **kwargs):
        calls.append(kwargs.get("formats"))
        return real_open(fp, *args, **kwargs)

    monkeypatch.setattr(files_module.Image, "open", checked_open)
    loaded = files_module.load_image(image_path)
    assert loaded.mode == "RGBA" and loaded.size == (5, 4)
    assert calls == [files_module.PIL_FORMATS, files_module.PIL_FORMATS]


@pytest.mark.parametrize("extension,format_name", [
    (".png", "PNG"), (".jpg", "JPEG"), (".jpeg", "JPEG"), (".webp", "WEBP")])
def test_load_image_rejects_mismatched_content_and_extension(tmp_path, extension, format_name):
    other_format = {"PNG": "JPEG", "JPEG": "PNG", "WEBP": "PNG"}[format_name]
    path = tmp_path / f"mismatch{extension}"
    Image.new("RGB", (3, 2), "red").save(path, format=other_format)
    with pytest.raises(ValueError, match="extensão.*formato real"):
        load_image(path)


@pytest.mark.parametrize("extension,format_name", [
    (".PNG", "PNG"), (".JPG", "JPEG"), (".JPEG", "JPEG"), (".WEBP", "WEBP")])
def test_load_image_accepts_authorized_uppercase_extensions(tmp_path, extension, format_name):
    path = tmp_path / f"upper{extension}"
    Image.new("RGB", (4, 3), (2, 4, 6)).save(path, format=format_name)
    assert load_image(path).mode == "RGBA"


def test_load_image_preserves_existing_exif_orientation_behavior(tmp_path):
    path = tmp_path / "oriented.jpg"
    exif = Image.Exif(); exif[274] = 6
    Image.new("RGB", (7, 4), (40, 80, 120)).save(path, format="JPEG", exif=exif)
    loaded = load_image(path)
    assert loaded.mode == "RGBA" and loaded.size == (4, 7)


@pytest.mark.parametrize("format_name,extension", [("GIF", ".png"), ("TIFF", ".jpg"),
                                                     ("JPEG2000", ".png")])
def test_load_image_rejects_unsupported_decoders_renamed_to_allowed_extensions(
        tmp_path, format_name, extension):
    path = tmp_path / f"renamed{extension}"
    try:
        Image.new("RGB", (4, 3), "blue").save(path, format=format_name)
    except (KeyError, OSError, ValueError) as exc:
        pytest.skip(f"Codec {format_name} não disponível para fixture: {exc}")
    with pytest.raises(ValueError):
        load_image(path)


def test_load_image_rejects_animated_webp_and_apng_and_invalid_files(tmp_path):
    frames = [Image.new("RGBA", (4, 3), color) for color in ("red", "blue")]
    for name, image_format in (("animated.webp", "WEBP"), ("animated.png", "PNG")):
        path = tmp_path / name
        try:
            frames[0].save(path, format=image_format, save_all=True,
                           append_images=frames[1:], duration=20, loop=0)
        except (KeyError, OSError, ValueError) as exc:
            pytest.skip(f"Codec animado {image_format} não disponível: {exc}")
        with pytest.raises(ValueError, match="animadas"):
            load_image(path)
    empty = tmp_path / "empty.png"; empty.write_bytes(b"")
    truncated = tmp_path / "truncated.png"
    Image.new("RGBA", (10, 10), "red").save(truncated, format="PNG")
    truncated.write_bytes(truncated.read_bytes()[:-12])
    for path in (empty, truncated):
        with pytest.raises(ValueError): load_image(path)


@pytest.mark.parametrize("kind,first_suffix,second_suffix", [
    ("a", "lum_branca", "lum_preta"),
    ("b", "motion_10", "motion_15"),
])
@pytest.mark.parametrize("fail_at", [1, 2])
def test_ui_reports_partial_exports_and_retry_safely(
        tmp_path, monkeypatch, kind, first_suffix, second_suffix, fail_at):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / f"xdg-export-{kind}-{fail_at}"))
    import batchfx.files as files_module
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.ui import ImagePage

    app = QApplication.instance() or QApplication([])
    source = tmp_path / f"source-{kind}-{fail_at}.png"
    Image.new("RGBA", (2, 2), (5, 6, 7, 255)).save(source)
    source_hash = hashlib.sha256(source.read_bytes()).digest()
    out = tmp_path / f"out-{kind}-{fail_at}"
    page = ImagePage(kind, QThreadPool.globalInstance())
    page.source_path, page.output_dir = source, out
    first_image = Image.new("RGBA", (3, 2), (20, 30, 40, 128))
    second_image = Image.new("RGBA", (3, 2), (50, 60, 70, 128))
    if kind == "a":
        page.results = {"lum_branca": first_image, "lum_preta": second_image}
    else:
        page.motion_results = [first_image, second_image]
        page.all_btn.setEnabled(True)

    real_save = files_module.save_png
    writes = []

    def fail_selected_write(image, path):
        writes.append(Path(path).name)
        if len(writes) == fail_at:
            raise PNGSaveError(Path(path), OSError(errno.ENOSPC, "No space left on device"), True)
        return real_save(image, path)

    dialogs = {"information": [], "warning": [], "critical": []}
    monkeypatch.setattr(files_module, "save_png", fail_selected_write)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: dialogs["information"].append(a))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: dialogs["warning"].append(a))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: dialogs["critical"].append(a))
    page.export_all()

    expected_first = out / f"{source.stem}_{first_suffix}.png"
    expected_second = out / f"{source.stem}_{second_suffix}.png"
    if fail_at == 1:
        assert not expected_first.exists() and not expected_second.exists()
        assert len(dialogs["critical"]) == 1 and not dialogs["warning"]
        message = dialogs["critical"][0][2]
        assert "Nenhum arquivo foi exportado" in message
    else:
        assert expected_first.is_file() and not expected_second.exists()
        assert len(dialogs["warning"]) == 1 and not dialogs["critical"]
        message = dialogs["warning"][0][2]
        assert "Exportação parcialmente concluída" in message
        assert expected_first.name in message
        assert expected_second.name in message
        assert "Os arquivos concluídos foram preservados" in message
        with Image.open(expected_first) as saved:
            saved.load()
            assert saved.mode == "RGBA"
    assert "No space left on device" in message
    assert hashlib.sha256(source.read_bytes()).digest() == source_hash
    completed_hash = hashlib.sha256(expected_first.read_bytes()).digest() if fail_at == 2 else None

    monkeypatch.setattr(files_module, "save_png", real_save)
    page.export_all()
    assert dialogs["information"]
    assert expected_second.is_file()
    if fail_at == 1:
        assert expected_first.is_file()
    else:
        assert hashlib.sha256(expected_first.read_bytes()).digest() == completed_hash
        retry_first = out / f"{source.stem}_{first_suffix}_1.png"
        with Image.open(retry_first) as saved:
            saved.load()
            assert saved.getpixel((0, 0)) == first_image.getpixel((0, 0))
    page.close(); page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete); app.processEvents()


def test_ui_offscreen_tabs_and_preview_tiles(monkeypatch, tmp_path):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    from PySide6.QtWidgets import QApplication, QTabWidget
    from batchfx.ui import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    tabs = w.findChild(QTabWidget)
    assert tabs.count() == 2
    type_a, type_b = tabs.widget(0), tabs.widget(1)
    assert len(type_a.tiles) == 8
    assert type_b.tiles == [] and type_b.grid_group is None
    assert type_b.one_btn is None
    assert len(type_b.motion_selectors) == 2
    assert [type_b.motion_distance(i) for i in (0, 1)] == [10, 15]
    assert [type_b.motion_selectors[i].count() for i in (0, 1)] == [9, 9]
    w.close(); app.processEvents()


def test_ui_load_parameter_selection_and_preview_update(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-type-a"))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    from batchfx.ui import ImagePage
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    app = QApplication.instance() or QApplication([])
    import batchfx.ui as ui_module
    calls = []
    real_prepare = ui_module.prepare_type_a
    def counted_prepare(image, radius):
        calls.append(radius)
        return real_prepare(image, radius)
    monkeypatch.setattr(ui_module, "prepare_type_a", counted_prepare)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)
    path = tmp_path / "source.png"
    Image.new("RGBA", (1200, 800), (240, 240, 240, 255)).save(path)
    page = ImagePage("a", QThreadPool.globalInstance())
    page.resize(1000, 720); page.show(); app.processEvents()
    page.load_path(str(path))
    for _ in range(200):
        app.processEvents(); QTest.qWait(10)
        if len(page.results) == 3: break
    assert len(page.results) == 3
    assert page.variant.count() == 3
    assert [page.variant.itemData(i) for i in range(3)] == [
        "lum_branca", "lum_preta", "translucida"]
    assert page.color_preservation.value() == 0
    assert page.color_preservation_label.text() == "0%"
    assert (page.color_preservation.minimum(), page.color_preservation.maximum(),
            page.color_preservation.singleStep()) == (0, 100, 1)
    assert page.all_btn.text() == "Exportar as duas máscaras"
    assert all(not tile.pixmap().isNull() for tile, _ in page.tiles)
    assert not page.checker_view.pixmap().isNull()
    stale_token = page.token
    watched = [page.drop_label, page.original_box, page.output_box, page.grid_group]
    geometry = lambda: [(w.x(), w.y(), w.width(), w.height()) for w in watched]
    stable_geometry = geometry()
    page.variant.setCurrentIndex(1); app.processEvents()
    assert page.selected_key == "lum_preta"
    page.radius.setValue(4); page.radius.setValue(5)
    for _ in range(100):
        app.processEvents(); QTest.qWait(10)
        if len(calls) >= 2: break
    assert geometry() == stable_geometry
    page.opacity.setValue(30); page.opacity.setValue(35); page.opacity.setValue(40)
    expected = int(round((1 - (240 / 255)) * 0.4 * 255))
    for _ in range(300):
        app.processEvents(); QTest.qWait(10)
        if len(page.results) == 3 and page.results["lum_preta"].getpixel((3, 3))[3] == expected: break
    assert len(page.results) == 3
    assert page.results["lum_preta"].getpixel((3, 3))[3] == expected
    assert calls == [2.5, 5.0]  # rapid radius changes debounce; sliders reuse channels
    page.color_preservation.setValue(50)
    for _ in range(100):
        app.processEvents(); QTest.qWait(10)
        if page.results and page.results["lum_branca"].getpixel((3, 3))[0] == 248: break
    assert page.results["lum_branca"].getpixel((3, 3))[0] == 248
    assert calls == [2.5, 5.0]
    assert geometry() == stable_geometry
    page.processed(stale_token, {"slot": None, "results": {
        "source_id": id(page.source), "radius": 5.0, "prepared": page.a_prepared,
        "results": {key: Image.new("RGBA", (1, 1))
                    for key in ("lum_branca", "lum_preta", "translucida")},
    }})
    assert page.results["lum_preta"].size == (1200, 800)  # stale work was ignored
    page.output_dir = tmp_path
    page.export_all()
    exported = [tmp_path / "source_lum_branca.png", tmp_path / "source_lum_preta.png"]
    assert all(p.is_file() for p in exported)
    assert all(Image.open(p).mode == "RGBA" and Image.open(p).size == (1200, 800) for p in exported)
    page.export_one()
    assert (tmp_path / "source_lum_preta_1.png").is_file()
    page.resize(1100, 740); app.processEvents()
    assert page.width() == 1100 and page.drop_label.height() == 48
    page.pool.waitForDone()
    app.processEvents()
    page.close()
    page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_type_a_color_preservation_reaches_exported_png_and_translucent_mode(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-export-a"))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.ui import ImagePage
    from batchfx.processing import luminance_masks

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "fotografia.png"
    Image.new("RGBA", (12, 8), (255, 0, 0, 255)).save(path)
    source_hash = hashlib.sha256(path.read_bytes()).digest()
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)
    page = ImagePage("a", QThreadPool.globalInstance())
    page.radius.setValue(0)
    page.resize(1000, 720); page.show(); app.processEvents()
    page.load_path(str(path))

    def wait_result():
        for _ in range(200):
            app.processEvents(); QTest.qWait(10)
            if len(page.results) == 3 and not page.process_timer.isActive(): return
        assert len(page.results) == 3

    wait_result()
    old_white, _ = luminance_masks(page.source, radius=0, opacity=25)
    assert np.array_equal(np.asarray(page.results["lum_branca"]), np.asarray(old_white))
    preview_key = page.tiles[0][0].pixmap().cacheKey()
    for preservation, expected_rgb in ((0, (255, 255, 255)),
                                       (50, (255, 128, 128)),
                                       (100, (255, 0, 0))):
        page.color_preservation.setValue(preservation)
        wait_result()
        result = page.results["lum_branca"]
        if preservation == 50:
            assert page.tiles[0][0].pixmap().cacheKey() != preview_key
        assert result.getpixel((0, 0))[:3] == expected_rgb
        page.output_dir = tmp_path / f"out-{preservation}"
        page.export_one()
        with Image.open(page.output_dir / "fotografia_lum_branca.png") as exported:
            assert exported.mode == "RGBA" and exported.size == (12, 8)
            assert exported.getpixel((0, 0)) == result.getpixel((0, 0))
            if preservation == 0:
                assert np.array_equal(np.asarray(exported), np.asarray(old_white))

    page.variant.setCurrentIndex(2)
    assert page.selected_key == "translucida"
    page.color_preservation.setValue(0); wait_result()
    gray_path = tmp_path / "out-gray"
    page.output_dir = gray_path
    page.export_one()
    with Image.open(gray_path / "fotografia_translucida.png") as gray:
        assert gray.mode == "RGBA" and gray.getpixel((0, 0)) == (54, 54, 54, 64)
    page.color_preservation.setValue(100); wait_result()
    page.output_dir = tmp_path / "out-color"
    page.export_one()
    with Image.open(page.output_dir / "fotografia_translucida.png") as color:
        assert color.getpixel((0, 0)) == (255, 0, 0, 64)
        assert color.getpixel((0, 0))[3] < 255
    page.output_dir = tmp_path / "out-pair"
    page.export_all()
    assert (page.output_dir / "fotografia_lum_branca.png").is_file()
    assert (page.output_dir / "fotografia_lum_preta.png").is_file()
    assert not (page.output_dir / "fotografia_translucida.png").exists()
    assert hashlib.sha256(path.read_bytes()).digest() == source_hash
    page.pool.waitForDone()
    app.processEvents()
    page.close()
    page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_type_a_preset_controls_persist_separately_and_apply_all_parameters(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-a-presets"))
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from batchfx.ui import ImagePage
    from batchfx.presets import default_settings, save_presets, config_file_path
    from batchfx.presets_a import type_a_config_file_path, load_type_a_presets

    app = QApplication.instance() or QApplication([])
    motion_before = {"Produto": default_settings()}
    save_presets(motion_before, config_file_path())
    motion_bytes = config_file_path().read_bytes()
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Foto colorida", True))
    page = ImagePage("a", QThreadPool.globalInstance())
    settings = {"radius": 6.5, "opacity": 48, "color_preservation": 73, "mode": "translucida"}
    page.apply_type_a_settings(settings)
    page.save_type_a_preset_as()
    assert load_type_a_presets(type_a_config_file_path())["Foto colorida"] == settings
    assert config_file_path().read_bytes() == motion_bytes

    page.restore_type_a_defaults()
    assert page.current_type_a_settings() == {
        "radius": 2.5, "opacity": 25, "color_preservation": 0, "mode": "lum_branca"}
    page.a_preset_combo.setCurrentIndex(page.a_preset_combo.findData("Foto colorida"))
    assert page.current_type_a_settings() == settings
    page.radius.setValue(9)
    assert load_type_a_presets(type_a_config_file_path())["Foto colorida"] == settings
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    page.delete_selected_type_a_preset()
    assert load_type_a_presets(type_a_config_file_path()) == {}
    assert page.current_type_a_settings() == {
        "radius": 2.5, "opacity": 25, "color_preservation": 0, "mode": "lum_branca"}
    assert config_file_path().read_bytes() == motion_bytes
    page.close()
    page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_type_b_two_independent_motion_previews_and_export(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QThreadPool
    from batchfx.ui import ImagePage
    import batchfx.ui as ui_module

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "elemento.png"
    pixels = np.zeros((80, 100, 4), dtype=np.uint8)
    pixels[:, :, 3] = 0
    pixels[38:42, 45:55] = (230, 40, 90, 255)
    Image.fromarray(pixels).save(path)
    calls = []
    import batchfx.processing as processing_module
    real_blur = processing_module.motion_blur
    def counted_blur(image, distance, angle=0):
        calls.append(distance)
        return real_blur(image, distance, angle)
    monkeypatch.setattr(processing_module, "motion_blur", counted_blur)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)
    page = ImagePage("b", QThreadPool.globalInstance())
    page.resize(1200, 720); page.show(); app.processEvents()
    page.load_path(str(path))

    def wait_ready():
        for _ in range(150):
            app.processEvents(); QTest.qWait(10)
            if page.all_btn.isEnabled(): return
        assert page.all_btn.isEnabled()

    wait_ready()
    assert sorted(calls) == [10, 15]
    assert len([page.original_view, *page.motion_views]) == 3
    assert all(not view.pixmap().isNull() for view in [page.original_view, *page.motion_views])
    assert all(view.checker for view in [page.original_view, *page.motion_views])
    assert len(page.motion_tiles) == 8
    assert all(not tile.pixmap().isNull() for tile, _ in page.motion_tiles)
    assert page.checker_view is None
    preview_widths = [view.width() for view in [page.original_view, *page.motion_views]]
    preview_heights = [view.height() for view in [page.original_view, *page.motion_views]]
    assert max(preview_widths) - min(preview_widths) <= 1
    assert len(set(preview_heights)) == 1
    assert len({(view.pixmap().width(), view.pixmap().height()) for view in [page.original_view, *page.motion_views]}) == 1
    assert page.motion_boxes[0].x() < page.motion_boxes[1].x()
    second_result = page.motion_results[1]

    stale_motion_token = page.motion_tokens[0]
    page.motion_selectors[0].setCurrentIndex(page.motion_selectors[0].findData(20))
    page.motion_selectors[1].setCurrentIndex(page.motion_selectors[1].findData(45))
    wait_ready()
    assert sorted(calls) == [10, 15, 20, 45]
    assert page.motion_results[1] is not second_result
    motion_20 = page.motion_results[0]
    page.processed(stale_motion_token, {"slot": 0, "results": {"motion_20": Image.new("RGBA", (1, 1))}})
    assert page.motion_results[0] is motion_20
    preserved_second = page.motion_results[1]
    page.output_dir = tmp_path
    page.export_all()
    assert (tmp_path / "elemento_motion_20.png").is_file()
    assert (tmp_path / "elemento_motion_45.png").is_file()
    assert not (tmp_path / "elemento_motion_10.png").exists()
    assert not (tmp_path / "elemento_motion_15.png").exists()
    for slot, distance in enumerate((20, 45)):
        with Image.open(tmp_path / f"elemento_motion_{distance}.png") as exported_image:
            assert np.array_equal(np.asarray(exported_image), np.asarray(page.motion_results[slot]))

    page.motion_selectors[0].setCurrentIndex(page.motion_selectors[0].findData(25))
    wait_ready()
    assert sorted(calls) == [10, 15, 20, 25, 45]
    assert np.array_equal(np.asarray(page.motion_results[1]), np.asarray(preserved_second))
    assert not np.array_equal(np.asarray(page.motion_results[0]), np.asarray(page.motion_results[1]))
    assert page.motion_distance(0) == 25 and page.motion_distance(1) == 45

    page.motion_selectors[1].setCurrentIndex(page.motion_selectors[1].findData(25))
    app.processEvents()
    assert page.duplicate_notice.isVisible() and not page.all_btn.isEnabled()
    page.resize(1210, 730); app.processEvents()
    assert page.duplicate_notice.text() == "Escolha intensidades diferentes para exportar."
    exports_before_duplicate = sorted(p.name for p in tmp_path.glob("elemento_motion_*.png"))
    page.export_all()
    assert sorted(p.name for p in tmp_path.glob("elemento_motion_*.png")) == exports_before_duplicate

    page.motion_selectors[1].setCurrentIndex(page.motion_selectors[1].findData(50))
    wait_ready()
    assert sorted(calls) == [10, 15, 20, 25, 45, 50]
    assert page.all_btn.isEnabled()
    original_hash = hashlib.sha256(path.read_bytes()).digest()
    page.export_all()
    out_25, out_50 = tmp_path / "elemento_motion_25.png", tmp_path / "elemento_motion_50.png"
    assert out_25.is_file() and out_50.is_file()
    assert not (tmp_path / "elemento_motion_10.png").exists()
    assert not (tmp_path / "elemento_motion_15.png").exists()
    for output in (out_25, out_50):
        with Image.open(output) as im:
            assert im.mode == "RGBA" and im.size == (100, 80)
            alpha = np.asarray(im)[:, :, 3]
            assert np.any(alpha == 0) and np.any(alpha > 0)
    assert hashlib.sha256(path.read_bytes()).digest() == original_hash
    page.close()


def test_type_b_expanded_results_are_the_exported_aligned_canvas(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-expanded"))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QThreadPool
    from batchfx.ui import ImagePage

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "borda.png"
    pixels = np.zeros((20, 24, 4), dtype=np.uint8)
    pixels[17:20, 1:4] = (220, 40, 90, 255)
    Image.fromarray(pixels).save(path)
    original_hash = hashlib.sha256(path.read_bytes()).digest()
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)
    page = ImagePage("b", QThreadPool.globalInstance())
    page.resize(1100, 760); page.show(); app.processEvents()
    page.load_path(str(path))
    for _ in range(200):
        app.processEvents(); QTest.qWait(10)
        if page.all_btn.isEnabled(): break
    assert page.all_btn.isEnabled()
    assert page.motion_results[0].size == page.motion_results[1].size
    assert page.motion_results[0].width > 24 and page.motion_results[0].height > 20
    assert page.dimensions_label.text().endswith(
        f"{page.motion_results[0].width} × {page.motion_results[0].height} px")
    page.output_dir = tmp_path
    page.export_all()
    for distance, result in zip((10, 15), page.motion_results):
        with Image.open(tmp_path / f"borda_motion_{distance}.png") as exported:
            assert exported.mode == "RGBA" and exported.size == result.size
            assert np.array_equal(np.asarray(exported), np.asarray(result))
    assert hashlib.sha256(path.read_bytes()).digest() == original_hash
    page.close()


def test_shadow_controls_reuse_motion_results_copy_and_restore(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QThreadPool
    from batchfx.ui import ImagePage
    import batchfx.ui as ui_module

    app = QApplication.instance() or QApplication([])
    image_path = tmp_path / "sombra.png"
    rgba = np.zeros((32, 32, 4), dtype=np.uint8)
    rgba[10:22, 10:22] = (200, 100, 80, 255)
    Image.fromarray(rgba).save(image_path)
    motion_calls, shadow_calls = [], []
    import batchfx.processing as processing_module
    real_motion, real_shadow = processing_module.motion_blur, processing_module.apply_drop_shadow
    def counted_motion(image, distance, angle=0):
        motion_calls.append(distance)
        return real_motion(image, distance, angle)
    def counted_shadow(image, *args, **kwargs):
        shadow_calls.append(kwargs.copy())
        return real_shadow(image, *args, **kwargs)
    monkeypatch.setattr(processing_module, "motion_blur", counted_motion)
    monkeypatch.setattr(processing_module, "apply_drop_shadow", counted_shadow)
    page = ImagePage("b", QThreadPool.globalInstance())
    page.resize(1100, 760); page.show(); app.processEvents()
    page.load_path(str(image_path))

    def wait_ready():
        for _ in range(150):
            app.processEvents(); QTest.qWait(10)
            if page.all_btn.isEnabled(): return
        assert page.all_btn.isEnabled()

    wait_ready()
    assert sorted(motion_calls) == [10, 15]
    source0, source1 = page.motion_sources
    result1 = page.motion_results[1]
    assert page.shadow_settings(0) == page.shadow_settings(1)

    page.shadow_controls[0]["opacity"].setValue(42)
    wait_ready()
    assert sorted(motion_calls) == [10, 15]
    assert page.motion_sources[0][0] is source0[0] and page.motion_sources[1][0] is source1[0]
    assert np.array_equal(np.asarray(page.motion_results[1]), np.asarray(result1))
    assert len(shadow_calls) == 3

    page.shadow_controls[0]["offset_x"].setValue(17)
    wait_ready()
    page.copy_shadow_settings(0, 1)
    wait_ready()
    assert page.shadow_settings(1) == page.shadow_settings(0)
    assert [page.motion_distance(0), page.motion_distance(1)] == [10, 15]
    assert sorted(motion_calls) == [10, 15]

    page.restore_shadow_defaults(0)
    wait_ready()
    assert page.shadow_settings(0) == {
        "enabled": True, "color": "#000000", "opacity": 60,
        "offset_x": -3, "offset_y": 10, "blur": 4.0,
    }
    page.shadow_controls[1]["enabled"].setChecked(False)
    wait_ready()
    expected, _ = processing_module.align_motion_results(
        page.source.size, list(zip(page.motion_raw_results, page.motion_raw_origins)))
    assert np.array_equal(np.asarray(page.motion_results[1]), np.asarray(expected[1]))
    assert sorted(motion_calls) == [10, 15]
    page.preview_selector.setCurrentIndex(1); app.processEvents()
    assert all(not tile.pixmap().isNull() for tile, _ in page.motion_tiles)
    assert all(tile.image is page.motion_results[1] for tile, _ in page.motion_tiles)
    page.preview_selector.setCurrentIndex(0); app.processEvents()
    assert all(tile.image is page.motion_results[0] for tile, _ in page.motion_tiles)
    assert sorted(motion_calls) == [10, 15]
    page.close()


def test_ui_loads_applies_saves_updates_and_deletes_presets(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    config_home = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
    from PySide6.QtCore import QThreadPool
    from batchfx.ui import ImagePage
    from batchfx.presets import default_settings, save_presets, load_presets

    settings = default_settings()
    settings["variations"][0]["motion_distance"] = 20
    settings["variations"][1]["motion_distance"] = 45
    settings["variations"][0]["shadow"].update(color="#2468AC", opacity=37, offset_x=8)
    preset_path = config_home / "BatchFX" / "presets.json"
    save_presets({"Produto": settings}, preset_path)
    app = QApplication.instance() or QApplication([])
    page = ImagePage("b", QThreadPool.globalInstance())
    index = page.preset_combo.findData("Produto")
    assert index > 0
    page.preset_combo.setCurrentIndex(index)
    assert [page.motion_distance(0), page.motion_distance(1)] == [20, 45]
    assert page.shadow_settings(0)["color"] == "#2468AC"
    assert page.shadow_settings(0)["opacity"] == 37
    assert page.shadow_settings(1) == default_settings()["variations"][1]["shadow"]
    assert page.update_preset_btn.isEnabled() and page.delete_preset_btn.isEnabled()

    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Novo", True))
    page.save_preset_as()
    assert "Novo" in load_presets(preset_path)
    page.preset_combo.setCurrentIndex(page.preset_combo.findData("Novo"))
    page.shadow_controls[1]["offset_y"].setValue(-14)
    assert load_presets(preset_path)["Novo"]["variations"][1]["shadow"]["offset_y"] == 10
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    page.update_selected_preset()
    assert load_presets(preset_path)["Novo"]["variations"][1]["shadow"]["offset_y"] == -14
    page.delete_selected_preset()
    assert "Novo" not in load_presets(preset_path)
    assert not page.delete_preset_btn.isEnabled()  # internal default is protected
    page.close()


def test_ui_survives_corrupt_preset_file_without_overwriting(tmp_path, monkeypatch):
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    config_home = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QThreadPool
    from batchfx.ui import ImagePage
    path = config_home / "BatchFX" / "presets.json"
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")
    original = path.read_bytes()
    app = QApplication.instance() or QApplication([])
    page = ImagePage("b", QThreadPool.globalInstance())
    assert page.preset_notice.text().startswith("Presets indisponíveis:")
    assert not page.save_preset_btn.isEnabled()
    assert page.preset_combo.count() == 1
    assert path.read_bytes() == original
    page.close()
