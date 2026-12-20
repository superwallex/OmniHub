"""
Main Studio Window (1480x900) for the OmniHub Windows Client.
Refactored 2-Layer Navigation Architecture (Approved Option A + Option B Hybrid):
  - Top Global Status Bar (48px): Logo, global Colab/GPU/VRAM/Model/CU pill,
    local gateway badge, release-all shortcut, language/theme toggles, guide.
  - Left Navigation Rail (186px): 4 top-level workspaces:
      1. Cloud & Models      (Page 0: pages_cloud_models.CloudModelsPageMixin)
      2. Claude Coding       (Page 1: workspace_mixin.WorkspaceMixin)
      3. Media Studio        (Page 2: pages_media_comfy.MediaAndComfyPagesMixin)
      4. ComfyUI Studio      (Page 3: pages_media_comfy.MediaAndComfyPagesMixin)
  - Bottom Status Bar (34px) + Collapsible Run Log Drawer (225px, collapsed by default).
"""
from __future__ import annotations

import html
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QFontMetrics, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from windows_app.models import (
    IMAGE_RESOLUTIONS,
    MODEL_SPEC_MAP,
    PRESET_TEMPLATES,
    VIDEO_RESOLUTIONS,
    ModelModality,
    format_duration,
    get_lang,
    is_en,
    snap_video_frames,
    tr,
)
from windows_app.onboarding_dialog import ColabGuideDialog
from windows_app.pages_cloud_models import CloudModelsPageMixin
from windows_app.pages_media_comfy import MediaAndComfyPagesMixin
from windows_app.theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    StudioPalette,
    build_app_icon,
    build_stylesheet,
    draw_omnihub_icon_pixmap,
    icon_glyph,
    metric_threshold_color,
)
from windows_app.viewmodel import OmniHubViewModel
from windows_app.widgets import (
    CollapsibleBox,
    ModeRadioCard,
    PillBadge,
    StatusDot,
    set_btn_role,
)
from windows_app.workspace_mixin import WorkspaceMixin


NAV_PAGE_ORDER = ("cloud_models", "claude_coding", "media_studio", "comfyui")


