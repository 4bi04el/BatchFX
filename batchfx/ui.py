"""Interface Qt do BatchFX."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageQt
from PySide6.QtCore import QObject, QRunnable, QSignalBlocker, QThreadPool, QTimer, Qt, Signal, QSize
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog,
    QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QMainWindow, QMessageBox, QPushButton, QSlider, QSizePolicy, QSpinBox,
    QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from .files import ExportError, PNGSaveError, export_variants, load_image
from .resources import allocation_message
from .processing import (
    DEFAULT_COLOR_PRESERVATION, DEFAULT_OPACITY, DEFAULT_RADIUS, MOTION_DISTANCES,
    TYPE_A_MODES, align_motion_results, apply_drop_shadow_expanded,
    motion_blur_expanded, prepare_type_a, render_type_a,
)
from .presets import (
    DEFAULT_PRESET_NAME, PresetError, add_preset, config_file_path, default_settings,
    delete_preset, load_presets, save_presets, update_preset,
)
from .presets_a import (
    add_type_a_preset, delete_type_a_preset, load_type_a_presets,
    save_type_a_presets, type_a_config_file_path, type_a_default_settings,
    update_type_a_preset,
)

COLORS = [("Verde", "#008000"), ("Azul", "#0000FF"), ("Vermelho", "#FF0000"),
          ("Amarelo", "#FFFF00"), ("Laranja", "#FFA500"), ("Roxo", "#800080"),
          ("Preto", "#000000"), ("Branco", "#FFFFFF")]
MOTION_PREVIEW_COLORS = [("Preto", "#000000"), ("Branco", "#FFFFFF"), *COLORS[:6]]
DEFAULT_PRESET_ID = ("default",)
TYPE_A_DEFAULT_PRESET_ID = ("type_a_default",)


def _find_combo_data(combo, value):
    return next((index for index in range(combo.count()) if combo.itemData(index) == value), -1)


def pixmap_for(image: Image.Image, max_size=(420, 300)) -> QPixmap:
    thumb = image.copy()
    thumb.thumbnail(max_size, Image.Resampling.LANCZOS)
    return QPixmap.fromImage(ImageQt.ImageQt(thumb))


def composite_preview(image: Image.Image, color: str, limit=(220, 120)) -> QPixmap:
    thumb = image.copy()
    thumb.thumbnail(limit, Image.Resampling.LANCZOS)
    bg = Image.new("RGBA", thumb.size, color)
    bg.alpha_composite(thumb)
    return pixmap_for(bg, limit)


def checker_composite(image: Image.Image, limit: tuple[int, int]) -> Image.Image:
    thumb = image.copy()
    thumb.thumbnail(limit, Image.Resampling.LANCZOS)
    width, height = thumb.size
    yy, xx = np.indices((height, width))
    checks = ((xx // 12 + yy // 12) % 2 == 0)
    pixels = np.where(checks[:, :, None], np.array([185, 185, 185]), np.array([235, 235, 235]))
    bg = Image.fromarray(pixels.astype("uint8"), "RGB").convert("RGBA")
    bg.alpha_composite(thumb)
    return bg


class ColorPreviewLabel(QLabel):
    """Compact resizable tile composited from an already-processed result."""
    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.color = color
        self.image = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(48, 42)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(108, 62)

    def set_image(self, image):
        self.image = image
        self._render()

    def _render(self):
        if self.image is None:
            self.setPixmap(QPixmap())
            return
        self.setPixmap(composite_preview(self.image, self.color,
                                         (max(1, self.width() - 4), max(1, self.height() - 4))))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


class PreviewLabel(QLabel):
    """Fixed-hint, resizable preview. Type B always composites on checkerboard."""
    def __init__(self, checker=False, parent=None):
        super().__init__(parent)
        self.checker = checker
        self.image = None
        self.bounds_provider = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(150, 120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setText("Aguardando imagem")

    def sizeHint(self):
        return QSize(300, 220)

    def set_image(self, image):
        self.image = image
        if image is None:
            self.setPixmap(QPixmap())
            return
        self._render()

    def _render(self):
        if self.image is None:
            return
        bounds = (self.bounds_provider() if self.bounds_provider else
                  (max(1, self.width() - 8), max(1, self.height() - 8)))
        if callable(getattr(self, "scale_provider", None)):
            scale = self.scale_provider()
            size = (max(1, round(self.image.width * scale)), max(1, round(self.image.height * scale)))
            thumb = self.image.resize(size, Image.Resampling.LANCZOS)
            rendered = checker_composite(thumb, size) if self.checker else thumb
        else:
            rendered = checker_composite(self.image, bounds) if self.checker else self.image.copy()
            if not self.checker:
                rendered.thumbnail(bounds, Image.Resampling.LANCZOS)
        self.setPixmap(QPixmap.fromImage(ImageQt.ImageQt(rendered)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


class Signals(QObject):
    done = Signal(int, object)
    failed = Signal(int, object, str, str)


class Job(QRunnable):
    def __init__(self, token, source, kind, radius=DEFAULT_RADIUS, opacity=DEFAULT_OPACITY,
                 distance=None, slot=None, shadow=None, color_preservation=0,
                 prepared=None):
        super().__init__()
        self.token, self.source, self.kind = token, source, kind
        self.radius, self.opacity = radius, opacity
        self.distance, self.slot = distance, slot
        self.shadow = shadow or {}
        self.color_preservation = color_preservation
        self.prepared = prepared
        self.signals = Signals()

    def run(self):
        try:
            if self.kind == "a":
                prepared = self.prepared or prepare_type_a(self.source, self.radius)
                out = {"results": render_type_a(prepared, self.opacity, self.color_preservation),
                       "prepared": prepared, "source_id": id(self.source), "radius": self.radius}
            elif self.kind == "motion":
                blurred, blurred_origin = motion_blur_expanded(self.source, self.distance)
                rendered, rendered_origin = apply_drop_shadow_expanded(blurred, blurred_origin, **self.shadow)
                out = {"blurred": blurred, "blurred_origin": blurred_origin,
                       "final": rendered, "final_origin": rendered_origin}
            elif self.kind == "align":
                aligned, bounds = align_motion_results(self.source[0], self.source[1])
                out = {"aligned": aligned, "bounds": bounds}
            else:
                blurred, blurred_origin = self.source
                rendered, rendered_origin = apply_drop_shadow_expanded(blurred, blurred_origin, **self.shadow)
                out = {"blurred": blurred, "blurred_origin": blurred_origin,
                       "final": rendered, "final_origin": rendered_origin}
            self.signals.done.emit(self.token, {"slot": self.slot, "kind": self.kind, "results": out})
        except Exception as exc:
            self.signals.failed.emit(self.token, self.slot, self.kind, allocation_message(exc))


class ImagePage(QWidget):
    def __init__(self, kind: str, pool: QThreadPool):
        super().__init__()
        self.kind, self.pool = kind, pool
        self.source = None
        self.source_path = None
        self.results = {}
        self.token = 0
        self.selected_key = "lum_branca"
        self.output_dir = Path.home()
        self.process_timer = QTimer(self)
        self.process_timer.setSingleShot(True)
        self.process_timer.setInterval(180)
        self.process_timer.timeout.connect(self.start_process)
        self.motion_tokens = [0, 0]
        self.motion_timers = []
        self.motion_sources = [None, None]
        self.motion_results = [None, None]
        self.motion_raw_results = [None, None]
        self.motion_raw_origins = [None, None]
        self.alignment_token = 0
        self.aligned_token = -1
        self.a_prepared = None
        self.a_prepared_radius = None
        self.a_preparing = set()
        self.a_job_keys = {}
        self.active_jobs = {}
        self.pending_jobs = {}
        self.type_a_presets = {}
        self.type_a_presets_storage_ok = True
        self.shadow_controls = []
        self.custom_presets = {}
        self.presets_storage_ok = True
        self._build()

    def _build_import_row(self, root):
        top = QHBoxLayout()
        self.load_btn = QPushButton("Selecionar imagem…")
        self.load_btn.clicked.connect(self.choose_image)
        top.addWidget(self.load_btn)
        self.drop_label = QLabel("ou arraste uma imagem para esta área")
        self.drop_label.setAlignment(Qt.AlignCenter)
        self.drop_label.setAcceptDrops(True)
        if self.kind == "a":
            self.drop_label.setFixedHeight(48)
            self.drop_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.drop_label.setMinimumHeight(44)
        self.drop_label.setStyleSheet("border: 1px dashed #777; padding: 6px")
        self.drop_label.dragEnterEvent = self.drag_enter
        self.drop_label.dropEvent = self.drop
        top.addWidget(self.drop_label, 1)
        root.addLayout(top)
        self.setAcceptDrops(True)

    def _build(self):
        root = QVBoxLayout(self)
        self._build_import_row(root)
        if self.kind == "a":
            self._build_type_a(root)
        else:
            self._build_type_b(root)
        bottom = QHBoxLayout()
        self.dir_label = QLabel(f"Exportar em: {self.output_dir}")
        choose = QPushButton("Escolher pasta…")
        choose.clicked.connect(self.choose_dir)
        bottom.addWidget(self.dir_label, 1)
        bottom.addWidget(choose)
        if self.kind == "a":
            self.one_btn = QPushButton("Exportar variação selecionada")
            self.one_btn.clicked.connect(self.export_one)
            bottom.addWidget(self.one_btn)
        self.all_btn = QPushButton("Exportar as duas máscaras" if self.kind == "a"
                                   else "Exportar as duas variações")
        self.all_btn.clicked.connect(self.export_all)
        if self.kind == "b":
            self.all_btn.setEnabled(False)
        bottom.addWidget(self.all_btn)
        root.addLayout(bottom)
        if self.kind == "b":
            self._load_preset_store()
        else:
            self._load_type_a_preset_store()

    def _build_type_a(self, root):
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset do Tipo A:"))
        self.a_preset_combo = QComboBox()
        self.a_preset_combo.currentIndexChanged.connect(self.apply_selected_type_a_preset)
        preset_row.addWidget(self.a_preset_combo)
        self.a_save_preset_btn = QPushButton("Salvar como…")
        self.a_save_preset_btn.clicked.connect(self.save_type_a_preset_as)
        self.a_update_preset_btn = QPushButton("Atualizar")
        self.a_update_preset_btn.clicked.connect(self.update_selected_type_a_preset)
        self.a_delete_preset_btn = QPushButton("Excluir")
        self.a_delete_preset_btn.clicked.connect(self.delete_selected_type_a_preset)
        for button in (self.a_save_preset_btn, self.a_update_preset_btn, self.a_delete_preset_btn):
            preset_row.addWidget(button)
        preset_row.addStretch(1)
        root.addLayout(preset_row)
        self.a_preset_notice = QLabel("")
        self.a_preset_notice.setStyleSheet("color: #ffcc66")
        self.a_preset_notice.setVisible(False)
        root.addWidget(self.a_preset_notice)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Raio gaussiano (px):"))
        self.radius = QDoubleSpinBox()
        self.radius.setRange(0, 100); self.radius.setSingleStep(.5); self.radius.setValue(DEFAULT_RADIUS)
        self.radius.valueChanged.connect(self.radius_changed)
        controls.addWidget(self.radius)
        controls.addWidget(QLabel("Opacidade máxima:"))
        self.opacity = QSlider(Qt.Horizontal); self.opacity.setRange(0, 100); self.opacity.setValue(DEFAULT_OPACITY)
        self.opacity.valueChanged.connect(self.opacity_changed)
        controls.addWidget(self.opacity)
        self.opacity_label = QLabel(f"{DEFAULT_OPACITY}%")
        controls.addWidget(self.opacity_label)
        self.variant = QComboBox()
        for title, key in (("Máscara branca", "lum_branca"),
                           ("Máscara preta", "lum_preta"),
                           ("Fotografia translúcida", "translucida")):
            self.variant.addItem(title, key)
        self.variant.currentIndexChanged.connect(self.select_variant)
        controls.addWidget(self.variant)
        reset = QPushButton("Restaurar padrão")
        reset.clicked.connect(self.restore_type_a_defaults)
        controls.addWidget(reset); controls.addStretch(1)
        root.addLayout(controls)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Preservação de cores originais:"))
        self.color_preservation = QSlider(Qt.Horizontal)
        self.color_preservation.setObjectName("typeAColorPreservation")
        self.color_preservation.setRange(0, 100)
        self.color_preservation.setValue(DEFAULT_COLOR_PRESERVATION)
        self.color_preservation.valueChanged.connect(self.color_preservation_changed)
        color_row.addWidget(self.color_preservation, 1)
        self.color_preservation_label = QLabel(f"{DEFAULT_COLOR_PRESERVATION}%")
        self.color_preservation_label.setMinimumWidth(42)
        color_row.addWidget(self.color_preservation_label)
        root.addLayout(color_row)

        views = QHBoxLayout()
        self.original_box, self.output_box = QGroupBox("Original"), QGroupBox("Resultado selecionado")
        orig_layout, out_layout = QVBoxLayout(self.original_box), QVBoxLayout(self.output_box)
        self.original_view = QLabel("Nenhuma imagem carregada"); self.original_view.setAlignment(Qt.AlignCenter)
        self.result_view = QLabel("Aguardando imagem"); self.result_view.setAlignment(Qt.AlignCenter)
        self.checker_view = QLabel("Prévia quadriculada"); self.checker_view.setAlignment(Qt.AlignCenter)
        for view in (self.original_view, self.result_view, self.checker_view):
            view.setMinimumSize(180, 130)
            # Ignore pixmap/text size hints so result updates cannot renegotiate
            # the page layout. The containing layouts still resize with the window.
            view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        orig_layout.addWidget(self.original_view)
        out_layout.addWidget(self.result_view); out_layout.addWidget(self.checker_view)
        views.addWidget(self.original_box); views.addWidget(self.output_box)
        root.addLayout(views)

        self.grid_group = QGroupBox("Pré-visualização sobre fundos — transparência")
        grid = QGridLayout(self.grid_group)
        self.tiles = []
        for i, (name, color) in enumerate(COLORS):
            box = QWidget(); box.setStyleSheet(f"background: {color};")
            lay = QVBoxLayout(box); lay.setContentsMargins(3, 3, 3, 3)
            img = QLabel("—"); img.setAlignment(Qt.AlignCenter); img.setMinimumSize(120, 58)
            img.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            label = QLabel(name); label.setAlignment(Qt.AlignCenter); label.setStyleSheet("background: transparent; color: white")
            lay.addWidget(img); lay.addWidget(label)
            grid.addWidget(box, i // 4, i % 4); self.tiles.append((img, color))
        root.addWidget(self.grid_group)

    def current_type_a_settings(self):
        return {"radius": self.radius.value(), "opacity": self.opacity.value(),
                "color_preservation": self.color_preservation.value(),
                "mode": self.variant.currentData()}

    def _load_type_a_preset_store(self):
        self.a_preset_file = type_a_config_file_path()
        try:
            self.type_a_presets = load_type_a_presets(self.a_preset_file)
        except PresetError as exc:
            self.type_a_presets_storage_ok = False
            self.type_a_presets = {}
            self.a_preset_notice.setText(f"Presets do Tipo A indisponíveis: {exc}")
            self.a_preset_notice.setVisible(True)
        blocker = QSignalBlocker(self.a_preset_combo)
        self.a_preset_combo.clear()
        self.a_preset_combo.addItem("Padrão BatchFX", TYPE_A_DEFAULT_PRESET_ID)
        for name in sorted(self.type_a_presets, key=str.casefold):
            self.a_preset_combo.addItem(name, name)
        del blocker
        self._sync_type_a_preset_controls()

    def _sync_type_a_preset_controls(self):
        custom_selected = self.a_preset_combo.currentData() in self.type_a_presets
        self.a_save_preset_btn.setEnabled(self.type_a_presets_storage_ok)
        self.a_update_preset_btn.setEnabled(self.type_a_presets_storage_ok and custom_selected)
        self.a_delete_preset_btn.setEnabled(self.type_a_presets_storage_ok and custom_selected)

    def apply_selected_type_a_preset(self, _index):
        selection = self.a_preset_combo.currentData()
        self._sync_type_a_preset_controls()
        if selection == TYPE_A_DEFAULT_PRESET_ID:
            self.apply_type_a_settings(type_a_default_settings())
        elif selection in self.type_a_presets:
            self.apply_type_a_settings(self.type_a_presets[selection])

    def apply_type_a_settings(self, settings):
        old = self.current_type_a_settings()
        blockers = [QSignalBlocker(widget) for widget in
                    (self.radius, self.opacity, self.color_preservation, self.variant)]
        self.radius.setValue(settings["radius"])
        self.opacity.setValue(settings["opacity"])
        self.color_preservation.setValue(settings["color_preservation"])
        self.variant.setCurrentIndex(self.variant.findData(settings["mode"]))
        del blockers
        self.opacity_label.setText(f"{self.opacity.value()}%")
        self.color_preservation_label.setText(f"{self.color_preservation.value()}%")
        self.selected_key = settings["mode"]
        if old["radius"] != settings["radius"]:
            self.a_prepared = None
            self.a_prepared_radius = None
        if any(old[key] != settings[key] for key in ("radius", "opacity", "color_preservation")):
            self.schedule_process()
        elif old["mode"] != settings["mode"]:
            self.show_result()

    def restore_type_a_defaults(self):
        self.apply_type_a_settings(type_a_default_settings())
        blocker = QSignalBlocker(self.a_preset_combo)
        self.a_preset_combo.setCurrentIndex(_find_combo_data(self.a_preset_combo, TYPE_A_DEFAULT_PRESET_ID))
        del blocker
        self._sync_type_a_preset_controls()

    def _persist_type_a_presets(self, candidate):
        try:
            save_type_a_presets(candidate, self.a_preset_file)
        except PresetError as exc:
            self.a_preset_notice.setText(f"Não foi possível salvar presets do Tipo A: {exc}")
            self.a_preset_notice.setVisible(True)
            QMessageBox.warning(self, "Presets não salvos", str(exc))
            return False
        self.type_a_presets = candidate
        self.a_preset_notice.setVisible(False)
        return True

    def _refresh_type_a_preset_combo(self, selected_name=None):
        blocker = QSignalBlocker(self.a_preset_combo)
        self.a_preset_combo.clear()
        self.a_preset_combo.addItem("Padrão BatchFX", TYPE_A_DEFAULT_PRESET_ID)
        for name in sorted(self.type_a_presets, key=str.casefold):
            self.a_preset_combo.addItem(name, name)
        target = selected_name if selected_name is not None else TYPE_A_DEFAULT_PRESET_ID
        self.a_preset_combo.setCurrentIndex(max(0, _find_combo_data(self.a_preset_combo, target)))
        del blocker
        self._sync_type_a_preset_controls()

    def save_type_a_preset_as(self):
        if not self.type_a_presets_storage_ok: return
        name, accepted = QInputDialog.getText(self, "Salvar preset do Tipo A", "Nome do preset:")
        if not accepted: return
        try:
            candidate = add_type_a_preset(self.type_a_presets, name, self.current_type_a_settings())
        except PresetError as exc:
            QMessageBox.warning(self, "Preset inválido", str(exc)); return
        if self._persist_type_a_presets(candidate): self._refresh_type_a_preset_combo(name.strip())

    def update_selected_type_a_preset(self):
        selection = self.a_preset_combo.currentData()
        name = selection if isinstance(selection, str) else None
        if not self.type_a_presets_storage_ok or name not in self.type_a_presets: return
        answer = QMessageBox.question(self, "Atualizar preset do Tipo A",
                                      f"Substituir as configurações salvas em “{name}”?")
        if answer != QMessageBox.Yes: return
        try:
            candidate = update_type_a_preset(self.type_a_presets, name, self.current_type_a_settings())
        except PresetError as exc:
            QMessageBox.warning(self, "Preset não atualizado", str(exc)); return
        if self._persist_type_a_presets(candidate): self._refresh_type_a_preset_combo(name)

    def delete_selected_type_a_preset(self):
        selection = self.a_preset_combo.currentData()
        name = selection if isinstance(selection, str) else None
        if not self.type_a_presets_storage_ok or name not in self.type_a_presets: return
        answer = QMessageBox.question(self, "Excluir preset do Tipo A", f"Excluir o preset “{name}”?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes: return
        try:
            candidate = delete_type_a_preset(self.type_a_presets, name)
        except PresetError as exc:
            QMessageBox.warning(self, "Preset não excluído", str(exc)); return
        if self._persist_type_a_presets(candidate):
            self._refresh_type_a_preset_combo()
            self.restore_type_a_defaults()

    def _build_type_b(self, root):
        self.motion_results = [None, None]
        self.motion_sources = [None, None]
        self.motion_raw_results = [None, None]
        self.motion_raw_origins = [None, None]
        self.motion_timers = []

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem(DEFAULT_PRESET_NAME, DEFAULT_PRESET_ID)
        self.preset_combo.currentIndexChanged.connect(self.apply_selected_preset)
        preset_row.addWidget(self.preset_combo)
        self.save_preset_btn = QPushButton("Salvar como…")
        self.save_preset_btn.clicked.connect(self.save_preset_as)
        self.update_preset_btn = QPushButton("Atualizar")
        self.update_preset_btn.clicked.connect(self.update_selected_preset)
        self.delete_preset_btn = QPushButton("Excluir")
        self.delete_preset_btn.clicked.connect(self.delete_selected_preset)
        preset_row.addWidget(self.save_preset_btn)
        preset_row.addWidget(self.update_preset_btn)
        preset_row.addWidget(self.delete_preset_btn)
        preset_row.addStretch(1)
        root.addLayout(preset_row)
        self.preset_notice = QLabel("")
        self.preset_notice.setStyleSheet("color: #ffcc66")
        self.preset_notice.setVisible(False)
        root.addWidget(self.preset_notice)

        panels = QHBoxLayout()
        panels.setSpacing(8)
        self.original_box = QGroupBox("Original")
        original_layout = QVBoxLayout(self.original_box)
        original_label = QLabel("Imagem sem filtro")
        original_label.setFixedHeight(32)
        original_layout.addWidget(original_label)
        self.original_view = PreviewLabel(checker=True)
        original_layout.addWidget(self.original_view, 1)
        panels.addWidget(self.original_box, 1)

        self.motion_boxes = []
        self.motion_views = []
        self.motion_selectors = []
        for slot in range(2):
            box = QGroupBox(f"Variação {slot + 1}")
            layout = QVBoxLayout(box)
            selector = QComboBox()
            for distance in MOTION_DISTANCES:
                selector.addItem(f"{distance} px", distance)
            selector.setCurrentIndex(0 if slot == 0 else 1)
            selector.setFixedHeight(32)
            selector.currentIndexChanged.connect(lambda _index, s=slot: self.motion_changed(s))
            layout.addWidget(selector)
            view = PreviewLabel(checker=True)
            layout.addWidget(view, 1)
            panels.addWidget(box, 1)
            self.motion_boxes.append(box)
            self.motion_views.append(view)
            self.motion_selectors.append(selector)
            timer = QTimer(self); timer.setSingleShot(True); timer.setInterval(180)
            timer.timeout.connect(lambda s=slot: self.start_motion(s))
            self.motion_timers.append(timer)

        root.addWidget(QLabel("Desfoque horizontal — ângulo 0°"))
        root.addLayout(panels, 1)
        self.dimensions_label = QLabel("Original: — | Exportação: —")
        self.dimensions_label.setStyleSheet("color: #bbbbbb")
        root.addWidget(self.dimensions_label)
        def shared_preview_bounds():
            return (max(1, min(view.width() for view in [self.original_view, *self.motion_views]) - 8),
                    max(1, min(view.height() for view in [self.original_view, *self.motion_views]) - 8))
        for view in [self.original_view, *self.motion_views]:
            view.bounds_provider = shared_preview_bounds
        def shared_preview_scale():
            views = [self.original_view, *self.motion_views]
            bounds = shared_preview_bounds()
            images = [view.image for view in views if view.image is not None]
            if not images: return 1.0
            max_width = max(image.width for image in images)
            max_height = max(image.height for image in images)
            return min(1.0, bounds[0] / max_width, bounds[1] / max_height)
        for view in [self.original_view, *self.motion_views]:
            view.scale_provider = shared_preview_scale

        self.preview_selector = QComboBox()
        self.preview_selector.addItems(["Visualizar variação 1", "Visualizar variação 2"])
        self.preview_selector.currentIndexChanged.connect(self.refresh_motion_previews)
        preview_row = QHBoxLayout()
        preview_row.addWidget(self.preview_selector)
        self.motion_tiles = []
        for name, color in MOTION_PREVIEW_COLORS:
            tile = QWidget()
            tile.setStyleSheet(f"background: {color};")
            tile_layout = QVBoxLayout(tile)
            tile_layout.setContentsMargins(2, 2, 2, 2)
            tile_layout.setSpacing(1)
            tile_image = ColorPreviewLabel(color)
            tile_name = QLabel(name)
            tile_name.setAlignment(Qt.AlignCenter)
            text_color = "#111111" if name in ("Branco", "Amarelo", "Laranja") else "#ffffff"
            tile_name.setStyleSheet(f"background: transparent; color: {text_color}")
            tile_layout.addWidget(tile_image, 1)
            tile_layout.addWidget(tile_name)
            preview_row.addWidget(tile, 1)
            self.motion_tiles.append((tile_image, color))
        root.addLayout(preview_row)

        self.shadow_expander = QToolButton()
        self.shadow_expander.setText("Configurações de sombra")
        self.shadow_expander.setCheckable(True)
        self.shadow_expander.setChecked(False)
        self.shadow_expander.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.shadow_expander.setArrowType(Qt.RightArrow)
        self.shadow_expander.toggled.connect(self.toggle_shadow_section)
        root.addWidget(self.shadow_expander)
        self.shadow_section = QWidget()
        shadow_row = QHBoxLayout(self.shadow_section)
        shadow_row.setContentsMargins(0, 0, 0, 0)
        self.shadow_controls = [self._create_shadow_controls(i) for i in range(2)]
        for controls in self.shadow_controls:
            shadow_row.addWidget(controls["group"], 1)
        copy_row = QHBoxLayout()
        copy_1_to_2 = QPushButton("Copiar sombra V1 → V2")
        copy_1_to_2.clicked.connect(lambda: self.copy_shadow_settings(0, 1))
        copy_2_to_1 = QPushButton("Copiar sombra V2 → V1")
        copy_2_to_1.clicked.connect(lambda: self.copy_shadow_settings(1, 0))
        copy_row.addWidget(copy_1_to_2)
        copy_row.addWidget(copy_2_to_1)
        copy_row.addStretch(1)
        shadow_container_layout = QVBoxLayout()
        shadow_container_layout.setContentsMargins(0, 0, 0, 0)
        shadow_container_layout.addWidget(self.shadow_section)
        shadow_container_layout.addLayout(copy_row)
        self.shadow_container = QWidget()
        self.shadow_container.setLayout(shadow_container_layout)
        self.shadow_container.setVisible(False)
        root.addWidget(self.shadow_container)

        self.duplicate_notice = QLabel("Escolha intensidades diferentes para exportar.")
        self.duplicate_notice.setStyleSheet("color: #ffcc66")
        self.duplicate_notice.setVisible(False)
        root.addWidget(self.duplicate_notice)
        self.tiles = []
        self.grid_group = None
        self.checker_view = None
        self.one_btn = None

    def _create_shadow_controls(self, slot):
        group = QGroupBox(f"Sombra — variação {slot + 1}")
        layout = QGridLayout(group)
        enabled = QCheckBox("Ativar sombra")
        enabled.setChecked(True)
        color_button = QPushButton("#000000")
        color_button.setProperty("shadow_color", "#000000")
        color_button.setStyleSheet("background-color: #000000; color: #ffffff")
        color_button.clicked.connect(lambda _checked=False, s=slot: self.choose_shadow_color(s))
        opacity = QSpinBox(); opacity.setRange(0, 100); opacity.setSuffix(" %"); opacity.setValue(60)
        offset_x = QSpinBox(); offset_x.setRange(-50, 50); offset_x.setSuffix(" px"); offset_x.setValue(-3)
        offset_y = QSpinBox(); offset_y.setRange(-50, 50); offset_y.setSuffix(" px"); offset_y.setValue(10)
        blur = QDoubleSpinBox(); blur.setRange(0, 50); blur.setSingleStep(.5); blur.setSuffix(" px"); blur.setValue(4)
        reset = QPushButton("Restaurar padrão")
        reset.clicked.connect(lambda _checked=False, s=slot: self.restore_shadow_defaults(s))
        layout.addWidget(enabled, 0, 0, 1, 2)
        layout.addWidget(QLabel("Cor:"), 1, 0); layout.addWidget(color_button, 1, 1)
        layout.addWidget(QLabel("Opacidade:"), 2, 0); layout.addWidget(opacity, 2, 1)
        layout.addWidget(QLabel("Deslocamento X:"), 3, 0); layout.addWidget(offset_x, 3, 1)
        layout.addWidget(QLabel("Deslocamento Y:"), 4, 0); layout.addWidget(offset_y, 4, 1)
        layout.addWidget(QLabel("Desfoque:"), 5, 0); layout.addWidget(blur, 5, 1)
        layout.addWidget(reset, 6, 0, 1, 2)
        controls = {"group": group, "enabled": enabled, "color": color_button,
                    "opacity": opacity, "offset_x": offset_x, "offset_y": offset_y,
                    "blur": blur}
        enabled.toggled.connect(lambda _value, s=slot: self.shadow_changed(s))
        opacity.valueChanged.connect(lambda _value, s=slot: self.shadow_changed(s))
        offset_x.valueChanged.connect(lambda _value, s=slot: self.shadow_changed(s))
        offset_y.valueChanged.connect(lambda _value, s=slot: self.shadow_changed(s))
        blur.valueChanged.connect(lambda _value, s=slot: self.shadow_changed(s))
        return controls

    def toggle_shadow_section(self, expanded):
        self.shadow_container.setVisible(expanded)
        self.shadow_expander.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)

    def drag_enter(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()

    def drop(self, event):
        urls = event.mimeData().urls()
        if urls: self.load_path(urls[0].toLocalFile())

    def dragEnterEvent(self, event): self.drag_enter(event)
    def dropEvent(self, event): self.drop(event)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Selecionar imagem", "", "Imagens (*.png *.jpg *.jpeg *.webp)")
        if path: self.load_path(path)

    def load_path(self, path):
        try:
            image = load_image(path)
        except Exception as exc:
            QMessageBox.critical(self, "Não foi possível abrir", str(exc)); return
        self.source, self.source_path = image, Path(path)
        self.drop_label.setText(f"{Path(path).name} — {image.width} × {image.height}")
        if self.kind == "a":
            self.original_view.setPixmap(pixmap_for(image)); self.original_view.setText("")
            self.results.clear()
            self.a_prepared = None
            self.a_prepared_radius = None
            self.schedule_process()
        else:
            self.original_view.set_image(image)
            self.motion_sources = [None, None]
            self.motion_results = [None, None]
            self.motion_raw_results = [None, None]
            self.motion_raw_origins = [None, None]
            self.alignment_token += 1
            self.aligned_token = -1
            self.dimensions_label.setText(
                f"Original: {image.width} × {image.height} | Exportação: calculando…")
            for i in range(2):
                self.motion_tokens[i] += 1
                self.motion_views[i].set_image(None)
                self.motion_views[i].setText("Processando…")
                self.motion_timers[i].start()
            self._sync_motion_ui()
            self.refresh_motion_previews()

    def opacity_changed(self, value):
        self.opacity_label.setText(f"{value}%")
        self.schedule_process()

    def color_preservation_changed(self, value):
        self.color_preservation_label.setText(f"{value}%")
        self.schedule_process()

    def radius_changed(self, *_):
        self.a_prepared = None
        self.a_prepared_radius = None
        self.schedule_process()

    def select_variant(self, index):
        self.selected_key = self.variant.itemData(index)
        self.show_result()

    def schedule_process(self, *_):
        if self.source is None: return
        self.token += 1
        self.results.clear()
        self.result_view.clear(); self.result_view.setText("Processando…")
        self.checker_view.clear(); self.checker_view.setText("Processando…")
        for tile, _ in self.tiles:
            tile.clear(); tile.setText("…")
        self.process_timer.start()

    def start_process(self):
        if self.source is None: return
        prepared = self.a_prepared if self.a_prepared_radius == self.radius.value() else None
        preparation_key = (id(self.source), self.radius.value())
        if prepared is None and preparation_key in self.a_preparing:
            return
        if prepared is None:
            self.a_preparing.add(preparation_key)
            self.a_job_keys[self.token] = preparation_key
        job = Job(self.token, self.source, "a", self.radius.value(), self.opacity.value(),
                  color_preservation=self.color_preservation.value(), prepared=prepared)
        self._submit_job("a", job)

    def _discard_pending(self, job):
        if job.kind == "a":
            key = self.a_job_keys.pop(job.token, None)
            if key is not None:
                self.a_preparing.discard(key)

    def _submit_job(self, channel, job):
        # Keep one running and only the latest pending job per independent stream.
        if channel in self.active_jobs:
            previous = self.pending_jobs.get(channel)
            if previous is not None:
                self._discard_pending(previous)
            self.pending_jobs[channel] = job
            return
        self.active_jobs[channel] = job
        job.signals.done.connect(lambda token, payload: self._job_done(channel, token, payload))
        job.signals.failed.connect(
            lambda token, slot, kind, error: self._job_failed(channel, token, slot, kind, error))
        self.pool.start(job)

    def _job_done(self, channel, token, payload):
        self.active_jobs.pop(channel, None)
        self.processed(token, payload)
        self._start_pending(channel)

    def _job_failed(self, channel, token, slot, kind, error):
        self.active_jobs.pop(channel, None)
        self.failed(token, slot, kind, error)
        self._start_pending(channel)

    def _start_pending(self, channel):
        job = self.pending_jobs.pop(channel, None)
        if job is None:
            return
        if job.kind == "a":
            current = (job.source is self.source and job.radius == self.radius.value())
        elif job.kind == "align":
            current = job.token == self.alignment_token
        else:
            current = job.token == self.motion_tokens[job.slot]
        if current and channel not in self.active_jobs:
            self._submit_job(channel, job)
        else:
            self._discard_pending(job)

    def motion_changed(self, slot):
        if self.source is None:
            self._sync_motion_ui()
            return
        self.motion_tokens[slot] += 1
        self.motion_sources[slot] = None
        self.motion_results[slot] = None
        self.motion_raw_results[slot] = None
        self.alignment_token += 1
        self.aligned_token = -1
        self.motion_views[slot].set_image(None)
        self.motion_views[slot].setText("Processando…")
        self.motion_timers[slot].start()
        self.dimensions_label.setText(
            f"Original: {self.source.width} × {self.source.height} | Exportação: calculando…")
        self._sync_motion_ui()
        self.refresh_motion_previews()

    def motion_distance(self, slot):
        return int(self.motion_selectors[slot].currentData())

    def start_motion(self, slot):
        if self.source is None:
            self._sync_motion_ui(); return
        token = self.motion_tokens[slot]
        distance = self.motion_distance(slot)
        kind = "motion" if self.motion_sources[slot] is None else "shadow"
        source = self.source if kind == "motion" else self.motion_sources[slot]
        job = Job(token, source, kind, distance=distance, slot=slot,
                  shadow=self.shadow_settings(slot))
        self._submit_job(slot, job)

    def shadow_settings(self, slot):
        controls = self.shadow_controls[slot]
        return {
            "enabled": controls["enabled"].isChecked(),
            "color": controls["color"].property("shadow_color"),
            "opacity": controls["opacity"].value(),
            "offset_x": controls["offset_x"].value(),
            "offset_y": controls["offset_y"].value(),
            "blur": controls["blur"].value(),
        }

    def shadow_changed(self, slot):
        if self.source is None: return
        self.motion_tokens[slot] += 1
        self.motion_results[slot] = None
        self.motion_raw_results[slot] = None
        self.alignment_token += 1
        self.aligned_token = -1
        self.motion_views[slot].set_image(None)
        self.motion_views[slot].setText("Processando…")
        self.motion_timers[slot].start()
        self.dimensions_label.setText(
            f"Original: {self.source.width} × {self.source.height} | Exportação: calculando…")
        self._sync_motion_ui()
        self.refresh_motion_previews()

    def choose_shadow_color(self, slot):
        button = self.shadow_controls[slot]["color"]
        color = QColorDialog.getColor(QColor(button.property("shadow_color")), self, "Cor da sombra")
        if not color.isValid(): return
        settings = self.shadow_settings(slot)
        settings["color"] = color.name().upper()
        self._set_shadow_controls(slot, settings)
        self.shadow_changed(slot)

    def _set_shadow_controls(self, slot, settings):
        controls = self.shadow_controls[slot]
        blockers = [QSignalBlocker(controls[key]) for key in
                    ("enabled", "opacity", "offset_x", "offset_y", "blur")]
        controls["enabled"].setChecked(settings["enabled"])
        controls["opacity"].setValue(settings["opacity"])
        controls["offset_x"].setValue(settings["offset_x"])
        controls["offset_y"].setValue(settings["offset_y"])
        controls["blur"].setValue(settings["blur"])
        button = controls["color"]
        color = settings["color"].upper()
        button.setProperty("shadow_color", color)
        button.setText(color)
        button.setStyleSheet(f"background-color: {color}; color: #ffffff")
        del blockers

    def restore_shadow_defaults(self, slot):
        shadow = default_settings()["variations"][slot]["shadow"]
        if self.shadow_settings(slot) == shadow: return
        self._set_shadow_controls(slot, shadow)
        self.shadow_changed(slot)

    def copy_shadow_settings(self, source_slot, target_slot):
        settings = self.shadow_settings(source_slot)
        if settings == self.shadow_settings(target_slot): return
        self._set_shadow_controls(target_slot, settings)
        self.shadow_changed(target_slot)

    def current_preset_settings(self):
        return {"variations": [
            {"motion_distance": self.motion_distance(slot), "shadow": self.shadow_settings(slot)}
            for slot in range(2)
        ]}

    def _load_preset_store(self):
        self.preset_file = config_file_path()
        try:
            self.custom_presets = load_presets(self.preset_file)
        except PresetError as exc:
            self.presets_storage_ok = False
            self.custom_presets = {}
            self.preset_notice.setText(f"Presets indisponíveis: {exc}")
            self.preset_notice.setVisible(True)
        blocker = QSignalBlocker(self.preset_combo)
        self.preset_combo.clear()
        self.preset_combo.addItem(DEFAULT_PRESET_NAME, DEFAULT_PRESET_ID)
        for name in sorted(self.custom_presets, key=str.casefold):
            self.preset_combo.addItem(name, name)
        del blocker
        self._sync_preset_controls()

    def _sync_preset_controls(self):
        custom_selected = self.preset_combo.currentData() in self.custom_presets
        self.update_preset_btn.setEnabled(self.presets_storage_ok and custom_selected)
        self.delete_preset_btn.setEnabled(self.presets_storage_ok and custom_selected)
        self.save_preset_btn.setEnabled(self.presets_storage_ok)

    def apply_selected_preset(self, _index):
        selection = self.preset_combo.currentData()
        self._sync_preset_controls()
        if selection == DEFAULT_PRESET_ID:
            self.apply_settings(default_settings())
        elif selection in self.custom_presets:
            self.apply_settings(self.custom_presets[selection])

    def apply_settings(self, settings):
        old = self.current_preset_settings()
        blockers = [QSignalBlocker(self.motion_selectors[i]) for i in range(2)]
        blockers.extend(QSignalBlocker(self.shadow_controls[i][key])
                        for i in range(2) for key in ("enabled", "opacity", "offset_x", "offset_y", "blur"))
        for slot, variation in enumerate(settings["variations"]):
            selector = self.motion_selectors[slot]
            selector.setCurrentIndex(selector.findData(variation["motion_distance"]))
            self._set_shadow_controls(slot, variation["shadow"])
        del blockers
        for slot, variation in enumerate(settings["variations"]):
            motion_changed = old["variations"][slot]["motion_distance"] != variation["motion_distance"]
            shadow_changed = old["variations"][slot]["shadow"] != variation["shadow"]
            if not motion_changed and not shadow_changed: continue
            self.motion_tokens[slot] += 1
            if motion_changed: self.motion_sources[slot] = None
            self.motion_results[slot] = None
            self.motion_raw_results[slot] = None
            self.alignment_token += 1
            self.aligned_token = -1
            self.motion_views[slot].set_image(None)
            self.motion_views[slot].setText("Processando…")
            self.motion_timers[slot].start()
        if self.source is not None and any(self.motion_timers[i].isActive() for i in range(2)):
            self.dimensions_label.setText(
                f"Original: {self.source.width} × {self.source.height} | Exportação: calculando…")
        self._sync_motion_ui()
        self.refresh_motion_previews()

    def _persist_presets(self, candidate):
        try:
            save_presets(candidate, self.preset_file)
        except PresetError as exc:
            self.preset_notice.setText(f"Não foi possível salvar presets: {exc}")
            self.preset_notice.setVisible(True)
            QMessageBox.warning(self, "Presets não salvos", str(exc))
            return False
        self.custom_presets = candidate
        self.preset_notice.setVisible(False)
        return True

    def _refresh_preset_combo(self, selected_name=None):
        blocker = QSignalBlocker(self.preset_combo)
        self.preset_combo.clear()
        self.preset_combo.addItem(DEFAULT_PRESET_NAME, DEFAULT_PRESET_ID)
        for name in sorted(self.custom_presets, key=str.casefold):
            self.preset_combo.addItem(name, name)
        target = selected_name if selected_name is not None else DEFAULT_PRESET_ID
        self.preset_combo.setCurrentIndex(max(0, _find_combo_data(self.preset_combo, target)))
        del blocker
        self._sync_preset_controls()

    def save_preset_as(self):
        if not self.presets_storage_ok: return
        name, accepted = QInputDialog.getText(self, "Salvar preset", "Nome do preset:")
        if not accepted: return
        try:
            candidate = add_preset(self.custom_presets, name, self.current_preset_settings())
        except PresetError as exc:
            QMessageBox.warning(self, "Preset inválido", str(exc)); return
        if self._persist_presets(candidate): self._refresh_preset_combo(name.strip())

    def update_selected_preset(self):
        selection = self.preset_combo.currentData()
        name = selection if isinstance(selection, str) else None
        if not self.presets_storage_ok or name not in self.custom_presets: return
        answer = QMessageBox.question(self, "Atualizar preset",
                                      f"Substituir as configurações salvas em “{name}”? ")
        if answer != QMessageBox.Yes: return
        try:
            candidate = update_preset(self.custom_presets, name, self.current_preset_settings())
        except PresetError as exc:
            QMessageBox.warning(self, "Preset não atualizado", str(exc)); return
        if self._persist_presets(candidate): self._refresh_preset_combo(name)

    def delete_selected_preset(self):
        selection = self.preset_combo.currentData()
        name = selection if isinstance(selection, str) else None
        if not self.presets_storage_ok or name not in self.custom_presets: return
        answer = QMessageBox.question(self, "Excluir preset", f"Excluir o preset “{name}”?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes: return
        try:
            candidate = delete_preset(self.custom_presets, name)
        except PresetError as exc:
            QMessageBox.warning(self, "Preset não excluído", str(exc)); return
        if self._persist_presets(candidate):
            self._refresh_preset_combo()
            self.apply_settings(default_settings())

    def refresh_motion_previews(self, *_):
        if self.kind != "b" or not hasattr(self, "motion_tiles"): return
        image = self.motion_results[self.preview_selector.currentIndex()]
        for (tile, _), (_, color) in zip(self.motion_tiles, MOTION_PREVIEW_COLORS):
            tile.color = color
            tile.set_image(image)

    def _sync_motion_ui(self):
        duplicate = self.motion_distance(0) == self.motion_distance(1)
        if hasattr(self, "duplicate_notice"):
            self.duplicate_notice.setVisible(duplicate)
        if hasattr(self, "motion_boxes"):
            for slot, box in enumerate(self.motion_boxes):
                box.setTitle(f"Variação {slot + 1} — {self.motion_distance(slot)} px")
        ready = (self.source is not None and not duplicate
                 and self.aligned_token == self.alignment_token
                 and all(result is not None for result in self.motion_results)
                 and not any(timer.isActive() for timer in self.motion_timers))
        self.all_btn.setEnabled(bool(ready))

    def processed(self, token, payload):
        slot = payload.get("slot")
        if self.kind == "a":
            result_data = payload["results"]
            preparation_key = self.a_job_keys.pop(token, None)
            if preparation_key is not None:
                self.a_preparing.discard(preparation_key)
            if (result_data["source_id"] == id(self.source)
                    and result_data["radius"] == self.radius.value()):
                self.a_prepared = result_data["prepared"]
                self.a_prepared_radius = result_data["radius"]
            if token != self.token:
                if (not self.results and not self.process_timer.isActive()
                        and self.source is not None):
                    self.start_process()
                return
            self.results = result_data["results"]
            self.show_result()
        else:
            work_kind = payload.get("kind")
            if work_kind == "align":
                if token != self.alignment_token: return
                self.motion_results = payload["results"]["aligned"]
                self.aligned_token = token
                for i, result in enumerate(self.motion_results):
                    self.motion_views[i].set_image(result)
                left, top, right, bottom = payload["results"]["bounds"]
                out_w, out_h = right - left, bottom - top
                self.dimensions_label.setText(
                    f"Original: {self.source.width} × {self.source.height} | "
                    f"Exportação: {out_w} × {out_h} px")
                self._sync_motion_ui()
                self.refresh_motion_previews()
                return
            if work_kind not in ("motion", "shadow"):
                return
            if isinstance(slot, bool) or not isinstance(slot, int) or slot not in (0, 1):
                return
            if token != self.motion_tokens[slot]: return
            result_data = payload["results"]
            self.motion_sources[slot] = (result_data["blurred"], result_data["blurred_origin"])
            self.motion_raw_results[slot] = result_data["final"]
            self.motion_raw_origins[slot] = result_data["final_origin"]
            self._start_alignment_if_ready()
            self._sync_motion_ui()
            self.refresh_motion_previews()

    def _start_alignment_if_ready(self):
        if any(result is None for result in self.motion_raw_results):
            return
        token = self.alignment_token
        job = Job(token, (self.source.size, list(zip(self.motion_raw_results,
                                                    self.motion_raw_origins))), "align")
        self._submit_job("align", job)

    def failed(self, token, slot, work_kind, error):
        if self.kind == "a":
            preparation_key = self.a_job_keys.pop(token, None)
            if preparation_key is not None:
                self.a_preparing.discard(preparation_key)
            if token == self.token: QMessageBox.critical(self, "Erro no processamento", error)
        elif work_kind == "align" and slot is None and token == self.alignment_token:
            self.all_btn.setEnabled(False)
            QMessageBox.critical(self, "Erro no processamento", error)
        elif (work_kind in ("motion", "shadow") and not isinstance(slot, bool)
              and isinstance(slot, int) and slot in (0, 1)
              and token == self.motion_tokens[slot]):
            self.motion_views[slot].setText("Falha no processamento")
            self._sync_motion_ui()
            QMessageBox.critical(self, "Erro no processamento", error)

    def show_result(self):
        if self.selected_key not in self.results: return
        result = self.results[self.selected_key]
        self.result_view.setPixmap(pixmap_for(result)); self.result_view.setText("")
        self.checker_view.setPixmap(QPixmap.fromImage(ImageQt.ImageQt(checker_composite(result, (360, 180))))); self.checker_view.setText("")
        for (tile, _), (_, color) in zip(self.tiles, COLORS):
            tile.setPixmap(composite_preview(result, color))

    def choose_dir(self):
        chosen = QFileDialog.getExistingDirectory(self, "Pasta de exportação", str(self.output_dir))
        if chosen:
            self.output_dir = Path(chosen)
            self.dir_label.setText(f"Exportar em: {chosen}")

    def export_one(self):
        if self.kind != "a" or self.source_path is None or self.selected_key not in self.results: return
        self._export({self.selected_key: self.results[self.selected_key]})

    def export_all(self):
        if self.source_path is None: return
        if self.kind == "a":
            if not all(key in self.results for key in ("lum_branca", "lum_preta")): return
            variants = {key: self.results[key] for key in ("lum_branca", "lum_preta")}
        else:
            if not self.all_btn.isEnabled() or any(result is None for result in self.motion_results): return
            variants = {
                f"motion_{self.motion_distance(slot)}": self.motion_results[slot]
                for slot in range(2)
            }
        self._export(variants)

    def _export(self, variants):
        try:
            paths = export_variants(self.source_path, self.output_dir, variants)
            QMessageBox.information(self, "Exportação concluída", "Arquivos gerados:\n" + "\n".join(str(p) for p in paths))
        except ExportError as exc:
            cause = exc.cause.cause if isinstance(exc.cause, PNGSaveError) else exc.cause
            reason = allocation_message(cause)
            cleanup_note = ("\nO arquivo incompleto não pôde ser removido."
                            if isinstance(exc.cause, PNGSaveError) and not exc.cause.incomplete_removed
                            else "")
            if exc.written_paths:
                message = (
                    "Exportação parcialmente concluída.\n\n"
                    "Arquivos exportados:\n" + "\n".join(p.name for p in exc.written_paths) +
                    "\n\nArquivo não concluído:\n" + exc.failed_path.name +
                    f"\n\nMotivo:\n{reason}\n\nOs arquivos concluídos foram preservados.{cleanup_note}"
                )
                QMessageBox.warning(self, "Exportação parcial", message)
            else:
                message = ("Nenhum arquivo foi exportado.\n\nArquivo não concluído:\n" +
                           exc.failed_path.name + f"\n\nMotivo:\n{reason}{cleanup_note}")
                QMessageBox.critical(self, "Falha na exportação", message)
        except Exception as exc:
            QMessageBox.critical(self, "Erro na exportação", allocation_message(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BatchFX")
        self.resize(1050, 760)
        self.pool = QThreadPool.globalInstance()
        tabs = QTabWidget()
        tabs.addTab(ImagePage("a", self.pool), "Tipo A — Fundo")
        tabs.addTab(ImagePage("b", self.pool), "Tipo B — Elemento")
        self.setCentralWidget(tabs)
        self.setStyleSheet("QMainWindow, QWidget { background: #292929; color: #eeeeee; } QPushButton, QComboBox, QDoubleSpinBox { padding: 5px; } QGroupBox { border: 1px solid #555; margin-top: 8px; padding-top: 8px; }")


def run():
    app = QApplication.instance() or QApplication([])
    window = MainWindow(); window.show()
    return app.exec()
