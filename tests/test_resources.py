import hashlib
import sys

import cv2
import pytest
from PIL import Image

from batchfx import files, processing, resources


@pytest.fixture(scope="module")
def qt_app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_structural_checks_preserve_pillow_warning_range(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    resources.check_image_size((5, 4))  # Pillow's hard threshold is twice its warning.
    with pytest.raises(ValueError, match="proteção de pixels"):
        resources.check_image_size((7, 3))


@pytest.mark.parametrize("size", [(0, 2), (-1, 2), (2**31, 1)])
def test_invalid_dimensions_without_allocation(size):
    with pytest.raises(ValueError, match="Dimensões"):
        resources.check_image_size(size)


def test_addressable_array_check_without_allocation(monkeypatch):
    monkeypatch.setattr(sys, "maxsize", 100)
    with pytest.raises(ValueError, match="Dimensões"):
        resources.check_image_size((3, 3))


def test_import_rejects_header_before_verify_or_load(tmp_path, monkeypatch):
    path = tmp_path / "source.png"
    Image.new("RGBA", (4, 4)).save(path)
    before = hashlib.sha256(path.read_bytes()).digest()
    monkeypatch.setattr(files, "check_image_size", lambda size: (_ for _ in ()).throw(
        ValueError("Dimensões excessivas")))
    monkeypatch.setattr(Image.Image, "load", lambda *a: pytest.fail("decoded rejected image"))
    with pytest.raises(ValueError, match="Dimensões"):
        files.load_image(path)
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_pillow_bomb_is_not_disabled(tmp_path, monkeypatch):
    path = tmp_path / "source.png"
    Image.new("RGBA", (5, 5)).save(path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(ValueError, match="proteção de pixels"):
        files.load_image(path)


@pytest.mark.parametrize("operation", ["motion", "shadow", "align"])
def test_expanded_canvases_checked_before_creation(monkeypatch, operation):
    source = Image.new("RGBA", (5, 5), (200, 20, 10, 255))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 20)
    monkeypatch.setattr(Image, "new", lambda *a, **kw: pytest.fail("allocated rejected canvas"))
    with pytest.raises(ValueError, match="proteção de pixels"):
        if operation == "motion":
            processing.motion_blur_expanded(source, 50)
        elif operation == "shadow":
            processing.apply_drop_shadow_expanded(source, (0, 0), offset_y=50)
        else:
            processing.align_motion_results(source.size, [(source, (20, 0))])


def test_import_memory_error_is_comprehensible(tmp_path, monkeypatch):
    path = tmp_path / "source.png"
    Image.new("RGBA", (4, 4)).save(path)
    monkeypatch.setattr(Image.Image, "load", lambda *a: (_ for _ in ()).throw(MemoryError()))
    with pytest.raises(ValueError, match="Memória insuficiente"):
        files.load_image(path)


@pytest.mark.parametrize("native", [False, True])
def test_worker_allocation_failure_message(monkeypatch, native, qt_app):
    from batchfx import ui
    error = cv2.error("simulated allocation failure") if native else MemoryError()
    if native:
        error.code = -4
    monkeypatch.setattr(ui, "prepare_type_a", lambda *a: (_ for _ in ()).throw(error))
    job = ui.Job(8, Image.new("RGBA", (2, 2)), "a")
    failures = []
    job.signals.failed.connect(lambda *args: failures.append(args))
    job.run()
    assert failures == [(8, None, "a", resources.MEMORY_MESSAGE)]


def test_rgba_input_reused_without_mutating_source():
    source = Image.new("RGBA", (12, 8), (40, 60, 80, 128))
    before = source.tobytes()
    assert processing._rgba(source) is source
    processing.process_type_a(source)
    processing.motion_blur_expanded(source, 10)
    processing.apply_drop_shadow_expanded(source, (0, 0))
    assert source.tobytes() == before


class HeldPool:
    def __init__(self):
        self.jobs = []

    def start(self, job):
        self.jobs.append(job)


def test_pending_motion_is_bounded_independent_and_skips_obsolete(monkeypatch, tmp_path, qt_app):
    from batchfx.ui import ImagePage
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    pool = HeldPool()
    page = ImagePage("b", pool)
    page.source = Image.new("RGBA", (10, 10), (100, 40, 20, 255))
    page.start_motion(0)
    page.start_motion(1)
    for _ in range(30):
        page.motion_tokens[0] += 1
        page.start_motion(0)
    assert len(pool.jobs) == 2 and len(page.pending_jobs) == 1
    assert page.pending_jobs[0].token == page.motion_tokens[0]
    pool.jobs.pop(0).run()
    app.processEvents()
    assert len(pool.jobs) == 2  # unchanged slot 1 and latest slot 0
    assert pool.jobs[-1].token == page.motion_tokens[0]
    while pool.jobs:
        pool.jobs.pop(0).run()
        app.processEvents()
    assert page.all_btn.isEnabled()
    assert not page.active_jobs and not page.pending_jobs
    assert all(result is not None for result in page.motion_results)
    page.close(); page.deleteLater()


def test_obsolete_pending_type_a_releases_preparation_keys(monkeypatch, tmp_path, qt_app):
    from batchfx.ui import ImagePage
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    pool = HeldPool()
    page = ImagePage("a", pool)
    page.source = Image.new("RGBA", (10, 10), (100, 40, 20, 255))
    page.start_process()
    for radius in (3, 4, 5):
        page.radius.setValue(radius)
        page.process_timer.stop()
        page.start_process()
    assert len(pool.jobs) == 1 and len(page.pending_jobs) == 1
    assert len(page.a_preparing) == 2
    while pool.jobs:
        pool.jobs.pop(0).run()
        app.processEvents()
    assert len(page.results) == 3 and page.a_prepared_radius == 5
    assert not page.a_preparing and not page.a_job_keys
    assert not page.pending_jobs and not page.active_jobs
    page.close(); page.deleteLater()


def test_pending_job_invalidated_before_dispatch_is_not_started(monkeypatch, tmp_path, qt_app):
    from batchfx.ui import ImagePage
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    pool = HeldPool()
    page = ImagePage("b", pool)
    page.source = Image.new("RGBA", (10, 10))
    page.start_motion(0)
    page.motion_tokens[0] += 1
    page.start_motion(0)
    page.motion_tokens[0] += 1  # debounce for newer settings has not expired yet
    pool.jobs.pop(0).run()
    qt_app.processEvents()
    assert not pool.jobs and not page.active_jobs and not page.pending_jobs
    assert page.motion_results == [None, None] and not page.all_btn.isEnabled()
    page.close(); page.deleteLater()


def test_failed_obsolete_job_allows_latest_type_a_to_finish(monkeypatch, tmp_path, qt_app):
    from batchfx import ui
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: pytest.fail("obsolete failure dialog"))
    pool = HeldPool()
    page = ui.ImagePage("a", pool)
    page.source = Image.new("RGBA", (10, 10))
    page.start_process()
    page.radius.setValue(3)
    page.process_timer.stop()
    page.start_process()
    real_prepare = ui.prepare_type_a
    monkeypatch.setattr(ui, "prepare_type_a", lambda *a: (_ for _ in ()).throw(MemoryError()))
    pool.jobs.pop(0).run()
    qt_app.processEvents()
    monkeypatch.setattr(ui, "prepare_type_a", real_prepare)
    pool.jobs.pop(0).run()
    qt_app.processEvents()
    assert len(page.results) == 3 and page.a_prepared_radius == 3
    assert not page.a_preparing and not page.a_job_keys
    page.close(); page.deleteLater()


def test_export_allocation_failure_keeps_original_and_cleans_partial(monkeypatch, tmp_path, qt_app):
    from batchfx import ui
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    source_path = tmp_path / "source.png"
    source = Image.new("RGBA", (3, 2), (10, 20, 30, 255))
    source.save(source_path)
    before = source_path.read_bytes()
    page = ui.ImagePage("a", HeldPool())
    page.source_path = source_path
    page.output_dir = tmp_path / "out"
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[-1]))
    monkeypatch.setattr(Image.Image, "save", lambda *a, **kw: (_ for _ in ()).throw(MemoryError()))
    page._export({"lum_branca": source})
    assert len(messages) == 1 and "Memória insuficiente" in messages[0]
    assert not list(page.output_dir.iterdir())
    assert source_path.read_bytes() == before
    page.close(); page.deleteLater()