class OmniHubMainWindow(CloudModelsPageMixin, MediaAndComfyPagesMixin, WorkspaceMixin, QMainWindow):
    def __init__(self, vm: OmniHubViewModel):
        super().__init__()
        self.vm = vm
        self._syncing_ui = False
        self._show_bottom_log = False
        self._last_coresident_sig: object = None
        self._last_shards_sig: object = None
        self._last_modes_sig: object = None
        self._last_packs_sig: object = None
        self._last_cfy_out_sig: object = None
        self._last_model_grid_sig: object = None
        self._last_media_pills_sig: object = None

        self.setWindowTitle(
            tr(
                "OmniHub — 云端大显存 AI 编程与多模态创作工作台",
                "OmniHub — Cloud High-VRAM Coding & Multimodal AI Studio",
            )
        )
        self.setWindowIcon(build_app_icon())
        self.resize(1480, 900)
        self.setMinimumSize(1240, 780)

        self.setCentralWidget(self._build_root_shell())

        # Shortcuts
        sc_gen1 = QShortcut(QKeySequence("Ctrl+Return"), self)
        sc_gen1.activated.connect(self._trigger_generate)
        sc_gen2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        sc_gen2.activated.connect(self._trigger_generate)
        sc_help = QShortcut(QKeySequence("Ctrl+Shift+/"), self)
        sc_help.activated.connect(lambda: self.open_onboarding_guide(0))
        sc_f1 = QShortcut(QKeySequence("F1"), self)
        sc_f1.activated.connect(lambda: self.open_onboarding_guide(0))

        # Wire ViewModel signals
        self.vm.state_changed.connect(self._refresh_all_state)
        self.vm.telemetry_changed.connect(self._refresh_telemetry)
        self.vm.console_changed.connect(self._refresh_console)
        self.vm.chat_changed.connect(self._refresh_chat_conversation)
        self.vm.media_list_changed.connect(self._refresh_media_gallery)
        self.vm.media_selected.connect(self._on_media_selected)
        self.vm.theme_changed.connect(self._apply_theme)
        self.vm.language_changed.connect(self._on_language_changed)

        self._apply_theme()
        self._refresh_all_state()
        self._refresh_telemetry()
        self._refresh_console()
        self._refresh_media_gallery()

        # First-run onboarding guide after 350ms
        if not self.vm.has_seen_onboarding:
            QTimer.singleShot(350, lambda: self.open_onboarding_guide(0))

        self._tray_icon: Optional[QSystemTrayIcon] = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray = QSystemTrayIcon(build_app_icon(), self)
            tray.setToolTip("OmniHub")
            menu = QMenu(self)
            act_open = QAction(tr("显示主界面", "Open OmniHub"), self)
            act_exit = QAction(tr("退出 OmniHub", "Exit OmniHub"), self)
            act_open.triggered.connect(self._restore_from_tray)
            act_exit.triggered.connect(self._exit_from_tray)
            menu.addAction(act_open)
            menu.addAction(act_exit)
            tray.setContextMenu(menu)
            tray.activated.connect(self._on_tray_activated)
            tray.show()
            self._tray_icon = tray

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _exit_from_tray(self) -> None:
        self._restore_from_tray()
        self.close()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _minimize_to_tray(self) -> None:
        if self._tray_icon is not None and QSystemTrayIcon.isSystemTrayAvailable():
            self._tray_icon.show()
            self.hide()
        else:
            self.showMinimized()

    def closeEvent(self, event) -> None:
        if not getattr(self, "_allow_close", False):
            info = self.vm.inspect_close_blockers()
            if info["blocked"]:
                lines = info["gpu_items"] + info["task_items"]
                detail = "\n".join(f"• {item}" for item in lines)
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Warning)
                box.setWindowTitle(tr("无法直接关闭 OmniHub", "Cannot Close OmniHub Yet"))
                box.setText(
                    tr(
                        "检测到仍有任务在执行或 GPU 实例处于连接状态，请先终止任务并断开/释放 GPU 连接后再关闭：",
                        "Active tasks or GPU connections are still open. Stop all tasks and disconnect/release GPU runtimes before closing:",
                    )
                )
                box.setInformativeText(detail)
                back_btn = box.addButton(tr("返回处理", "Back to App"), QMessageBox.ButtonRole.AcceptRole)
                min_btn = box.addButton(tr("最小化到托盘", "Minimize to Tray"), QMessageBox.ButtonRole.ActionRole)
                box.setDefaultButton(back_btn)
                box.exec()
                if box.clickedButton() == min_btn:
                    QTimer.singleShot(0, self._minimize_to_tray)
                event.ignore()
                return

            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(tr("关闭确认", "Close OmniHub"))
            box.setText(
                tr(
                    "请选择关闭、最小化或取消",
                    "Choose Close, Minimize, or Cancel.",
                )
            )
            close_btn = box.addButton(tr("关闭 OmniHub", "Close OmniHub"), QMessageBox.ButtonRole.AcceptRole)
            min_btn = box.addButton(tr("最小化到托盘", "Minimize to Tray"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(tr("取消", "Cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(close_btn)
            box.exec()
            clicked = box.clickedButton()
            if clicked == min_btn:
                event.ignore()
                QTimer.singleShot(0, self._minimize_to_tray)
                return
            if clicked != close_btn:
                event.ignore()
                return
            self._allow_close = True

        try:
            if self._tray_icon is not None:
                self._tray_icon.hide()
        except Exception:
            pass
        try:
            self.media_preview.stop_video()
        except Exception:
            pass
        try:
            self.vm.shutdown()
        except Exception:
            pass
        super().closeEvent(event)

    @property
    def palette_obj(self) -> StudioPalette:
        return DARK_PALETTE if self.vm.dark_mode else LIGHT_PALETTE

    # ═══════════════════════════════════════════════════════════════════════════
    # ROOT SHELL: TOP BAR + (LEFT NAV RAIL | STACKED PAGES) + BOTTOM LOG DRAWER
    # ═══════════════════════════════════════════════════════════════════════════

    def _build_root_shell(self) -> QWidget:
        central = QWidget()
        root_vbox = QVBoxLayout(central)
        root_vbox.setContentsMargins(0, 0, 0, 0)
        root_vbox.setSpacing(0)

        # 1. Global Top Bar (48px)
        self.top_global_bar = self._build_top_global_bar()
        root_vbox.addWidget(self.top_global_bar)

        # 2. Middle Split: Left Navigation Rail (186px) + Main Page Stack (Expanding)
        mid_hbox = QHBoxLayout()
        mid_hbox.setContentsMargins(0, 0, 0, 0)
        mid_hbox.setSpacing(0)

        self.left_nav_rail = self._build_left_nav_rail()
        mid_hbox.addWidget(self.left_nav_rail)

        self.main_page_stack = QStackedWidget()
        self.main_page_stack.setObjectName("CenterWorkspaceContainer")
        self.main_page_stack.addWidget(self._build_cloud_models_page())  # 0: cloud_models
        self.main_page_stack.addWidget(self._build_claude_coding_page())  # 1: claude_coding
        self.main_page_stack.addWidget(self._build_media_studio_page())   # 2: media_studio
        self.main_page_stack.addWidget(self._build_comfyui_page())        # 3: comfyui
        mid_hbox.addWidget(self.main_page_stack, 1)

        root_vbox.addLayout(mid_hbox, 1)

        # 3. Bottom Log Bar (34px) + Collapsible Terminal Drawer (225px)
        self._build_bottom_log_area(root_vbox)
        return central

    def _build_top_global_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopGlobalBar")
        bar.setFixedHeight(48)
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(14, 0, 14, 0)
        hl.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(draw_omnihub_icon_pixmap(28))
        logo_lbl.setFixedSize(28, 28)
        hl.addWidget(logo_lbl)

        title_lbl = QLabel("OmniHub")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 800; letter-spacing: 0.2px;")
        hl.addWidget(title_lbl)

        sub_lbl = QLabel(tr("云端工作台", "Cloud Studio"))
        sub_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        hl.addWidget(sub_lbl)

        # Global live status pill (clickable -> jump to Cloud & Models page)
        self.top_status_pill = QFrame()
        self.top_status_pill.setObjectName("SubtlePanel")
        self.top_status_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        sp_lay = QHBoxLayout(self.top_status_pill)
        sp_lay.setContentsMargins(10, 4, 10, 4)
        sp_lay.setSpacing(7)
        self.top_status_dot = StatusDot("#64748B", 8)
        sp_lay.addWidget(self.top_status_dot)
        self.top_status_lbl = QLabel(tr("未连接 Colab", "Colab Offline"))
        self.top_status_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600;")
        sp_lay.addWidget(self.top_status_lbl)

        self.top_status_jump_btn = set_btn_role(QPushButton(tr("管理", "Manage")), "ghost")
        self.top_status_jump_btn.setFixedHeight(22)
        self.top_status_jump_btn.setStyleSheet("font-size: 10.5px; padding: 1px 6px;")
        self.top_status_jump_btn.clicked.connect(lambda: self.vm.set_active_nav_page("cloud_models"))
        sp_lay.addWidget(self.top_status_jump_btn)
        hl.addWidget(self.top_status_pill)

        hl.addStretch(1)

        # Local fixed gateway indicator badge + quick jump
        self.top_gw_btn = QPushButton(tr("网关 :18090", "Gateway :18090"))
        self.top_gw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top_gw_btn.setFixedHeight(28)
        self.top_gw_btn.clicked.connect(lambda: self.vm.set_active_nav_page("claude_coding"))
        hl.addWidget(self.top_gw_btn)

        # Quick emergency release-all button (shown when active_vm_count > 0 or connected)
        self.top_release_btn = set_btn_role(QPushButton(tr("释放实例", "Release VM")), "danger")
        self.top_release_btn.setFixedHeight(28)
        self.top_release_btn.clicked.connect(self._confirm_release_all_vms)
        self.top_release_btn.setVisible(False)
        hl.addWidget(self.top_release_btn)

        self.lang_btn = QPushButton("EN" if not is_en() else "中文")
        self.lang_btn.setFixedHeight(28)
        self.lang_btn.setToolTip(tr("切换中/英文界面", "Switch Chinese / English UI"))
        self.lang_btn.clicked.connect(self.vm.toggle_language)
        hl.addWidget(self.lang_btn)

        self.theme_btn = QPushButton(tr("深色", "Dark"))
        self.theme_btn.setFixedHeight(28)
        self.theme_btn.clicked.connect(self.vm.toggle_dark_mode)
        hl.addWidget(self.theme_btn)

        guide_btn = QPushButton(tr("新手引导", "Guide"))
        guide_btn.setFixedHeight(28)
        guide_btn.clicked.connect(lambda: self.open_onboarding_guide(0))
        hl.addWidget(guide_btn)

        return bar

    def _build_left_nav_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("LeftNavRail")
        rail.setFixedWidth(186)
        vl = QVBoxLayout(rail)
        vl.setContentsMargins(10, 14, 10, 12)
        vl.setSpacing(6)

        sec_lbl = QLabel(tr("工作区导航", "WORKSPACE"))
        sec_lbl.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #64748B; padding: 2px 6px;")
        vl.addWidget(sec_lbl)

        nav_defs = [
            ("cloud_models", tr("1. 算力与模型", "1. Cloud & Models"), tr("连接实例、选模型、装载显存", "Connect VM, pick models, load VRAM")),
            ("claude_coding", tr("2. Claude 编程网关", "2. Claude Coding"), tr("一键接入 Claude Code 与 Desktop", "1-click setup for Claude Code & Desktop")),
            ("media_studio", tr("3. 多模态创作", "3. Media Studio"), tr("视频、图像生成与推理对话舞台", "Video, image generation & chat stage")),
            ("comfyui", tr("4. ComfyUI 工作台", "4. ComfyUI Nodes"), tr("节点预设包、云盘同步与成片拉取", "Node packs, Drive sync & outputs")),
        ]
        self._nav_btns: Dict[str, QPushButton] = {}
        for page_id, title_txt, tip_txt in nav_defs:
            btn = QPushButton(title_txt)
            btn.setFixedHeight(40)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip_txt)
            btn.clicked.connect(lambda _c=False, pid=page_id: self.vm.set_active_nav_page(pid))
            vl.addWidget(btn)
            self._nav_btns[page_id] = btn

        vl.addStretch(1)

        # Quick Loaded-VRAM Summary Card at Bottom of Rail
        vram_card = QFrame()
        vram_card.setObjectName("SidebarCard")
        vc_lay = QVBoxLayout(vram_card)
        vc_lay.setContentsMargins(10, 9, 10, 9)
        vc_lay.setSpacing(6)

        vc_hdr = QLabel(tr("当前显存驻留", "Active in VRAM"))
        vc_hdr.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #64748B;")
        vc_lay.addWidget(vc_hdr)

        self.nav_vram_summary_lbl = QLabel(tr("尚未加载模型", "No model loaded"))
        self.nav_vram_summary_lbl.setWordWrap(True)
        self.nav_vram_summary_lbl.setStyleSheet("font-size: 11px; font-weight: 600;")
        vc_lay.addWidget(self.nav_vram_summary_lbl)

        self.nav_goto_ws_btn = set_btn_role(QPushButton(tr("进入对应工作台 →", "Open Workspace →")), "ghost")
        self.nav_goto_ws_btn.setFixedHeight(26)
        self.nav_goto_ws_btn.setStyleSheet("font-size: 11px; text-align: left; padding: 2px 4px;")
        self.nav_goto_ws_btn.clicked.connect(lambda: self.vm.navigate_to_model_workspace())
        vc_lay.addWidget(self.nav_goto_ws_btn)

        self.nav_gw_lbl = QLabel("")
        self.nav_gw_lbl.setWordWrap(True)
        self.nav_gw_lbl.setStyleSheet("font-size: 10px; font-family: Consolas, monospace; color: #64748B;")
        vc_lay.addWidget(self.nav_gw_lbl)

        vl.addWidget(vram_card)
        return rail

    def _build_bottom_log_area(self, parent_vbox: QVBoxLayout) -> None:
        # Collapsible Terminal Drawer (above the slim bar, hidden by default)
        self.bottom_log_drawer = QFrame()
        self.bottom_log_drawer.setObjectName("BottomLogDrawer")
        self.bottom_log_drawer.setFixedHeight(225)
        self.bottom_log_drawer.setVisible(self._show_bottom_log)
        dl = QVBoxLayout(self.bottom_log_drawer)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(6)

        self.terminal_view = QTextBrowser()
        self.terminal_view.setObjectName("LogTerminalView")
        self.terminal_view.setOpenExternalLinks(False)
        dl.addWidget(self.terminal_view, 1)
        parent_vbox.addWidget(self.bottom_log_drawer)

        # Slim Status & Log Bar (34px)
        self.bottom_log_bar = QFrame()
        self.bottom_log_bar.setObjectName("BottomLogBar")
        self.bottom_log_bar.setFixedHeight(34)
        bl = QHBoxLayout(self.bottom_log_bar)
        bl.setContentsMargins(14, 0, 12, 0)
        bl.setSpacing(8)

        self.bot_status_dot = StatusDot("#64748B", 7)
        bl.addWidget(self.bot_status_dot)

        self.log_status_lbl = QLabel(self.vm.status_message)
        self.log_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.log_status_lbl.setStyleSheet("font-size: 11.5px;")
        bl.addWidget(self.log_status_lbl, 1)

        self.log_task_prog = QProgressBar()
        self.log_task_prog.setRange(0, 100)
        self.log_task_prog.setFixedWidth(130)
        self.log_task_prog.setFixedHeight(8)
        self.log_task_prog.setVisible(False)
        bl.addWidget(self.log_task_prog)

        self.log_pill = PillBadge(tr("就绪", "Ready"), fg="#64748B", bg="rgba(148,163,184,0.16)", mono=True)
        bl.addWidget(self.log_pill)

        cp_btn = set_btn_role(QPushButton(tr("复制日志", "Copy")), "ghost")
        cp_btn.setFixedHeight(24)
        cp_btn.clicked.connect(
            lambda: self._copy_text(
                "\n".join(self.vm.live_console_lines),
                tr("已复制全部运行日志到剪贴板。", "Copied all run logs to clipboard."),
            )
        )
        bl.addWidget(cp_btn)

        clr_btn = set_btn_role(QPushButton(tr("清空", "Clear")), "ghost")
        clr_btn.setFixedHeight(24)
        clr_btn.clicked.connect(self.vm.clear_console_lines)
        bl.addWidget(clr_btn)

        self.toggle_log_btn = QPushButton(tr("▲ 运行日志", "▲ Logs"))
        self.toggle_log_btn.setFixedHeight(24)
        self.toggle_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_log_btn.clicked.connect(self._toggle_bottom_log)
        bl.addWidget(self.toggle_log_btn)

        parent_vbox.addWidget(self.bottom_log_bar)

    # ═══════════════════════════════════════════════════════════════════════════
    # LANGUAGE SWITCHING & THEME
    # ═══════════════════════════════════════════════════════════════════════════

    def _on_language_changed(self) -> None:
        """Rebuild the UI central widget live while preserving transient UI state."""
        well_paths = {
            "video_first_well": getattr(self.video_first_well, "_file_path", None),
            "video_last_well": getattr(self.video_last_well, "_file_path", None),
            "vlm_img1_well": getattr(self.vlm_img1_well, "_file_path", None),
            "vlm_img2_well": getattr(self.vlm_img2_well, "_file_path", None),
            "img_ref1_well": getattr(self.img_ref1_well, "_file_path", None),
            "img_ref2_well": getattr(self.img_ref2_well, "_file_path", None),
        }
        show_log = self._show_bottom_log
        oauth_txt = self.oauth_input.text()
        hf_tok_txt = self.hf_token_input.text()
        cfy_src_txt = self.cfy_src_input.text()
        cfy_fn_txt = self.cfy_fname_input.text()
        cfy_sub_val = self.cfy_subfolder_combo.currentData() or self.cfy_subfolder_combo.currentText()
        llm_txt = (
            self.vm.visual_prompt
            if self.vm.active_model_spec.modality == ModelModality.LLM_VLM
            else self.llm_prompt_edit.toPlainText()
        )
        api_key_txt = self.api_key_input.text()
        claude_proj_txt = self.claude_proj_input.text()
        gw_port_val = self.local_gw_port_spin.value()
        shards_expanded = bool(getattr(self.shards_box, "_expanded", False))
        cur_media = self.vm.current_media_path

        self.media_preview.stop_video()

        # Reset all cached layout signatures so strings rebuild in the new language
        self._last_coresident_sig = None
        self._last_shards_sig = None
        self._last_modes_sig = None
        self._last_packs_sig = None
        self._last_cfy_out_sig = None
        self._last_model_grid_sig = None
        self._last_media_pills_sig = None

        self.setWindowTitle(
            tr(
                "OmniHub — 云端大显存 AI 编程与多模态创作工作台",
                "OmniHub — Cloud High-VRAM Coding & Multimodal AI Studio",
            )
        )

        new_central = self._build_root_shell()
        old_central = self.takeCentralWidget()
        self.setCentralWidget(new_central)
        if old_central is not None:
            old_central.deleteLater()

        self._show_bottom_log = show_log
        self.bottom_log_drawer.setVisible(show_log)

        self._syncing_ui = True
        self.oauth_input.setText(oauth_txt)
        self.hf_token_input.setText(hf_tok_txt)
        self.cfy_src_input.setText(cfy_src_txt)
        self.cfy_fname_input.setText(cfy_fn_txt)
        sub_idx = self.cfy_subfolder_combo.findData(cfy_sub_val)
        if sub_idx >= 0:
            self.cfy_subfolder_combo.setCurrentIndex(sub_idx)
        self.llm_prompt_edit.setPlainText(llm_txt)
        if api_key_txt:
            self.api_key_input.setText(api_key_txt)
        if claude_proj_txt:
            self.claude_proj_input.setText(claude_proj_txt)
        self.local_gw_port_spin.setValue(gw_port_val)
        self.shards_box.set_expanded(shards_expanded)
        self._syncing_ui = False

        for attr_name, fpath in well_paths.items():
            if fpath is not None and Path(fpath).exists():
                getattr(self, attr_name).load_from_file(Path(fpath))

        self._apply_theme()
        self._refresh_all_state()
        self._refresh_telemetry()
        self._refresh_console()
        self._refresh_chat_conversation()
        self._refresh_media_gallery()
        if cur_media is not None and cur_media.exists():
            el = self.vm.media_elapsed_map.get(cur_media.name)
            self.media_preview.load_media(cur_media, elapsed_seconds=el, auto_play=False)

    def _apply_theme(self) -> None:
        pal = self.palette_obj
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(pal))
        self.theme_btn.setText(tr("亮色", "Light") if pal.is_dark else tr("深色", "Dark"))
        self.theme_btn.setToolTip(tr("切换亮色 / 深色工作台主题", "Toggle Light / Dark studio theme"))
        for w in (self.chart_vram, self.chart_ram, self.chart_disk, self.chart_combined):
            w.set_palette_theme(pal)
        for well in (
            self.video_first_well,
            self.video_last_well,
            self.vlm_img1_well,
            self.vlm_img2_well,
            self.img_ref1_well,
            self.img_ref2_well,
        ):
            well.set_palette_theme(pal)
        self.media_preview.set_palette_theme(pal)
        self._refresh_all_state()
        self._refresh_chat_conversation()
        self._refresh_console()

    # ═══════════════════════════════════════════════════════════════════════════
    # UI REFRESH & SIGNAL HANDLERS
    # ═══════════════════════════════════════════════════════════════════════════

    def open_onboarding_guide(self, step: int = 0) -> None:
        dlg = ColabGuideDialog(self.vm, initial_step=step, parent=self)
        dlg.exec()

    def _toggle_bottom_log(self) -> None:
        self._show_bottom_log = not self._show_bottom_log
        self.bottom_log_drawer.setVisible(self._show_bottom_log)
        self._refresh_bottom_log_bar()

    def _submit_oauth_code(self) -> None:
        self.vm.submit_google_oauth_code(self.oauth_input.text())
        self.oauth_input.clear()

    def _cancel_oauth_code(self) -> None:
        self.vm.show_oauth_code_input = False
        self.oauth_input.clear()
        self._refresh_all_state()

    def _on_gpu_combo_changed(self, idx: int) -> None:
        if self._syncing_ui:
            return
        val = self.gpu_combo.itemData(idx)
        if val:
            self.vm.set_wake_gpu_choice(str(val))

    def _on_connect_clicked(self) -> None:
        self.vm.set_colab_server_url(self.url_input.text())
        self.vm.check_colab_status(silent=False)

    def _on_idle_combo_changed(self, idx: int) -> None:
        if self._syncing_ui:
            return
        mins = self.idle_combo.itemData(idx)
        if mins is not None:
            self.vm.update_idle_timeout_config(int(mins))

    def _confirm_release_all_vms(self) -> None:
        ans = QMessageBox.question(
            self,
            tr("释放所有 Colab 实例？", "Release All Colab Runtimes?"),
            tr(
                "账号下所有运行中的 Colab GPU 实例将被销毁，计费立即归零。\n确认立即释放吗？",
                "All active Colab GPU runtimes on your account will be terminated and billing will stop immediately.\nConfirm release now?",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.vm.disconnect_remote_colab()

    def _on_hf_token_edited(self) -> None:
        self.vm.hf_token = self.hf_token_input.text().strip()
        self.vm._save_setting("hfToken", self.vm.hf_token)

    def _on_offline_quick_action(self) -> None:
        if self.vm.cli_logged_in:
            self.vm.wake_colab_headless()
        elif self.vm.normalized_base_url:
            self.vm.check_colab_status(silent=False)
        else:
            self.open_onboarding_guide(0)

    def _on_comfy_side_primary(self) -> None:
        if self.vm.comfy_running and self.vm.comfy_public_url:
            webbrowser.open(self.vm.comfy_public_url)
        else:
            self.vm.start_comfyui(force_restart=False, auto_open_browser=True)

    def _open_comfy_browser(self) -> None:
        if self.vm.comfy_public_url:
            webbrowser.open(self.vm.comfy_public_url)

    def _copy_comfy_url(self) -> None:
        if self.vm.comfy_public_url:
            self._copy_text(
                self.vm.comfy_public_url,
                tr("已复制 ComfyUI 公网画布地址到剪贴板。", "Copied ComfyUI public canvas URL to clipboard."),
            )

    def _on_comfy_custom_dl(self) -> None:
        sf = str(self.cfy_subfolder_combo.currentData() or "diffusion_models")
        self.vm.download_comfy_weight(self.cfy_src_input.text(), self.cfy_fname_input.text(), sf)

    def _on_vid_res_changed(self, idx: int) -> None:
        if 0 <= idx < len(VIDEO_RESOLUTIONS):
            self.vm.selected_video_res = VIDEO_RESOLUTIONS[idx]

    def _on_vid_frames_changed(self, val: int) -> None:
        snapped = snap_video_frames(val)
        self.vm.num_frames = snapped
        self.vid_frames_lbl.setText(
            tr(f"{snapped} 帧 · 约 {snapped / 24.0:.1f} 秒", f"{snapped} frames · ~{snapped / 24.0:.1f}s")
        )

    def _on_vid_steps_changed(self, val: int) -> None:
        snapped = max(10, min(60, int(round(val / 5.0)) * 5))
        self.vm.inference_steps = snapped
        self.vid_steps_lbl.setText(tr(f"{snapped} 步", f"{snapped} steps"))

    def _on_img_res_changed(self, idx: int) -> None:
        if 0 <= idx < len(IMAGE_RESOLUTIONS):
            self.vm.selected_image_res = IMAGE_RESOLUTIONS[idx]

    def _on_img_steps_changed(self, val: int) -> None:
        self.vm.inference_steps = int(val)
        self.img_steps_lbl.setText(tr(f"{val} 步", f"{val} steps"))

    def _on_denoise_changed(self, val: int) -> None:
        d = val / 100.0
        self.vm.denoising_strength = d
        self.denoise_lbl.setText(f"{d:.2f}")

    def _sync_rand_seed(self, checked: bool) -> None:
        self.vm.randomize_seed = checked
        if not self._syncing_ui:
            self._syncing_ui = True
            self.vid_rand_chk.setChecked(checked)
            self.img_rand_chk.setChecked(checked)
            self._syncing_ui = False

    def _set_batch_count(self, cnt: int) -> None:
        self.vm.batch_count = cnt
        self._refresh_batch_buttons()

    def _on_thinking_toggled(self, checked: bool) -> None:
        if self._syncing_ui:
            return
        self.vm.set_enable_thinking(checked)

    def _on_ctx_slider_preview(self, val: int) -> None:
        if self._syncing_ui:
            return
        snapped = max(4, min(256, int(round(val / 4.0)) * 4))
        self._syncing_ui = True
        self.ctx_spin.setValue(snapped)
        self._syncing_ui = False
        self.vm.set_context_length_k(snapped, sync_remote=False)

    def _on_ctx_changed(self, val: int, sync_remote: bool) -> None:
        if self._syncing_ui:
            return
        self._syncing_ui = True
        self.ctx_slider.setValue(val)
        self._syncing_ui = False
        self.vm.set_context_length_k(val, sync_remote=sync_remote)

    def _on_max_tokens_changed(self, val: int) -> None:
        snapped = max(1024, min(65536, int(round(val / 512.0)) * 512))
        self.vm.max_new_tokens = snapped
        self.max_tok_lbl.setText(str(snapped))

    def _on_temp_changed(self, val: int) -> None:
        t = val / 100.0
        self.vm.temperature = t
        self.temp_lbl.setText(f"{t:.2f} · Top-P {self.vm.top_p:.2f} · Top-K 20")

    def _on_vid_visual_edited(self) -> None:
        if not self._syncing_ui:
            self.vm.visual_prompt = self.vid_visual_edit.toPlainText()

    def _on_img_visual_edited(self) -> None:
        if not self._syncing_ui:
            self.vm.visual_prompt = self.img_visual_edit.toPlainText()

    def _on_llm_prompt_edited(self) -> None:
        if not self._syncing_ui:
            self.vm.visual_prompt = self.llm_prompt_edit.toPlainText()

    def _clear_chat_history(self) -> None:
        self.vm.chat_history.clear()
        self._refresh_chat_conversation()

    def _sync_api_key_clicked(self) -> None:
        self.vm.sync_api_key_to_colab(self.api_key_input.text())
        self.vm.status_message = tr(
            "API 密钥已同步更新至 Colab 云端网关。",
            "API Key synced to cloud Colab gateway.",
        )
        self._refresh_all_state()

    def _regen_api_key_clicked(self) -> None:
        self.vm.regenerate_api_key()
        self.api_key_input.setText(self.vm.api_access_key)
        self._refresh_all_state()

    def _copy_text(self, text: str, tip: str) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self.vm.status_message = tip
        self.log_status_lbl.setText(tip)

    def _trigger_generate(self) -> None:
        # Only trigger generation when user is in Media Studio page
        if self.vm.active_nav_page != "media_studio":
            return
        spec = self.vm.active_model_spec
        if spec.modality == ModelModality.COMFY_UI:
            return

        first_b64: Optional[str] = None
        last_b64: Optional[str] = None
        if spec.modality in (ModelModality.VIDEO_AUDIO, ModelModality.VIDEO):
            self.vm.visual_prompt = self.vid_visual_edit.toPlainText()
            if self.vm.task_mode_id == "fl2va":
                first_b64 = self.video_first_well.to_jpeg_base64()
                last_b64 = self.video_last_well.to_jpeg_base64()
        elif spec.modality == ModelModality.LLM_VLM:
            self.vm.visual_prompt = self.llm_prompt_edit.toPlainText()
            if self.vm.task_mode_id == "vlm":
                first_b64 = self.vlm_img1_well.to_jpeg_base64()
                last_b64 = self.vlm_img2_well.to_jpeg_base64()
        elif spec.modality == ModelModality.IMAGE:
            self.vm.visual_prompt = self.img_visual_edit.toPlainText()
            if self.vm.task_mode_id == "i2i_edit":
                first_b64 = self.img_ref1_well.to_jpeg_base64()
                if spec.id == "qwen_image_21":
                    last_b64 = self.img_ref2_well.to_jpeg_base64()

        self.vm.start_generation(first_frame_b64=first_b64, last_frame_b64=last_b64)
        if spec.modality == ModelModality.LLM_VLM and not self.vm.visual_prompt:
            self._syncing_ui = True
            self.llm_prompt_edit.clear()
            self._syncing_ui = False

    # ─── Master State Refresh ────────────────────────────────────────────────

    def _refresh_all_state(self) -> None:
        self._syncing_ui = True
        pal = self.palette_obj

        # 1. Global Top Bar Status Pill & Gateway Indicator
        if self.vm.is_connected:
            self.top_status_dot.set_color("#10B981")
            vram_txt = (
                f"{self.vm.vram_used_gb:.0f}/{self.vm.vram_total_gb:.0f}G"
                if self.vm.vram_total_gb > 0
                else "--"
            )
            loaded_cnt = len(self.vm.loaded_model_ids)
            loaded_txt = (
                f"{self.vm.active_model_spec.name}"
                if loaded_cnt <= 1 and self.vm.is_selected_model_loaded_in_vram
                else (
                    tr(f"显存 {loaded_cnt} 模型", f"{loaded_cnt} Loaded")
                    if loaded_cnt > 0
                    else tr("空载", "Idle")
                )
            )
            self.top_status_lbl.setText(
                f"{self.vm.gpu_name} · VRAM {vram_txt} · {loaded_txt} · {self.vm.display_remaining_cu:.1f} CU"
            )
        else:
            self.top_status_dot.set_color("#64748B")
            acct = self.vm.display_account_label if self.vm.cli_logged_in else tr("未登录", "Unbound")
            self.top_status_lbl.setText(
                tr(f"离线 ({acct}) · 预计余额 {self.vm.display_remaining_cu:.1f} CU", f"Offline ({acct}) · {self.vm.display_remaining_cu:.1f} CU")
            )

        if self.vm.local_gateway_running:
            self.top_gw_btn.setText(tr(f"● 网关 :{self.vm.local_gateway_port}", f"● GW :{self.vm.local_gateway_port}"))
            self.top_gw_btn.setStyleSheet(
                "QPushButton { background-color: rgba(16,185,129,0.14); color: #10B981; "
                "border: 1px solid rgba(16,185,129,0.4); border-radius: 6px; font-weight: 700; font-size: 11px; padding: 2px 8px; }"
            )
        else:
            self.top_gw_btn.setText(tr(f"○ 网关 :{self.vm.local_gateway_port}", f"○ GW :{self.vm.local_gateway_port}"))
            self.top_gw_btn.setStyleSheet(
                f"QPushButton {{ background-color: {pal.input_fill}; color: {pal.text_secondary}; "
                f"border: 1px solid {pal.card_border}; border-radius: 6px; font-size: 11px; padding: 2px 8px; }}"
            )

        self.top_release_btn.setVisible(self.vm.is_connected or self.vm.active_vm_count > 0)
        self.top_release_btn.setEnabled(not self.vm.is_releasing_colab)

        # 2. Left Navigation Rail Active Styling + Bottom Summary
        cur_nav = self.vm.active_nav_page
        if cur_nav not in NAV_PAGE_ORDER:
            cur_nav = "cloud_models"
        for pid, btn in self._nav_btns.items():
            if pid == cur_nav:
                btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 6px 12px; font-weight: 700; font-size: 12px; "
                    f"background-color: {pal.accent_blue}; color: #FFFFFF; border: none; border-radius: 8px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 6px 12px; font-weight: 500; font-size: 12px; "
                    f"background-color: transparent; color: {pal.text_primary}; border: 1px solid transparent; border-radius: 8px; }}"
                    f"QPushButton:hover {{ background-color: {pal.hover_fill}; }}"
                )

        if self.vm.loaded_model_ids:
            names = [
                MODEL_SPEC_MAP[mid].name if mid in MODEL_SPEC_MAP else mid
                for mid in self.vm.loaded_model_ids[:2]
            ]
            more = f" +{len(self.vm.loaded_model_ids) - 2}" if len(self.vm.loaded_model_ids) > 2 else ""
            self.nav_vram_summary_lbl.setText(", ".join(names) + more)
            self.nav_vram_summary_lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #10B981;")
            self.nav_goto_ws_btn.setEnabled(True)
        else:
            self.nav_vram_summary_lbl.setText(tr("暂无显存驻留模型", "No model loaded in VRAM"))
            self.nav_vram_summary_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
            self.nav_goto_ws_btn.setEnabled(True)

        self.nav_gw_lbl.setText(
            tr(f"本地端口 :{self.vm.local_gateway_port} 运行中", f"Local :{self.vm.local_gateway_port} active")
            if self.vm.local_gateway_running
            else tr(f"本地端口 :{self.vm.local_gateway_port} 未启", f"Local :{self.vm.local_gateway_port} stopped")
        )

        # 3. Switch Active Page in Main Stack
        page_idx = NAV_PAGE_ORDER.index(cur_nav)
        if self.main_page_stack.currentIndex() != page_idx:
            self.main_page_stack.setCurrentIndex(page_idx)

        # 4. Refresh All 4 Pages cleanly
        self._refresh_cloud_models_page()
        self._refresh_api_gateway_cards()
        self._refresh_media_studio_page()
        self._refresh_comfyui_studio_cards()

        # 5. Bottom Log Bar
        self._refresh_bottom_log_bar()

        self._syncing_ui = False

    def _refresh_bottom_log_bar(self) -> None:
        self.log_status_lbl.setText(self.vm.status_message)
        self.log_status_lbl.setToolTip(self.vm.status_message)

        busy_any = (
            self.vm.is_generating
            or self.vm.is_downloading_weights
            or self.vm.is_loading_model
            or self.vm.comfy_starting
            or self.vm.comfy_downloading_weight
            or bool(self.vm.comfy_installing_pack_id)
        )
        if busy_any:
            self.bot_status_dot.set_color("#3B82F6")
            self.log_pill.setText(tr("执行中", "Busy"))
            self.log_pill.set_badge_style("#2563EB", "rgba(59,130,246,0.16)")
            pct = max(
                int(self.vm.progress_value * 100),
                int(self.vm.model_task_progress * 100),
                int(self.vm.comfy_progress * 100),
            )
            self.log_task_prog.setVisible(True)
            self.log_task_prog.setValue(pct)
        else:
            self.bot_status_dot.set_color("#10B981" if self.vm.is_connected else "#64748B")
            self.log_pill.setText(tr(f"{len(self.vm.live_console_lines)} 行", f"{len(self.vm.live_console_lines)}L"))
            self.log_pill.set_badge_style("#64748B", "rgba(148,163,184,0.16)")
            self.log_task_prog.setVisible(False)

        self.toggle_log_btn.setText(
            tr("▼ 收起日志", "▼ Hide Logs") if self._show_bottom_log else tr("▲ 运行日志", "▲ Run Logs")
        )

    def _update_gen_bar(self, prefix: str, idle_label: str) -> None:
        gen_btn: QPushButton = getattr(self, f"{prefix}_gen_btn")
        stop_btn: QPushButton = getattr(self, f"{prefix}_stop_btn")
        prog: QProgressBar = getattr(self, f"{prefix}_prog_bar")
        if self.vm.is_generating:
            pct = int(self.vm.progress_value * 100)
            gen_btn.setText(
                tr(
                    f"正在云端推理中... {pct}% · 已用时 {format_duration(self.vm.current_job_elapsed)}",
                    f"Inferring on Cloud... {pct}% · Elapsed {format_duration(self.vm.current_job_elapsed)}",
                )
            )
            gen_btn.setEnabled(False)
            stop_btn.setEnabled(True)
            prog.setVisible(True)
            prog.setValue(pct)
        else:
            gen_btn.setText(idle_label)
            gen_btn.setEnabled(True)
            stop_btn.setEnabled(False)
            prog.setVisible(False)

    def _refresh_batch_buttons(self) -> None:
        pal = self.palette_obj
        for btns in (self._vid_batch_btns, self._img_batch_btns):
            for n, b in btns.items():
                if n == self.vm.batch_count:
                    b.setStyleSheet(
                        f"background-color: {pal.accent_blue}; color: #FFFFFF; font-weight: 700; border-radius: 5px;"
                    )
                else:
                    b.setStyleSheet("")

    def _rebuild_preset_menu(self) -> None:
        self.preset_menu.clear()
        mod = self.vm.active_model_spec.modality
        matching = [t for t in PRESET_TEMPLATES if t.modality == mod]
        if not matching:
            matching = PRESET_TEMPLATES
        for tpl in matching:
            act = QAction(tpl.title, self)
            act.triggered.connect(lambda _c=False, tp=tpl: self._apply_preset_template(tp))
            self.preset_menu.addAction(act)

    def _apply_preset_template(self, tpl) -> None:
        self._syncing_ui = True
        self.vm.visual_prompt = tpl.visual
        self.vm.soundscape_prompt = tpl.soundscape
        self.vm.music_prompt = tpl.music
        self.vid_visual_edit.setPlainText(tpl.visual)
        self.vid_sound_edit.setPlainText(tpl.soundscape)
        self.vid_music_edit.setPlainText(tpl.music)
        self.img_visual_edit.setPlainText(tpl.visual)
        self.llm_prompt_edit.setPlainText(tpl.visual)
        self._syncing_ui = False
        self.vm.status_message = tr(f"已填入示例提示词：{tpl.title}", f"Applied preset template: {tpl.title}")
        self.log_status_lbl.setText(self.vm.status_message)

    def _rebuild_coresident_strip(self) -> None:
        sig = (
            get_lang(),
            tuple(self.vm.loaded_model_ids),
            tuple((d.id, d.name, d.vram_gb) for d in self.vm.loaded_models_detail),
        )
        if sig == self._last_coresident_sig:
            return
        self._last_coresident_sig = sig
        self._clear_layout(self.coresident_lay)

        details = self.vm.loaded_models_detail
        if not details and not self.vm.loaded_model_ids:
            self.coresident_box.setVisible(False)
            return

        self.coresident_box.setVisible(True)
        hdr = QHBoxLayout()
        lbl = QLabel(
            tr(
                f"显存常驻模型 ({len(self.vm.loaded_model_ids)})",
                f"Co-Resident in VRAM ({len(self.vm.loaded_model_ids)})",
            )
        )
        lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #10B981;")
        hdr.addWidget(lbl, 1)
        if len(self.vm.loaded_model_ids) >= 2:
            ua = set_btn_role(QPushButton(tr("全部卸载", "Unload All")), "ghost")
            ua.setStyleSheet("font-size: 10.5px; color: #F87171;")
            ua.clicked.connect(lambda: self.vm.unload_model_from_vram("all"))
            hdr.addWidget(ua)
        self.coresident_lay.addLayout(hdr)

        items_to_show = (
            [(d.id, d.name, f"{d.vram_gb:.1f}G" if d.vram_gb else "") for d in details]
            if details
            else [(mid, MODEL_SPEC_MAP[mid].name if mid in MODEL_SPEC_MAP else mid, "") for mid in self.vm.loaded_model_ids]
        )
        for mid, mname, vtxt in items_to_show:
            r = QHBoxLayout()
            r.setSpacing(4)
            info = f"{mname}" + (f" ({vtxt})" if vtxt else "")
            il = QLabel(info)
            il.setStyleSheet("font-size: 11px;")
            r.addWidget(il, 1)
            xb = set_btn_role(QPushButton(tr("卸载", "Unload")), "ghost")
            xb.setFixedHeight(22)
            xb.clicked.connect(lambda _c=False, m=mid: self.vm.unload_model_from_vram(m))
            r.addWidget(xb)
            self.coresident_lay.addLayout(r)

    def _rebuild_shards_list(self) -> None:
        self.shards_box.set_title(
            tr(f"查看权重分片 ({len(self.vm.model_files)})", f"View Weight Shards ({len(self.vm.model_files)})")
        )
        sig = (
            get_lang(),
            self.vm.selected_model_id,
            tuple((f.name, f.exists, round(f.size_gb, 2), f.desc) for f in self.vm.model_files),
        )
        if sig == self._last_shards_sig:
            return
        self._last_shards_sig = sig
        self._clear_layout(self.shards_list_lay)
        for f in self.vm.model_files:
            mark = tr("[已就绪]", "[Ready]") if f.exists else tr("[未下载]", "[Missing]")
            color = "#059669" if f.exists else "#64748B"
            sz = (
                f"{f.size_gb:.1f}G"
                if f.exists and f.size_gb > 0
                else (tr("已就绪", "Ready") if f.exists else tr("未下", "Missing"))
            )
            short_name = Path(f.name).name
            lbl = QLabel(f"{mark} {short_name}  ({sz})")
            if f.desc:
                lbl.setToolTip(f.desc)
            lbl.setStyleSheet(f"font-family: Consolas, monospace; font-size: 10.5px; color: {color};")
            self.shards_list_lay.addWidget(lbl)
        self.shards_list_lay.addStretch(1)

    def _rebuild_mode_radio_cards(self) -> None:
        sig = (get_lang(), self.vm.selected_model_id, self.vm.task_mode_id, self.vm.dark_mode)
        if sig == self._last_modes_sig:
            return
        self._last_modes_sig = sig
        self._clear_layout(self.mode_buttons_row)
        pal = self.palette_obj
        for m in self.vm.active_model_spec.modes:
            is_cur = m.id == self.vm.task_mode_id
            card = ModeRadioCard(
                glyph=icon_glyph(m.icon),
                title=m.title,
                subtitle=m.subtitle,
                selected=is_cur,
                pal=pal,
            )
            card.clicked.connect(lambda mid=m.id: self.vm.set_task_mode(mid))
            self.mode_buttons_row.addWidget(card, 1)

    # ─── Telemetry, Console, Chat & Local Gallery Refreshers ─────────────────

    def _refresh_telemetry(self) -> None:
        pal = self.palette_obj
        v_col = metric_threshold_color("vram", self.vm.vram_free_gb, pal.metric_vram)
        r_col = metric_threshold_color("ram", self.vm.ram_free_gb, pal.metric_ram)
        d_col = metric_threshold_color("disk", self.vm.disk_free_gb, pal.metric_disk)

        if self.vm.combined_chart_mode:
            self.chart_mode_btn.setText(tr("分项", "Split"))
            self.charts_stack.setCurrentIndex(1)
            self.chart_combined.update_all(
                [
                    (tr("显存", "VRAM"), self.vm.vram_history_pct, self.vm.vram_used_gb, self.vm.vram_total_gb, v_col),
                    (tr("内存", "RAM"), self.vm.ram_history_pct, self.vm.ram_used_gb, self.vm.ram_total_gb, r_col),
                    (tr("磁盘", "Disk"), self.vm.disk_history_pct, self.vm.disk_used_gb, self.vm.disk_total_gb, d_col),
                ]
            )
        else:
            self.chart_mode_btn.setText(tr("同屏", "Overlay"))
            self.charts_stack.setCurrentIndex(0)
            self.chart_vram.update_metric(self.vm.vram_history_pct, self.vm.vram_used_gb, self.vm.vram_total_gb, v_col)
            self.chart_ram.update_metric(self.vm.ram_history_pct, self.vm.ram_used_gb, self.vm.ram_total_gb, r_col)
            self.chart_disk.update_metric(self.vm.disk_history_pct, self.vm.disk_used_gb, self.vm.disk_total_gb, d_col)

        parts = []
        if self.vm.shm_total_gb >= 1.0:
            parts.append(
                tr(
                    f"内存盘可用 {self.vm.shm_free_gb:.1f}/{self.vm.shm_total_gb:.0f}G",
                    f"RAM Disk Free {self.vm.shm_free_gb:.1f}/{self.vm.shm_total_gb:.0f}G",
                )
            )
        if self.vm.drive_total_gb > 0:
            parts.append(
                tr(
                    f"云盘可用 {self.vm.drive_free_gb:.1f}G",
                    f"Drive Free {self.vm.drive_free_gb:.1f}G",
                )
            )
        if parts:
            self.storage_footer_lbl.setText(" · ".join(parts))
            self.storage_footer_lbl.setVisible(True)
        else:
            self.storage_footer_lbl.setVisible(False)

    def _refresh_console(self) -> None:
        is_dark = self.vm.dark_mode
        html_lines = []
        for ln in self.vm.live_console_lines:
            esc = html.escape(ln)
            if any(k in ln for k in ("失败", "错误", "异常", "ERROR", "Error", "error:", "Failed", "failed")):
                col = "#FA7575" if is_dark else "#DC2626"
            elif "───" in ln:
                col = "#75CCFA" if is_dark else "#0284C7"
            elif any(k in ln for k in ("%", "已装载", "成功", "完成", "Loaded", "Success", "Complete", "complete", "ready.")):
                col = "#59EB8C" if is_dark else "#059669"
            else:
                col = "#DEDEDE" if is_dark else "#1E293B"
            html_lines.append(f'<div style="color:{col}; margin-bottom:2px; white-space:pre-wrap;">{esc}</div>')
        self.terminal_view.setHtml("".join(html_lines))
        sb = self.terminal_view.verticalScrollBar()
        sb.setValue(sb.maximum())
        self._refresh_bottom_log_bar()

    def _refresh_chat_conversation(self) -> None:
        self._clear_layout(self.chat_turns_container)
        if not self.vm.chat_history:
            empty = QLabel(
                tr(
                    "尚无对话记录。输入问题或拖入图片后按 Ctrl+Enter 即可开始推理。",
                    "No conversation yet. Enter a prompt or drop an image and press Ctrl+Enter to start reasoning.",
                )
            )
            empty.setStyleSheet("color: #64748B; font-size: 12px; padding: 14px;")
            self.chat_turns_container.addWidget(empty)
            return

        is_dark = self.vm.dark_mode
        user_col = "#60A5FA" if is_dark else "#2563EB"
        asst_col = "#34D399" if is_dark else "#059669"
        for turn in self.vm.chat_history:
            box = QFrame()
            box.setObjectName("SubtlePanel")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(6)

            hdr = QHBoxLayout()
            if turn.role == "user":
                rl = QLabel(tr("提问", "You"))
                rl.setStyleSheet(f"font-weight: 700; color: {user_col}; font-size: 12px;")
                hdr.addWidget(rl)
                if turn.has_image:
                    hdr.addWidget(
                        PillBadge(tr("附带视觉图像", "With Image"), fg="#059669", bg="rgba(16,185,129,0.14)")
                    )
                hdr.addStretch(1)
            else:
                rl = QLabel(f"{self.vm.active_model_spec.name}")
                rl.setStyleSheet(f"font-weight: 700; color: {asst_col}; font-size: 12px;")
                hdr.addWidget(rl)
                hdr.addStretch(1)
                cp = set_btn_role(QPushButton(tr("复制回复", "Copy Reply")), "ghost")
                cp.setStyleSheet("font-size: 11px;")
                cp.clicked.connect(
                    lambda _c=False, txt=turn.content: self._copy_text(
                        txt,
                        tr("已复制模型回复到剪贴板。", "Copied model reply to clipboard."),
                    )
                )
                hdr.addWidget(cp)
            bl.addLayout(hdr)

            if turn.role == "assistant" and turn.thinking:
                think_box = CollapsibleBox(
                    tr(f"深度思考过程 ({len(turn.thinking)} 字)", f"Thinking Process ({len(turn.thinking)} chars)"),
                    expanded=(not bool(turn.content)),
                )
                th_lbl = QLabel(turn.thinking)
                th_lbl.setWordWrap(True)
                th_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                th_lbl.setStyleSheet("font-size: 11.5px; color: #64748B; padding: 4px;")
                think_box.content_layout.addWidget(th_lbl)
                bl.addWidget(think_box)

            content_txt = (
                turn.content
                if turn.content
                else (tr("正在思考与生成回复...", "Thinking & generating reply...") if turn.role == "assistant" else "")
            )
            c_lbl = QLabel(content_txt)
            c_lbl.setWordWrap(True)
            c_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            c_lbl.setStyleSheet("font-size: 12.5px; line-height: 1.45;")
            bl.addWidget(c_lbl)
            self.chat_turns_container.addWidget(box)

    def _refresh_media_gallery(self) -> None:
        self._clear_layout(self.local_gallery_lay)
        if not self.vm.local_media_items:
            empty = QLabel(tr("本地目录暂无历史作品", "No local outputs yet"))
            empty.setStyleSheet("color: #64748B; font-size: 11.5px; padding: 12px;")
            self.local_gallery_lay.addWidget(empty)
        else:
            for item in self.vm.local_media_items[:60]:
                ic = tr("[图]", "[Img]") if item.is_image else tr("[视]", "[Vid]")
                ts_str = datetime.fromtimestamp(item.created_ts).strftime("%m-%d %H:%M") if item.created_ts > 0 else ""
                el_str = f" · {format_duration(item.elapsed_seconds, compact=True)}" if item.elapsed_seconds else ""
                btn = QPushButton(f"{ic} {item.filename[:18]}\n{ts_str}{el_str}")
                btn.setFixedSize(172, 68)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet("QPushButton { text-align: left; padding: 6px 8px; font-size: 11px; border-radius: 7px; }")
                btn.setToolTip(item.filename)
                btn.clicked.connect(lambda _c=False, p=item.path: self.vm.select_local_media(p, auto_play=True))
                self.local_gallery_lay.addWidget(btn)
        self.local_gallery_lay.addStretch(1)

    def _on_media_selected(self, path_obj: object, elapsed_obj: object, auto_play: bool) -> None:
        p = path_obj if isinstance(path_obj, Path) else None
        el = float(elapsed_obj) if isinstance(elapsed_obj, (int, float)) else None
        self.media_preview.load_media(p, elapsed_seconds=el, auto_play=auto_play)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                OmniHubMainWindow._clear_layout(item.layout())
