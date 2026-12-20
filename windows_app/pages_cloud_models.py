"""
Page 0 ("1. Cloud & Models") for OmniHub Windows Client.
Clean 2-column dashboard separating operational runtime management (left)
from Open Model Center, weight shards, context window, and VRAM loading (right).
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFontMetrics, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from windows_app.models import (
    GPU_CHOICES,
    MODEL_SPEC_MAP,
    ModelModality,
    format_uptime_hms,
    get_idle_timeout_choices,
    get_lang,
    tr,
)
from windows_app.theme import metric_threshold_color
from windows_app.widgets import (
    AutoHeightStackedWidget,
    CollapsibleBox,
    CombinedTelemetryChartWidget,
    PillBadge,
    SingleMetricChartWidget,
    StatusDot,
    WorkspaceCard,
    set_btn_role,
)


class CloudModelsPageMixin:
    """Builds and refreshes Page 0: Cloud Runtime + Open Model Center."""

    def _build_cloud_models_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        canvas = QWidget()
        root = QHBoxLayout(canvas)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(16)

        # ── Left Column (430px): Runtime Connection + CU/Idle + Live Telemetry ──
        left_col = QWidget()
        left_col.setFixedWidth(430)
        l_lay = QVBoxLayout(left_col)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.setSpacing(14)

        l_lay.addWidget(self._build_runtime_connection_card())
        l_lay.addWidget(self._build_cu_idle_card())
        l_lay.addWidget(self._build_telemetry_card())
        l_lay.addStretch(1)
        root.addWidget(left_col)

        # ── Right Column (Expanding): Open Model Center + Weight/VRAM Controls ──
        right_col = QWidget()
        r_lay = QVBoxLayout(right_col)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.setSpacing(14)

        r_lay.addWidget(self._build_model_center_card())
        r_lay.addWidget(self._build_model_vram_control_card())
        r_lay.addStretch(1)
        root.addWidget(right_col, 1)

        scroll.setWidget(canvas)
        return scroll

    def _build_runtime_connection_card(self) -> WorkspaceCard:
        self.conn_badge = PillBadge(tr("离线", "Offline"), fg="#64748B", bg="rgba(148,163,184,0.16)")
        card = WorkspaceCard(
            tr("Colab 算力实例", "Colab Cloud Runtime"),
            tr("绑定 Google 账号后可一键无网页唤醒 GPU 实例，或直接粘贴已有隧道链接", "Bind Google account to 1-click wake a GPU runtime, or connect via an existing tunnel URL"),
            trailing=self.conn_badge,
        )

        # Account row
        acc_row = QHBoxLayout()
        acc_row.setSpacing(6)
        acc_lbl = QLabel(tr("Google 账号", "Google Account"))
        acc_lbl.setStyleSheet("color: #64748B; font-size: 11.5px;")
        acc_row.addWidget(acc_lbl)

        self.account_val_lbl = QLabel(tr("未绑定", "Not Linked"))
        self.account_val_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.account_val_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        acc_row.addWidget(self.account_val_lbl, 1)

        self.bind_btn = set_btn_role(QPushButton(tr("绑定账号", "Bind")), "primary")
        self.bind_btn.clicked.connect(lambda: self.vm.start_google_oauth_login(False))
        acc_row.addWidget(self.bind_btn)

        self.acc_refresh_btn = QPushButton(tr("刷新", "Refresh"))
        self.acc_refresh_btn.clicked.connect(self.vm.refresh_official_colab_account_usage)
        acc_row.addWidget(self.acc_refresh_btn)

        self.acc_menu_btn = QPushButton(tr("换号", "Account"))
        acc_menu = QMenu(self)
        act_switch = QAction(tr("切换 Google 账号...", "Switch Google Account..."), self)
        act_switch.triggered.connect(lambda: self.vm.start_google_oauth_login(True))
        act_logout = QAction(tr("退出当前账号", "Sign Out"), self)
        act_logout.triggered.connect(self.vm.logout_google_account)
        acc_menu.addAction(act_switch)
        acc_menu.addSeparator()
        acc_menu.addAction(act_logout)
        self.acc_menu_btn.setMenu(acc_menu)
        acc_row.addWidget(self.acc_menu_btn)
        card.body.addLayout(acc_row)

        # OAuth Code input
        self.oauth_box = QWidget()
        oa_lay = QHBoxLayout(self.oauth_box)
        oa_lay.setContentsMargins(0, 0, 0, 0)
        oa_lay.setSpacing(6)
        self.oauth_input = QLineEdit()
        self.oauth_input.setPlaceholderText(tr("粘贴浏览器显示的授权码", "Paste OAuth code from browser"))
        self.oauth_input.returnPressed.connect(self._submit_oauth_code)
        oa_lay.addWidget(self.oauth_input, 1)
        oa_ok = set_btn_role(QPushButton(tr("确认", "Submit")), "primary")
        oa_ok.clicked.connect(self._submit_oauth_code)
        oa_cancel = QPushButton(tr("取消", "Cancel"))
        oa_cancel.clicked.connect(self._cancel_oauth_code)
        oa_lay.addWidget(oa_ok)
        oa_lay.addWidget(oa_cancel)
        self.oauth_box.setVisible(False)
        card.body.addWidget(self.oauth_box)

        # GPU + Wake
        self.wake_row_widget = QWidget()
        wk_lay = QHBoxLayout(self.wake_row_widget)
        wk_lay.setContentsMargins(0, 0, 0, 0)
        wk_lay.setSpacing(8)
        self.gpu_combo = QComboBox()
        self.gpu_combo.setFixedWidth(150)
        for val, label in GPU_CHOICES:
            self.gpu_combo.addItem(label, val)
        self.gpu_combo.currentIndexChanged.connect(self._on_gpu_combo_changed)
        wk_lay.addWidget(self.gpu_combo)

        self.wake_btn = set_btn_role(QPushButton(tr("唤醒实例并部署", "Wake & Deploy")), "primary")
        self.wake_btn.setFixedHeight(32)
        self.wake_btn.clicked.connect(self.vm.wake_colab_headless)
        wk_lay.addWidget(self.wake_btn, 1)
        card.body.addWidget(self.wake_row_widget)

        # Server URL row
        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://xxxx.gradio.live")
        self.url_input.setStyleSheet("font-family: Consolas, monospace; font-size: 11.5px;")
        self.url_input.editingFinished.connect(lambda: self.vm.set_colab_server_url(self.url_input.text()))
        self.url_input.returnPressed.connect(self._on_connect_clicked)
        url_row.addWidget(self.url_input, 1)

        self.mask_eye_btn = QPushButton(tr("打码", "Mask"))
        self.mask_eye_btn.setFixedWidth(60)
        self.mask_eye_btn.setToolTip(
            tr("录屏/截图防泄密打码开关：隐藏公网隧道域名与账号邮箱", "Privacy mask: hide public tunnel URLs and email")
        )
        self.mask_eye_btn.clicked.connect(lambda: self.vm.set_mask_server_url(not self.vm.mask_server_url))
        url_row.addWidget(self.mask_eye_btn)

        self.connect_btn = QPushButton(tr("连接", "Connect"))
        self.connect_btn.clicked.connect(self._on_connect_clicked)
        url_row.addWidget(self.connect_btn)
        card.body.addLayout(url_row)

        # Admin password row
        auth_row = QHBoxLayout()
        auth_row.setSpacing(6)
        auth_lbl = QLabel(tr("管理账号: omnihub", "Admin: omnihub"))
        auth_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        auth_row.addWidget(auth_lbl)
        self.admin_input = QLineEdit()
        self.admin_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.admin_input.setPlaceholderText(tr("管理密码", "Management password"))
        self.admin_input.textEdited.connect(self.vm.set_admin_password)
        auth_row.addWidget(self.admin_input, 1)
        copy_admin = QPushButton(tr("复制密码", "Copy"))
        copy_admin.clicked.connect(
            lambda: self._copy_text(
                self.vm.admin_password,
                tr("已复制管理密码到剪贴板。", "Copied management password."),
            )
        )
        auth_row.addWidget(copy_admin)
        card.body.addLayout(auth_row)
        return card

    def _build_cu_idle_card(self) -> WorkspaceCard:
        card = WorkspaceCard(tr("算力额度与自动休眠", "Compute Units & Auto-Sleep"))

        metrics_frame = QFrame()
        metrics_frame.setObjectName("SubtlePanel")
        m_grid = QGridLayout(metrics_frame)
        m_grid.setContentsMargins(12, 9, 12, 9)
        m_grid.setHorizontalSpacing(10)
        m_grid.setVerticalSpacing(2)

        self.cu_title_lbl = QLabel(tr("账户余额", "CU Balance"))
        self.cu_title_lbl.setStyleSheet("font-size: 10.5px; color: #64748B;")
        burn_title = QLabel(tr("扣费速率", "Burn Rate"))
        burn_title.setStyleSheet("font-size: 10.5px; color: #64748B;")
        up_title = QLabel(tr("本次运行", "Session Uptime"))
        up_title.setStyleSheet("font-size: 10.5px; color: #64748B;")

        self.cu_val_lbl = QLabel("-- CU")
        self.cu_val_lbl.setStyleSheet("font-size: 13px; font-weight: 700; font-family: Consolas, monospace;")
        self.burn_val_lbl = QLabel("0.00 CU/h")
        self.burn_val_lbl.setStyleSheet("font-size: 13px; font-weight: 700; font-family: Consolas, monospace;")
        self.uptime_val_lbl = QLabel("00:00:00")
        self.uptime_val_lbl.setStyleSheet("font-size: 13px; font-weight: 700; font-family: Consolas, monospace;")

        m_grid.addWidget(self.cu_title_lbl, 0, 0)
        m_grid.addWidget(burn_title, 0, 1)
        m_grid.addWidget(up_title, 0, 2)
        m_grid.addWidget(self.cu_val_lbl, 1, 0)
        m_grid.addWidget(self.burn_val_lbl, 1, 1)
        m_grid.addWidget(self.uptime_val_lbl, 1, 2)
        card.body.addWidget(metrics_frame)

        idle_row = QHBoxLayout()
        idle_row.setSpacing(8)
        idle_lbl = QLabel(tr("闲置自动释放", "Idle Auto-Release"))
        idle_lbl.setStyleSheet("font-size: 11.5px; color: #64748B;")
        idle_row.addWidget(idle_lbl)
        self.idle_combo = QComboBox()
        for mins, txt in get_idle_timeout_choices():
            self.idle_combo.addItem(txt, mins)
        self.idle_combo.currentIndexChanged.connect(self._on_idle_combo_changed)
        idle_row.addWidget(self.idle_combo)
        idle_row.addStretch(1)
        self.release_all_btn = set_btn_role(QPushButton(tr("释放全部实例", "Release All")), "danger")
        self.release_all_btn.clicked.connect(self._confirm_release_all_vms)
        idle_row.addWidget(self.release_all_btn)
        card.body.addLayout(idle_row)

        self.idle_countdown_lbl = QLabel("")
        self.idle_countdown_lbl.setWordWrap(True)
        self.idle_countdown_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        card.body.addWidget(self.idle_countdown_lbl)
        return card

    def _build_telemetry_card(self) -> WorkspaceCard:
        hdr_tools = QWidget()
        ht_lay = QHBoxLayout(hdr_tools)
        ht_lay.setContentsMargins(0, 0, 0, 0)
        ht_lay.setSpacing(6)
        self.drive_pill = PillBadge(tr("云盘持久化", "Drive Synced"), fg="#10B981", bg="rgba(16,185,129,0.16)")
        self.drive_pill.setVisible(False)
        ht_lay.addWidget(self.drive_pill)
        self.chart_mode_btn = set_btn_role(QPushButton(tr("同屏", "Overlay")), "pill")
        self.chart_mode_btn.clicked.connect(lambda: self.vm.set_combined_chart_mode(not self.vm.combined_chart_mode))
        ht_lay.addWidget(self.chart_mode_btn)

        card = WorkspaceCard(tr("实时硬件监控", "Live Hardware Telemetry"), trailing=hdr_tools)

        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        self.hw_dot = StatusDot("#64748B", size=8)
        hw_row.addWidget(self.hw_dot)
        self.hw_gpu_lbl = QLabel(tr("尚未连接云端 GPU", "Cloud GPU Not Connected"))
        self.hw_gpu_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.hw_gpu_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600;")
        hw_row.addWidget(self.hw_gpu_lbl, 1)
        card.body.addLayout(hw_row)

        self.charts_stack = AutoHeightStackedWidget()
        sep_w = QWidget()
        sep_lay = QVBoxLayout(sep_w)
        sep_lay.setContentsMargins(0, 0, 0, 0)
        sep_lay.setSpacing(6)
        self.chart_vram = SingleMetricChartWidget(tr("GPU 显存", "GPU VRAM"), "#5487FA")
        self.chart_ram = SingleMetricChartWidget(tr("系统内存", "System RAM"), "#1AC287")
        self.chart_disk = SingleMetricChartWidget(tr("实例磁盘", "Runtime Disk"), "#0DBAE0")
        sep_lay.addWidget(self.chart_vram)
        sep_lay.addWidget(self.chart_ram)
        sep_lay.addWidget(self.chart_disk)
        self.charts_stack.addWidget(sep_w)

        self.chart_combined = CombinedTelemetryChartWidget()
        self.charts_stack.addWidget(self.chart_combined)
        card.body.addWidget(self.charts_stack)

        self.storage_footer_lbl = QLabel("")
        self.storage_footer_lbl.setStyleSheet("font-size: 10.5px; color: #64748B; font-family: Consolas, monospace;")
        self.storage_footer_lbl.setVisible(False)
        card.body.addWidget(self.storage_footer_lbl)
        return card

    def _build_model_center_card(self) -> WorkspaceCard:
        hdr_w = QWidget()
        hl = QHBoxLayout(hdr_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        self.model_center_badge = PillBadge("HF 9", fg="#60A5FA", bg="rgba(59,130,246,0.16)")
        hl.addWidget(self.model_center_badge)
        self.add_custom_model_btn = QPushButton(tr("+ 添加自定义 HF 模型", "+ Add Custom HF"))
        self.add_custom_model_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_custom_model_btn.clicked.connect(self._open_add_custom_model_dialog)
        hl.addWidget(self.add_custom_model_btn)

        card = WorkspaceCard(
            tr("开源模型中心", "Open Model Center"),
            tr("按场景筛选模型，点击卡片即可在下方查看分片、下载权重并装载至 GPU 显存", "Filter by category, select a model card to manage weights and load into GPU VRAM below"),
            trailing=hdr_w,
        )

        # Category filter bar
        cat_row = QHBoxLayout()
        cat_row.setSpacing(6)
        self._cat_filter_btns: Dict[str, QPushButton] = {}
        for cat_id, cat_lbl in (
            ("all", tr("全部模型", "All Models")),
            ("coding", tr("编程 Agent", "Coding Agents")),
            ("llm", tr("对话推理", "Chat & VLM")),
            ("image_video", tr("音画 / 节点", "Media & Comfy")),
        ):
            cb = QPushButton(cat_lbl)
            cb.setFixedHeight(28)
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.clicked.connect(lambda _c=False, cid=cat_id: self.vm.set_model_category_filter(cid))
            cat_row.addWidget(cb)
            self._cat_filter_btns[cat_id] = cb
        cat_row.addStretch(1)
        card.body.addLayout(cat_row)

        # 2-column model grid
        self._model_card_btns: Dict[str, QPushButton] = {}
        self.model_buttons_box = QWidget()
        self.model_buttons_grid = QGridLayout(self.model_buttons_box)
        self.model_buttons_grid.setContentsMargins(0, 0, 0, 0)
        self.model_buttons_grid.setHorizontalSpacing(10)
        self.model_buttons_grid.setVerticalSpacing(8)
        self.model_buttons_grid.setColumnStretch(0, 1)
        self.model_buttons_grid.setColumnStretch(1, 1)
        card.body.addWidget(self.model_buttons_box)

        # Co-residency strip
        self.coresident_box = QFrame()
        self.coresident_box.setObjectName("SubtlePanel")
        self.coresident_lay = QVBoxLayout(self.coresident_box)
        self.coresident_lay.setContentsMargins(10, 8, 10, 8)
        self.coresident_lay.setSpacing(4)
        self.coresident_box.setVisible(False)
        card.body.addWidget(self.coresident_box)
        return card

    def _build_model_vram_control_card(self) -> WorkspaceCard:
        hdr_w = QWidget()
        hl = QHBoxLayout(hdr_w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        self.mc_vram_pill = PillBadge(tr("待加载", "Not Loaded"), fg="#D97706", bg="rgba(245,158,11,0.14)")
        hl.addWidget(self.mc_vram_pill)
        self.mc_open_ws_btn = set_btn_role(
            QPushButton(tr("前往工作台使用 →", "Open Workspace →")), "success"
        )
        self.mc_open_ws_btn.clicked.connect(lambda: self.vm.navigate_to_model_workspace())
        hl.addWidget(self.mc_open_ws_btn)

        self.mc_detail_card = WorkspaceCard(
            tr("选中模型管理", "Selected Model Controls"),
            "",
            trailing=hdr_w,
        )

        self.model_ctrl_stack = AutoHeightStackedWidget()

        # Page 0: Standard Model Weight & VRAM Manager
        std_w = QWidget()
        std_lay = QVBoxLayout(std_w)
        std_lay.setContentsMargins(0, 0, 0, 0)
        std_lay.setSpacing(8)

        info_row = QHBoxLayout()
        info_row.setSpacing(12)
        info_row.addWidget(QLabel(tr("HF 仓库:", "HF Repo:")))
        self.repo_val_lbl = QLabel()
        self.repo_val_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11.5px; color: #64748B;")
        self.repo_val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_row.addWidget(self.repo_val_lbl, 1)
        info_row.addWidget(QLabel(tr("磁盘权重:", "Disk:")))
        self.weight_status_lbl = QLabel()
        self.weight_status_lbl.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        info_row.addWidget(self.weight_status_lbl)
        std_lay.addLayout(info_row)

        # Collapsible shard list
        self.shards_box = CollapsibleBox(tr("查看权重分片 (0)", "View Weight Shards (0)"), expanded=False)
        self.shards_scroll = QScrollArea()
        self.shards_scroll.setFixedHeight(110)
        self.shards_scroll.setWidgetResizable(True)
        self.shards_list_w = QWidget()
        self.shards_list_lay = QVBoxLayout(self.shards_list_w)
        self.shards_list_lay.setContentsMargins(2, 2, 2, 2)
        self.shards_list_lay.setSpacing(2)
        self.shards_scroll.setWidget(self.shards_list_w)
        self.shards_box.content_layout.addWidget(self.shards_scroll)
        std_lay.addWidget(self.shards_box)

        # Context window row (visible for LLM_VLM models right where loading happens)
        self.mc_ctx_box = QFrame()
        self.mc_ctx_box.setObjectName("SubtlePanel")
        ctx_lay = QVBoxLayout(self.mc_ctx_box)
        ctx_lay.setContentsMargins(10, 8, 10, 8)
        ctx_lay.setSpacing(6)
        ctx_hdr = QHBoxLayout()
        ctx_hdr.addWidget(QLabel(tr("上下文窗口 (装载进显存时生效，最高 256K)", "Context Window (applied on VRAM load, up to 256K)")))
        ctx_hdr.addStretch(1)
        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(4, 256)
        self.ctx_spin.setSingleStep(4)
        self.ctx_spin.setSuffix(" K")
        self.ctx_spin.setValue(self.vm.context_length_k)
        self.ctx_spin.valueChanged.connect(lambda v: self._on_ctx_changed(v, sync_remote=True))
        ctx_hdr.addWidget(self.ctx_spin)
        ctx_lay.addLayout(ctx_hdr)

        ctx_controls = QHBoxLayout()
        ctx_controls.setSpacing(8)
        self.ctx_slider = QSlider(Qt.Orientation.Horizontal)
        self.ctx_slider.setRange(4, 256)
        self.ctx_slider.setSingleStep(4)
        self.ctx_slider.setValue(self.vm.context_length_k)
        self.ctx_slider.sliderReleased.connect(lambda: self.vm.set_context_length_k(self.ctx_slider.value(), True))
        self.ctx_slider.valueChanged.connect(self._on_ctx_slider_preview)
        ctx_controls.addWidget(self.ctx_slider, 1)
        for kv in (16, 32, 64, 128, 256):
            cb = QPushButton(f"{kv}K")
            cb.setFixedHeight(24)
            cb.clicked.connect(lambda _c=False, k=kv: self.vm.set_context_length_k(k, True))
            ctx_controls.addWidget(cb)
        ctx_lay.addLayout(ctx_controls)
        std_lay.addWidget(self.mc_ctx_box)

        # HF Token row
        hf_row = QHBoxLayout()
        hf_lbl = QLabel("HF Token")
        hf_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        hf_row.addWidget(hf_lbl)
        self.hf_token_input = QLineEdit(self.vm.hf_token)
        self.hf_token_input.setPlaceholderText(tr("可选（仅下载受限 Gated 仓库时填写）", "Optional (only for gated HuggingFace repos)"))
        self.hf_token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.hf_token_input.editingFinished.connect(self._on_hf_token_edited)
        hf_row.addWidget(self.hf_token_input, 1)
        std_lay.addLayout(hf_row)

        self.kv_mismatch_lbl = QLabel("")
        self.kv_mismatch_lbl.setWordWrap(True)
        self.kv_mismatch_lbl.setStyleSheet("font-size: 11.5px; color: #F59E0B; font-weight: 600;")
        self.kv_mismatch_lbl.setVisible(False)
        std_lay.addWidget(self.kv_mismatch_lbl)

        self.offline_banner = QWidget()
        ob_lay = QHBoxLayout(self.offline_banner)
        ob_lay.setContentsMargins(0, 0, 0, 0)
        ob_lay.setSpacing(8)
        ob_txt = QLabel(tr("尚未连接云端 Colab GPU，请先在左侧绑定唤醒或连接隧道", "Cloud GPU offline — wake a runtime or connect on the left first"))
        ob_txt.setStyleSheet("color: #F59E0B; font-size: 11.5px;")
        ob_lay.addWidget(ob_txt, 1)
        self.offline_quick_btn = QPushButton(tr("一键唤醒", "1-Click Wake"))
        self.offline_quick_btn.clicked.connect(self._on_offline_quick_action)
        ob_lay.addWidget(self.offline_quick_btn)
        std_lay.addWidget(self.offline_banner)

        self.weight_prog_bar = QProgressBar()
        self.weight_prog_bar.setRange(0, 100)
        self.weight_prog_bar.setVisible(False)
        std_lay.addWidget(self.weight_prog_bar)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.dl_weights_btn = QPushButton(tr("下载权重", "Download Weights"))
        self.dl_weights_btn.setFixedHeight(36)
        self.dl_weights_btn.clicked.connect(self.vm.download_model_weights)
        act_row.addWidget(self.dl_weights_btn, 1)

        self.load_vram_btn = set_btn_role(QPushButton(tr("加载到显存", "Load to VRAM")), "primary")
        self.load_vram_btn.setFixedHeight(36)
        self.load_vram_btn.clicked.connect(self.vm.load_model_to_vram)
        act_row.addWidget(self.load_vram_btn, 2)

        self.eject_vram_btn = set_btn_role(QPushButton(tr("卸载", "Unload")), "danger")
        self.eject_vram_btn.setFixedHeight(36)
        self.eject_vram_btn.clicked.connect(lambda: self.vm.unload_model_from_vram(self.vm.selected_model_id))
        act_row.addWidget(self.eject_vram_btn)
        std_lay.addLayout(act_row)
        self.model_ctrl_stack.addWidget(std_w)

        # Page 1: ComfyUI Sidebar Mini Box
        cfy_w = QWidget()
        cfy_lay = QVBoxLayout(cfy_w)
        cfy_lay.setContentsMargins(0, 0, 0, 0)
        cfy_lay.setSpacing(8)
        st_row = QHBoxLayout()
        st_row.addWidget(QLabel(tr("ComfyUI 节点画布状态:", "ComfyUI Canvas Status:")))
        self.cfy_side_status_lbl = QLabel(tr("未启动", "Stopped"))
        self.cfy_side_status_lbl.setStyleSheet("font-weight: 700; font-size: 12px;")
        st_row.addWidget(self.cfy_side_status_lbl)
        st_row.addStretch(1)
        cfy_lay.addLayout(st_row)

        self.cfy_side_prog = QProgressBar()
        self.cfy_side_prog.setRange(0, 100)
        self.cfy_side_prog.setVisible(False)
        cfy_lay.addWidget(self.cfy_side_prog)

        cfy_btns = QHBoxLayout()
        cfy_btns.setSpacing(8)
        self.cfy_side_start_btn = set_btn_role(QPushButton(tr("启动 ComfyUI 画布", "Launch ComfyUI")), "primary")
        self.cfy_side_start_btn.setFixedHeight(36)
        self.cfy_side_start_btn.clicked.connect(self._on_comfy_side_primary)
        cfy_btns.addWidget(self.cfy_side_start_btn, 1)
        self.cfy_side_stop_btn = set_btn_role(QPushButton(tr("停止", "Stop")), "danger")
        self.cfy_side_stop_btn.setFixedHeight(36)
        self.cfy_side_stop_btn.clicked.connect(self.vm.stop_comfyui)
        cfy_btns.addWidget(self.cfy_side_stop_btn)
        cfy_lay.addLayout(cfy_btns)
        self.model_ctrl_stack.addWidget(cfy_w)

        self.mc_detail_card.body.addWidget(self.model_ctrl_stack)
        return self.mc_detail_card

    def _refresh_cloud_models_page(self) -> None:
        pal = self.palette_obj
        spec = self.vm.active_model_spec

        # 1. Runtime & Account
        if self.vm.is_connected:
            self.conn_badge.setText(tr("在线", "Online"))
            self.conn_badge.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
            self.hw_dot.set_color("#10B981")
            self.connect_btn.setText(tr("刷新", "Refresh"))
        else:
            self.conn_badge.setText(tr("离线", "Offline"))
            self.conn_badge.set_badge_style("#94A3B8", "rgba(148,163,184,0.16)")
            self.hw_dot.set_color("#64748B")
            self.connect_btn.setText(tr("连接", "Connect"))

        acct_txt = self.vm.display_account_label
        self.account_val_lbl.setToolTip(acct_txt)
        acct_w = max(90, (self.account_val_lbl.width() or 160) - 4)
        self.account_val_lbl.setText(
            QFontMetrics(self.account_val_lbl.font()).elidedText(acct_txt, Qt.TextElideMode.ElideMiddle, acct_w)
        )
        self.bind_btn.setVisible(not self.vm.cli_logged_in)
        self.acc_refresh_btn.setVisible(self.vm.cli_logged_in)
        self.acc_menu_btn.setVisible(self.vm.cli_logged_in)
        self.oauth_box.setVisible(self.vm.show_oauth_code_input)
        self.wake_row_widget.setVisible(self.vm.cli_logged_in)

        g_idx = self.gpu_combo.findData(self.vm.wake_gpu_choice)
        if g_idx >= 0:
            self.gpu_combo.setCurrentIndex(g_idx)
        self.wake_btn.setEnabled(not self.vm.is_waking_colab)
        self.wake_btn.setText(
            tr("唤醒部署中...", "Deploying...") if self.vm.is_waking_colab else tr("唤醒实例并部署", "Wake & Deploy")
        )

        if not self.url_input.hasFocus():
            self.url_input.setText(self.vm.colab_server_url)
        if self.admin_input.text() != self.vm.admin_password:
            self.admin_input.setText(self.vm.admin_password)
        self.url_input.setEchoMode(
            QLineEdit.EchoMode.Password if self.vm.mask_server_url else QLineEdit.EchoMode.Normal
        )
        self.url_input.setPlaceholderText(
            tr("已开启打码保护", "Privacy mask enabled") if self.vm.mask_server_url else "https://xxxx.gradio.live"
        )
        self.mask_eye_btn.setText(tr("已打码", "Masked") if self.vm.mask_server_url else tr("打码", "Mask"))

        self.hw_gpu_lbl.setText(self.vm.gpu_name)
        self.drive_pill.setVisible(self.vm.drive_persisted)

        # 2. CU Ledger & Idle
        self.cu_title_lbl.setText(
            tr("账户余额", "CU Balance") if self.vm.official_cu_balance is not None else tr("预计余额", "Est. Balance")
        )
        self.cu_val_lbl.setText(f"{self.vm.display_remaining_cu:.2f} CU")
        burn = self.vm.display_burn_rate
        self.burn_val_lbl.setText(f"{burn:.2f} CU/h")
        self.burn_val_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 700; font-family: Consolas, monospace; "
            f"color: {'#F59E0B' if burn > 0 else pal.text_primary};"
        )
        self.uptime_val_lbl.setText(format_uptime_hms(self.vm.uptime_seconds))

        idle_idx = self.idle_combo.findData(self.vm.idle_timeout_minutes)
        if idle_idx >= 0:
            self.idle_combo.setCurrentIndex(idle_idx)
        if self.vm.idle_timeout_minutes <= 0:
            self.idle_countdown_lbl.setText(
                tr("已关闭闲置自动休眠（请记得用完手动释放实例）", "Idle auto-release is Off (release runtime manually when done)")
            )
        elif self.vm.is_connected:
            rem = max(0, self.vm.idle_remaining_seconds)
            self.idle_countdown_lbl.setText(
                tr(f"{rem // 60}分{rem % 60:02d}秒无操作后自动释放实例", f"Auto-release in {rem // 60}m {rem % 60:02d}s if idle")
            )
        else:
            self.idle_countdown_lbl.setText(
                tr(
                    f"连接后超过 {self.vm.idle_timeout_minutes} 分钟闲置将自动释放实例",
                    f"Auto-release after {self.vm.idle_timeout_minutes} min of inactivity once connected",
                )
            )
        if self.vm.active_vm_count > 0:
            self.release_all_btn.setText(
                tr(f"释放实例 ({self.vm.active_vm_count} 运行中)", f"Release All ({self.vm.active_vm_count})")
            )
        else:
            self.release_all_btn.setText(tr("释放全部实例", "Release All"))
        self.release_all_btn.setEnabled(not self.vm.is_releasing_colab)

        # 3. Model Center Grid (fixed category filtering!)
        all_models = self.vm.all_available_models
        blue_fg = "#60A5FA" if pal.is_dark else "#2563EB"
        if len(self.vm.loaded_model_ids) > 1:
            self.model_center_badge.setText(
                tr(f"共驻 {len(self.vm.loaded_model_ids)} 模型", f"{len(self.vm.loaded_model_ids)} Co-Resident")
            )
            self.model_center_badge.set_badge_style("#059669", "rgba(16,185,129,0.14)")
        else:
            self.model_center_badge.setText(f"HF {len(all_models)}")
            self.model_center_badge.set_badge_style(blue_fg, "rgba(59,130,246,0.14)")

        for cat_id, cb in self._cat_filter_btns.items():
            if cat_id == self.vm.model_category_filter:
                cb.setStyleSheet(
                    f"QPushButton {{ font-size: 11.5px; font-weight: 700; padding: 4px 12px; border-radius: 14px; "
                    f"background-color: {pal.accent_blue}; color: #FFFFFF; border: none; }}"
                )
            else:
                cb.setStyleSheet(
                    f"QPushButton {{ font-size: 11.5px; padding: 4px 12px; border-radius: 14px; "
                    f"background-color: {pal.input_fill}; border: 1px solid {pal.card_border}; }}"
                )

        cur_filter = self.vm.model_category_filter

        def _matches_filter(m) -> bool:
            if cur_filter == "all":
                return True
            if cur_filter == "image_video":
                return m.category_tag in ("image_video", "comfy")
            return m.category_tag == cur_filter

        filtered_models = [m for m in all_models if _matches_filter(m)]
        grid_sig = (get_lang(), cur_filter, tuple(m.id for m in filtered_models))
        if getattr(self, "_last_model_grid_sig", None) != grid_sig:
            self._last_model_grid_sig = grid_sig
            while self.model_buttons_grid.count():
                item = self.model_buttons_grid.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self._model_card_btns.clear()
            for idx, spec_item in enumerate(filtered_models):
                btn = QPushButton()
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setMinimumHeight(54)
                btn.clicked.connect(lambda _c=False, mid=spec_item.id: self.vm.select_model(mid))
                if spec_item.is_custom:
                    btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    btn.customContextMenuRequested.connect(
                        lambda pos, b=btn, mid=spec_item.id: self._show_custom_model_menu(b, pos, mid)
                    )
                self.model_buttons_grid.addWidget(btn, idx // 2, idx % 2)
                self._model_card_btns[spec_item.id] = btn

        for m_spec in filtered_models:
            btn = self._model_card_btns[m_spec.id]
            is_sel = m_spec.id == self.vm.selected_model_id
            is_loaded = m_spec.id in self.vm.loaded_model_ids or (
                m_spec.id == "comfyui_studio" and self.vm.comfy_running
            )
            status_tag = tr("  [显存就绪]", "  [VRAM Ready]") if is_loaded else ""
            btn.setText(f"{m_spec.name}{status_tag}\n{m_spec.badge}")
            if is_sel:
                btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 8px 12px; font-size: 12px; font-weight: 700; "
                    f"background-color: {pal.selected_card_bg}; border: 1.5px solid {pal.selected_card_border}; border-radius: 9px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 8px 12px; font-size: 12px; "
                    f"background-color: {pal.input_fill}; border: 1px solid {pal.card_border}; border-radius: 9px; }}"
                    f"QPushButton:hover {{ border-color: {pal.accent_blue}; }}"
                )

        self.add_custom_model_btn.setStyleSheet(
            f"QPushButton {{ text-align: center; padding: 4px 10px; font-size: 11px; font-weight: 700; "
            f"color: {blue_fg}; background-color: rgba(59,130,246,0.08); "
            f"border: 1px dashed {pal.accent_blue}; border-radius: 7px; }}"
        )

        self._rebuild_coresident_strip()

        # 4. Selected Model Control Detail Card
        self.mc_detail_card.title_label.setText(spec.name)
        if self.mc_detail_card.subtitle_label is not None:
            self.mc_detail_card.subtitle_label.setText(spec.summary)
        ready_vram = self.vm.is_selected_model_loaded_in_vram or (
            spec.modality == ModelModality.COMFY_UI and self.vm.comfy_running
        )
        if ready_vram:
            self.mc_vram_pill.setText(tr("显存已就绪", "VRAM Ready"))
            self.mc_vram_pill.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
        else:
            self.mc_vram_pill.setText(tr("待加载至显存", "Not Loaded"))
            self.mc_vram_pill.set_badge_style("#F59E0B", "rgba(245,158,11,0.16)")

        if spec.modality == ModelModality.COMFY_UI:
            self.model_ctrl_stack.setCurrentIndex(1)
            if self.vm.comfy_running:
                self.cfy_side_status_lbl.setText(tr("在线 (端口 8188)", "Online (Port 8188)"))
                self.cfy_side_status_lbl.setStyleSheet("color: #10B981; font-weight: 700; font-size: 12px;")
                self.cfy_side_start_btn.setText(tr("在浏览器打开画布", "Open Canvas"))
            elif self.vm.comfy_starting:
                self.cfy_side_status_lbl.setText(tr("部署启动中...", "Deploying..."))
                self.cfy_side_status_lbl.setStyleSheet("color: #F59E0B; font-weight: 700; font-size: 12px;")
                self.cfy_side_start_btn.setText(tr("正在启动...", "Starting..."))
            else:
                self.cfy_side_status_lbl.setText(tr("未启动", "Stopped"))
                self.cfy_side_status_lbl.setStyleSheet("color: #94A3B8; font-weight: 700; font-size: 12px;")
                self.cfy_side_start_btn.setText(tr("启动 ComfyUI 画布", "Launch ComfyUI"))
            self.cfy_side_stop_btn.setEnabled(self.vm.comfy_running)
            cfy_busy = (
                self.vm.comfy_starting or self.vm.comfy_downloading_weight or bool(self.vm.comfy_installing_pack_id)
            )
            self.cfy_side_prog.setVisible(cfy_busy)
            self.cfy_side_prog.setValue(int(self.vm.comfy_progress * 100))
        else:
            self.model_ctrl_stack.setCurrentIndex(0)
            self.repo_val_lbl.setText(spec.repo_id)
            if self.vm.all_downloaded:
                sz = self.vm.total_size_gb if self.vm.total_size_gb > 0 else spec.approx_size_gb
                self.weight_status_lbl.setText(
                    tr(f"已就绪 {self.vm.downloaded_count}/{self.vm.total_count} ({sz:.1f} GB)", f"Ready {self.vm.downloaded_count}/{self.vm.total_count} ({sz:.1f} GB)")
                )
                self.weight_status_lbl.setStyleSheet("color: #10B981; font-size: 11.5px; font-weight: 700;")
            else:
                self.weight_status_lbl.setText(
                    tr(f"{self.vm.downloaded_count}/{self.vm.total_count} 个分片", f"{self.vm.downloaded_count}/{self.vm.total_count} shards")
                )
                self.weight_status_lbl.setStyleSheet("color: #F59E0B; font-size: 11.5px; font-weight: 700;")

            self._rebuild_shards_list()

            self.mc_ctx_box.setVisible(spec.modality == ModelModality.LLM_VLM)
            self.ctx_spin.setValue(self.vm.context_length_k)
            self.ctx_slider.setValue(self.vm.context_length_k)

            loaded_k = self.vm.loaded_context_length // 1024
            is_gguf_llm = spec.modality == ModelModality.LLM_VLM and spec.id != "qwen38_27b"
            if (
                is_gguf_llm
                and self.vm.is_selected_model_loaded_in_vram
                and loaded_k > 0
                and loaded_k != self.vm.context_length_k
            ):
                self.kv_mismatch_lbl.setText(
                    tr(
                        f"当前显存 KV 为 {loaded_k}K，点击「重新装载」切换至 {self.vm.context_length_k}K",
                        f"Loaded KV is {loaded_k}K — click 'Reload VRAM' to apply {self.vm.context_length_k}K",
                    )
                )
                self.kv_mismatch_lbl.setVisible(True)
            else:
                self.kv_mismatch_lbl.setVisible(False)

            self.offline_banner.setVisible(not self.vm.is_connected)
            self.offline_quick_btn.setText(
                tr("一键唤醒", "1-Click Wake") if self.vm.cli_logged_in else tr("重连", "Reconnect")
            )

            busy_w = self.vm.is_downloading_weights or self.vm.is_loading_model
            task_mid = (
                self.vm.downloading_model_id
                if self.vm.is_downloading_weights
                else (self.vm.loading_model_id if self.vm.is_loading_model else "")
            )
            busy_selected = busy_w and (not task_mid or task_mid == self.vm.selected_model_id)
            self.weight_prog_bar.setVisible(busy_selected)
            self.weight_prog_bar.setValue(int(self.vm.model_task_progress * 100) if busy_selected else 0)

            self.dl_weights_btn.setText(
                tr("校验权重", "Verify Weights") if self.vm.all_downloaded else tr("下载权重", "Download Weights")
            )
            self.dl_weights_btn.setEnabled(self.vm.is_connected and not busy_w)

            self.load_vram_btn.setText(
                tr("重新装载至显存", "Reload VRAM") if self.vm.is_selected_model_loaded_in_vram else tr("加载到显存", "Load to VRAM")
            )
            self.load_vram_btn.setEnabled(self.vm.is_connected and self.vm.all_downloaded and not busy_w)
            self.eject_vram_btn.setVisible(self.vm.is_selected_model_loaded_in_vram)
