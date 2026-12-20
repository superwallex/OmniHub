"""
Main 3-Column Studio Window (1480x900) for the OmniHub Windows Client.
Implements 1:1 feature & layout parity with macOS OmniHubStudio.swift:
  - Left Sidebar (356px): Colab Instance + Telemetry Spline Charts, CU & Idle Sleep,
    Open Model Center (6 models + co-residency + weight shard manager), Adaptive Params.
  - Center Studio Workspace: Mode Switcher + MiniMax-H3 Video/Audio Studio, ComfyUI
    4-Pack Node Studio, Qwen3.8 Chat/VLM/Dual-Protocol API Gateway, Qwen-Image & Z-Image.
  - Right Collapsible Run Log Panel (352px): Live task progress + color-coded dark terminal.
"""
from __future__ import annotations

import html
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QFontMetrics, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
    QMainWindow,
)

from windows_app.models import (
    COMFY_WEIGHT_SUBFOLDERS,
    GPU_CHOICES,
    IMAGE_RESOLUTIONS,
    MODEL_SPEC_MAP,
    OPEN_MODEL_CATALOG,
    PRESET_TEMPLATES,
    VIDEO_DURATION_PRESETS,
    VIDEO_RESOLUTIONS,
    ComfyOutputMediaItem,
    ComfyPresetPackItem,
    ModelModality,
    OpenModelSpec,
    format_duration,
    format_uptime_hms,
    get_idle_timeout_choices,
    get_lang,
    get_local_save_dir,
    is_en,
    open_path_in_os,
    snap_video_frames,
    tr,
)
from windows_app.onboarding_dialog import ColabGuideDialog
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
    AutoHeightStackedWidget,
    CollapsibleBox,
    CombinedTelemetryChartWidget,
    FrameDropWell,
    MediaPreviewWidget,
    ModeRadioCard,
    PillBadge,
    SidebarCard,
    SingleMetricChartWidget,
    StatusDot,
    WorkspaceCard,
    set_btn_role,
)




class WorkspaceMixin:
    # ═══════════════════════════════════════════════════════════════════════════
    # PAGE 1: CLAUDE CODE & DESKTOP GATEWAY WORKSPACE
    # ═══════════════════════════════════════════════════════════════════════════

    def _build_claude_coding_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        canvas = QWidget()
        vbox = QVBoxLayout(canvas)
        vbox.setContentsMargins(20, 16, 20, 20)
        vbox.setSpacing(14)

        # Top readiness banner showing active cloud coding/LLM model or quick action to load one
        self.claude_ready_banner = QFrame()
        self.claude_ready_banner.setObjectName("SubtlePanel")
        rb = QHBoxLayout(self.claude_ready_banner)
        rb.setContentsMargins(14, 10, 14, 10)
        rb.setSpacing(10)
        self.claude_banner_dot = StatusDot("#F59E0B", size=9)
        rb.addWidget(self.claude_banner_dot)
        self.claude_banner_lbl = QLabel("")
        self.claude_banner_lbl.setWordWrap(True)
        self.claude_banner_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        rb.addWidget(self.claude_banner_lbl, 1)
        self.claude_goto_models_btn = set_btn_role(
            QPushButton(tr("去装载编程模型 →", "Load Coding Model →")), "primary"
        )
        self.claude_goto_models_btn.clicked.connect(lambda: self.vm.set_active_nav_page("cloud_models"))
        rb.addWidget(self.claude_goto_models_btn)
        vbox.addWidget(self.claude_ready_banner)

        vbox.addWidget(self._build_api_gateway_page())
        vbox.addStretch(1)
        scroll.setWidget(canvas)
        return scroll

    def _make_metric_tile(self, label: str, val: str) -> tuple[QFrame, QLabel]:
        f = QFrame()
        f.setObjectName("SubtlePanel")
        l = QVBoxLayout(f)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(2)
        t = QLabel(label)
        t.setStyleSheet("font-size: 11px; color: #94A3B8;")
        v = QLabel(val)
        v.setStyleSheet("font-size: 14px; font-weight: 700; font-family: Consolas, monospace;")
        l.addWidget(t)
        l.addWidget(v)
        return f, v

    def _build_api_gateway_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        # ── Card 1: Local Fixed-Port Gateway (Recommended) ──
        self.local_gw_status_badge = PillBadge(
            tr("已停止", "Stopped"), fg="#94A3B8", bg="rgba(148,163,184,0.16)"
        )
        local_card = WorkspaceCard(
            tr(
                "本地固定端口网关（推荐 · 重启 Colab 永不失效）",
                "Local Fixed-Port Gateway (Recommended · Survives Colab Restarts)",
            ),
            tr(
                "在本机开启固定回环代理，自动同步最新云端隧道与密钥。官方 Claude Desktop 与终端 Claude Code 只需配一次，永久免重配。",
                "Runs a loopback proxy that automatically tracks the active Colab tunnel & API key so Claude Desktop / CLI never need reconfiguration.",
            ),
            trailing=self.local_gw_status_badge,
        )

        gw_bar = QHBoxLayout()
        gw_bar.setSpacing(8)
        gw_bar.addWidget(QLabel(tr("固定地址", "Fixed URL")))
        self.local_gw_url_lbl = QLabel(self.vm.local_gateway_url)
        self.local_gw_url_lbl.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 12.5px; font-weight: 700; color: #10B981;"
        )
        self.local_gw_url_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gw_bar.addWidget(self.local_gw_url_lbl, 1)

        copy_gw_btn = set_btn_role(QPushButton(tr("复制固定地址", "Copy Fixed URL")), "primary")
        copy_gw_btn.clicked.connect(
            lambda: self._copy_text(
                self.vm.local_gateway_url,
                tr("已复制本地固定网关地址。", "Copied local fixed gateway URL."),
            )
        )
        gw_bar.addWidget(copy_gw_btn)

        gw_bar.addWidget(QLabel(tr("端口", "Port")))
        self.local_gw_port_spin = QSpinBox()
        self.local_gw_port_spin.setRange(1024, 65535)
        self.local_gw_port_spin.setValue(self.vm.local_gateway_port)
        self.local_gw_port_spin.setFixedWidth(96)
        gw_bar.addWidget(self.local_gw_port_spin)

        apply_port_btn = QPushButton(tr("应用端口", "Apply"))
        apply_port_btn.clicked.connect(
            lambda: self.vm.set_local_gateway_port(self.local_gw_port_spin.value())
        )
        gw_bar.addWidget(apply_port_btn)

        self.local_gw_toggle_btn = QPushButton(tr("停止网关", "Stop"))
        self.local_gw_toggle_btn.clicked.connect(self._on_toggle_local_gateway)
        gw_bar.addWidget(self.local_gw_toggle_btn)
        local_card.body.addLayout(gw_bar)

        probe_row = QHBoxLayout()
        probe_row.setSpacing(10)
        self.local_gw_probe_btn = set_btn_role(
            QPushButton(tr("一键测试全链路连通性", "Test End-to-End Connection")), "success"
        )
        self.local_gw_probe_btn.setFixedHeight(32)
        self.local_gw_probe_btn.clicked.connect(lambda: self.vm.test_local_gateway_connection(True))
        probe_row.addWidget(self.local_gw_probe_btn)

        self.local_gw_probe_lbl = QLabel(
            tr(
                "点击左侧「一键测试」可立即验证：本地网关 → Colab 隧道 → 当前显存模型推理",
                "Click 'Test Connection' to verify: Local Gateway -> Colab Tunnel -> Active Model",
            )
        )
        self.local_gw_probe_lbl.setWordWrap(True)
        self.local_gw_probe_lbl.setStyleSheet("font-size: 11.5px; color: #64748B;")
        probe_row.addWidget(self.local_gw_probe_lbl, 1)

        self.local_gw_stats_lbl = QLabel("")
        self.local_gw_stats_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; color: #64748B;")
        probe_row.addWidget(self.local_gw_stats_lbl)
        local_card.body.addLayout(probe_row)
        lay.addWidget(local_card)

        # ── Card Row 2: 1-Click Setup for Claude Code CLI & Official Claude Desktop ──
        setup_row = QHBoxLayout()
        setup_row.setSpacing(14)

        # Left Card: Claude Code CLI (Zero-Config 1-Click Terminal + Optional Global Settings)
        self.cli_status_badge = PillBadge(
            tr("检测中...", "Checking..."), fg="#94A3B8", bg="rgba(148,163,184,0.16)"
        )
        cli_card = WorkspaceCard(
            tr("终端 Claude Code CLI（一键开写）", "Claude Code CLI (1-Click Launch)"),
            tr(
                "无需手动配环境变量，也不影响你原有的官方 Anthropic 账号配置",
                "Zero manual env setup — isolated per terminal without touching your official Anthropic login",
            ),
            trailing=self.cli_status_badge,
        )

        # Install hint row (visible when CLI not found)
        self.cli_install_box = QFrame()
        self.cli_install_box.setObjectName("SubtlePanel")
        ci_lay = QHBoxLayout(self.cli_install_box)
        ci_lay.setContentsMargins(10, 6, 10, 6)
        ci_lay.setSpacing(6)
        ci_lbl = QLabel(
            tr(
                "未检测到 claude CLI，可先安装：npm install -g @anthropic-ai/claude-code",
                "claude CLI not found. Install via: npm install -g @anthropic-ai/claude-code",
            )
        )
        ci_lbl.setWordWrap(True)
        ci_lbl.setStyleSheet("font-size: 11px; color: #F59E0B;")
        ci_lay.addWidget(ci_lbl, 1)
        copy_inst_btn = QPushButton(tr("复制安装命令", "Copy Install Cmd"))
        copy_inst_btn.clicked.connect(
            lambda: self._copy_text(
                "npm install -g @anthropic-ai/claude-code",
                tr("已复制 Claude Code 安装命令。", "Copied Claude Code install command."),
            )
        )
        ci_lay.addWidget(copy_inst_btn)
        recheck_cli_btn = QPushButton(tr("重新检测", "Recheck"))
        recheck_cli_btn.clicked.connect(self.vm.refresh_claude_environment)
        ci_lay.addWidget(recheck_cli_btn)
        cli_card.body.addWidget(self.cli_install_box)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        dir_row.addWidget(QLabel(tr("项目目录", "Project Dir")))
        self.claude_proj_input = QLineEdit(self.vm.claude_project_dir)
        self.claude_proj_input.setPlaceholderText(tr("选择要开发的本地代码仓库路径...", "Select local repo folder..."))
        self.claude_proj_input.editingFinished.connect(
            lambda: self.vm.set_claude_project_dir(self.claude_proj_input.text())
        )
        dir_row.addWidget(self.claude_proj_input, 1)
        browse_proj_btn = QPushButton(tr("浏览...", "Browse..."))
        browse_proj_btn.clicked.connect(self._browse_claude_project_dir)
        dir_row.addWidget(browse_proj_btn)
        cli_card.body.addLayout(dir_row)

        self.launch_claude_term_btn = set_btn_role(
            QPushButton(
                tr(
                    "一键打开 Claude Code 终端（自动关联网关与模型）",
                    "1-Click Launch Claude Code Terminal (Pre-configured)",
                )
            ),
            "primary",
        )
        self.launch_claude_term_btn.setFixedHeight(38)
        self.launch_claude_term_btn.clicked.connect(self._on_launch_claude_terminal_clicked)
        cli_card.body.addWidget(self.launch_claude_term_btn)

        cli_sub_btns = QHBoxLayout()
        cli_sub_btns.setSpacing(6)
        self.apply_settings_btn = QPushButton(tr("写入全局 ~/.claude/settings.json", "Write Global settings.json"))
        self.apply_settings_btn.setToolTip(
            tr(
                "写入后在任意终端直接运行 claude 即可使用（会自动备份原配置）",
                "Allows running `claude` from any terminal (creates automatic backup)",
            )
        )
        self.apply_settings_btn.clicked.connect(self.vm.apply_claude_settings_json)
        cli_sub_btns.addWidget(self.apply_settings_btn)

        self.restore_settings_btn = QPushButton(tr("一键恢复原配置", "Restore Original"))
        self.restore_settings_btn.clicked.connect(self.vm.restore_claude_settings_json)
        cli_sub_btns.addWidget(self.restore_settings_btn)

        copy_launch_btn = QPushButton(tr("复制启动命令", "Copy Env Cmd"))
        copy_launch_btn.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["local_ps"],
                tr("已复制本地固定网关 PowerShell 启动命令。", "Copied local gateway PowerShell launch command."),
            )
        )
        cli_sub_btns.addWidget(copy_launch_btn)
        cli_card.body.addLayout(cli_sub_btns)
        setup_row.addWidget(cli_card, 1)

        # Right Card: Official Claude Desktop (Third-Party Gateway Mode)
        self.desk_status_badge = PillBadge(
            tr("检测中...", "Checking..."), fg="#94A3B8", bg="rgba(148,163,184,0.16)"
        )
        desk_card = WorkspaceCard(
            tr("官方 Claude Desktop（第三方 Gateway 模式）", "Official Claude Desktop (3P Gateway)"),
            tr(
                "使用官方完整桌面 UI（多会话 / Diff / 审阅 / MCP），无需 Anthropic 账号",
                "Use official Claude Desktop UI (Sessions / Diff / MCP) without an Anthropic account",
            ),
            trailing=self.desk_status_badge,
        )

        self.desk_gw_url_lbl = self._add_endpoint_copy_row(
            desk_card.body, "Gateway URL", lambda: self.vm.local_gateway_url
        )
        self.desk_gw_key_lbl = self._add_endpoint_copy_row(
            desk_card.body, "API Key", lambda: "sk-omnihub-local"
        )
        self.desk_model_lbl = self._add_endpoint_copy_row(
            desk_card.body, tr("推荐模型", "Model ID"), lambda: self.vm.current_claude_model_repo()
        )

        desk_guide = QLabel(
            tr(
                "一次性配置步骤（配好后永不改地址）：\n"
                "1. 打开 Claude Desktop → 菜单 Help → Troubleshooting → Enable Developer Mode\n"
                "2. 菜单 Developer → Configure Third-Party Inference → 选 Gateway\n"
                "3. 填入上方 Gateway URL、任意 API Key，Auth Scheme 选 x-api-key 后重启\n"
                "4. 重启后跳过官方登录即可开写；之后 Colab 换卡/换链接均无需重配",
                "One-time setup (never needs reconfiguring when Colab restarts):\n"
                "1. Open Claude Desktop -> Help -> Troubleshooting -> Enable Developer Mode\n"
                "2. Menu Developer -> Configure Third-Party Inference -> select Gateway\n"
                "3. Paste Gateway URL & API Key above, choose Auth Scheme: x-api-key, then restart\n"
                "4. Skip Anthropic sign-in and start coding seamlessly",
            )
        )
        desk_guide.setWordWrap(True)
        desk_guide.setStyleSheet("font-size: 11px; color: #64748B; line-height: 1.45;")
        desk_card.body.addWidget(desk_guide)

        desk_btns = QHBoxLayout()
        desk_btns.setSpacing(8)
        self.open_desk_btn = set_btn_role(
            QPushButton(tr("打开 Claude Desktop", "Open Claude Desktop")), "primary"
        )
        self.open_desk_btn.clicked.connect(self.vm.launch_claude_desktop_client)
        desk_btns.addWidget(self.open_desk_btn)

        dl_desk_btn = QPushButton(tr("下载官方安装包", "Download Installer"))
        dl_desk_btn.clicked.connect(lambda: webbrowser.open("https://claude.ai/download"))
        desk_btns.addWidget(dl_desk_btn)
        desk_btns.addStretch(1)
        desk_card.body.addLayout(desk_btns)
        setup_row.addWidget(desk_card, 1)

        lay.addLayout(setup_row)

        # ── Card 3 (Collapsible Advanced): Cloud Direct Key & Raw OpenAI / Anthropic Snippets ──
        adv_box = CollapsibleBox(
            tr("高级：云端直连密钥与原生 OpenAI / Anthropic 协议代码", "Advanced: Direct Cloud Key & Raw Protocol Snippets"),
            expanded=False,
        )
        adv_lay = adv_box.content_layout

        self.api_req_count_lbl = QLabel(tr("累计 API 请求: 0 次", "Total API Requests: 0"))
        self.api_req_count_lbl.setStyleSheet(
            "font-size: 11.5px; font-weight: 600; color: #64748B; font-family: Consolas, monospace;"
        )
        auth_card = WorkspaceCard(
            tr("云端公网隧道鉴权与密钥", "Cloud Public Tunnel Authentication"),
            tr(
                "本地固定网关会自动附带此密钥；仅外部机器直连公网隧道时才需要手动填写",
                "Local gateway injects this key automatically; only needed for direct external tunnel calls",
            ),
            trailing=self.api_req_count_lbl,
        )
        top_r = QHBoxLayout()
        self.api_auth_chk = QCheckBox(
            tr("启用 API Key 鉴权（同时校验 Bearer 与 x-api-key）", "Require API Key Auth (validates Bearer & x-api-key)")
        )
        self.api_auth_chk.setChecked(self.vm.api_key_enabled)
        self.api_auth_chk.setEnabled(False)
        top_r.addWidget(self.api_auth_chk)
        top_r.addStretch(1)
        self.api_coresident_hint = QLabel("")
        self.api_coresident_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.api_coresident_hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.api_coresident_hint.setStyleSheet("font-size: 11.5px;")
        top_r.addWidget(self.api_coresident_hint, 1)
        auth_card.body.addLayout(top_r)

        self.api_key_row_w = QWidget()
        kr = QHBoxLayout(self.api_key_row_w)
        kr.setContentsMargins(0, 0, 0, 0)
        kr.setSpacing(8)
        kr.addWidget(QLabel(tr("访问密钥", "API Key")))
        self.api_key_input = QLineEdit(self.vm.api_access_key)
        self.api_key_input.setStyleSheet("font-family: Consolas, monospace;")
        self.api_key_input.returnPressed.connect(lambda: self._sync_api_key_clicked())
        kr.addWidget(self.api_key_input, 1)

        sync_k_btn = QPushButton(tr("同步到云端", "Sync to Cloud"))
        sync_k_btn.clicked.connect(self._sync_api_key_clicked)
        regen_k_btn = QPushButton(tr("重新生成", "Regenerate"))
        regen_k_btn.clicked.connect(self._regen_api_key_clicked)
        copy_k_btn = set_btn_role(QPushButton(tr("复制密钥", "Copy Key")), "primary")
        copy_k_btn.clicked.connect(
            lambda: self._copy_text(
                self.vm.api_access_key,
                tr("已复制 API Key 到剪贴板。", "Copied API Key to clipboard."),
            )
        )
        kr.addWidget(sync_k_btn)
        kr.addWidget(regen_k_btn)
        kr.addWidget(copy_k_btn)
        auth_card.body.addWidget(self.api_key_row_w)
        adv_lay.addWidget(auth_card)

        # Side-by-side Protocol Cards
        proto_row = QHBoxLayout()
        proto_row.setSpacing(14)

        oai_card = WorkspaceCard(
            tr("OpenAI 兼容协议", "OpenAI-Compatible Protocol"),
            tr(
                "兼容 OpenAI SDK、Cursor、Cherry Studio、Cline 等客户端",
                "Compatible with OpenAI SDK, Cursor, Cherry Studio, Cline & standard tools",
            ),
        )
        self.oai_base_lbl = self._add_endpoint_copy_row(
            oai_card.body, "Base URL", lambda: self._api_snippets()["oai_base"]
        )
        self.oai_chat_lbl = self._add_endpoint_copy_row(
            oai_card.body, tr("Chat 接口", "Chat URL"), lambda: self._api_snippets()["oai_chat"]
        )
        self.oai_model_lbl = self._add_endpoint_copy_row(
            oai_card.body, tr("模型名称", "Model ID"), lambda: self._api_snippets()["repo"]
        )
        self.oai_code_box = self._make_readonly_code_view()
        oai_card.body.addWidget(self.oai_code_box)
        oai_btns = QHBoxLayout()
        b_py = QPushButton(tr("复制 Python 代码", "Copy Python SDK"))
        b_py.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["oai_py"],
                tr("已复制 OpenAI Python 调用代码。", "Copied OpenAI Python snippet."),
            )
        )
        b_ocurl = QPushButton(tr("复制 curl 命令", "Copy curl"))
        b_ocurl.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["oai_curl"],
                tr("已复制 OpenAI curl 测试命令。", "Copied OpenAI curl command."),
            )
        )
        oai_btns.addWidget(b_py)
        oai_btns.addWidget(b_ocurl)
        oai_btns.addStretch(1)
        oai_card.body.addLayout(oai_btns)
        proto_row.addWidget(oai_card, 1)

        ant_card = WorkspaceCard(
            tr("Anthropic Messages 直连协议", "Direct Anthropic Messages Protocol"),
            tr(
                "原生支持多轮 tool_use / tool_result 流式输入与 /v1/messages/count_tokens",
                "Native streaming tool_use / tool_result & /v1/messages/count_tokens",
            ),
        )
        self.ant_base_lbl = self._add_endpoint_copy_row(
            ant_card.body, "Base URL", lambda: self._api_snippets()["ant_base"]
        )
        self.ant_msg_lbl = self._add_endpoint_copy_row(
            ant_card.body, "Messages", lambda: self._api_snippets()["ant_msg"]
        )
        self._add_endpoint_copy_row(
            ant_card.body,
            tr("鉴权请求头", "Auth Header"),
            lambda: tr("x-api-key 或 Authorization: Bearer", "x-api-key or Authorization: Bearer"),
        )
        self.ant_code_box = self._make_readonly_code_view()
        ant_card.body.addWidget(self.ant_code_box)
        ant_btns = QHBoxLayout()
        b_ps = QPushButton(tr("复制 PowerShell 直连", "Copy PowerShell"))
        b_ps.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["claude_ps"],
                tr("已复制直连隧道 PowerShell 配置。", "Copied direct-tunnel PowerShell env."),
            )
        )
        b_sh = QPushButton(tr("复制 Bash 直连", "Copy Bash"))
        b_sh.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["claude_sh"],
                tr("已复制直连隧道 Bash 配置。", "Copied direct-tunnel Bash env."),
            )
        )
        b_acurl = QPushButton(tr("复制 Anthropic curl", "Copy Anthropic curl"))
        b_acurl.clicked.connect(
            lambda: self._copy_text(
                self._api_snippets()["ant_curl"],
                tr("已复制 Anthropic /v1/messages curl 命令。", "Copied Anthropic /v1/messages curl command."),
            )
        )
        ant_btns.addWidget(b_ps)
        ant_btns.addWidget(b_sh)
        ant_btns.addWidget(b_acurl)
        ant_btns.addStretch(1)
        ant_card.body.addLayout(ant_btns)
        proto_row.addWidget(ant_card, 1)

        adv_lay.addLayout(proto_row)
        lay.addWidget(adv_box)
        return page

    def _on_toggle_local_gateway(self) -> None:
        if self.vm.local_gateway_running:
            self.vm.stop_local_gateway()
        else:
            self.vm.set_local_gateway_port(self.local_gw_port_spin.value())
            self.vm.start_local_gateway(silent=False)

    def _browse_claude_project_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            tr("选择 Claude Code 项目工作目录", "Select Claude Code Project Folder"),
            self.vm.claude_project_dir,
        )
        if chosen:
            self.claude_proj_input.setText(chosen)
            self.vm.set_claude_project_dir(chosen)

    def _on_launch_claude_terminal_clicked(self) -> None:
        txt = self.claude_proj_input.text().strip()
        if txt:
            self.vm.set_claude_project_dir(txt)
        self.vm.launch_claude_terminal()

    def _add_endpoint_copy_row(self, parent_layout: QVBoxLayout, label: str, val_getter) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(6)
        k = QLabel(label)
        k.setFixedWidth(74)
        k.setStyleSheet("font-size: 11px; color: #64748B;")
        row.addWidget(k)
        v = QLabel(val_getter())
        v.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(v, 1)
        cp = QPushButton(tr("复制", "Copy"))
        cp.setFixedHeight(24)
        cp.clicked.connect(
            lambda: self._copy_text(
                val_getter(),
                tr(f"已复制 {label} 到剪贴板。", f"Copied {label} to clipboard."),
            )
        )
        row.addWidget(cp)
        parent_layout.addLayout(row)
        return v

    @staticmethod
    def _make_readonly_code_view() -> QPlainTextEdit:
        ed = QPlainTextEdit()
        ed.setObjectName("CodeSnippetBox")
        ed.setReadOnly(True)
        ed.setFixedHeight(168)
        return ed

    def _build_generate_action_bar(self, prefix: str) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)

        gen_btn = set_btn_role(QPushButton(tr("开始生成", "Generate")), "primary")
        gen_btn.setFixedHeight(38)
        gen_btn.clicked.connect(self._trigger_generate)
        row.addWidget(gen_btn, 1)

        stop_btn = set_btn_role(QPushButton(tr("停止推理", "Stop")), "danger")
        stop_btn.setFixedHeight(38)
        stop_btn.setFixedWidth(90)
        stop_btn.clicked.connect(self.vm.cancel_current_generation)
        row.addWidget(stop_btn)
        box.addLayout(row)

        prog = QProgressBar()
        prog.setRange(0, 100)
        prog.setVisible(False)
        box.addWidget(prog)

        setattr(self, f"{prefix}_gen_btn", gen_btn)
        setattr(self, f"{prefix}_stop_btn", stop_btn)
        setattr(self, f"{prefix}_prog_bar", prog)
        return box


    def _show_custom_model_menu(self, btn: QPushButton, pos: object, model_id: str) -> None:
        menu = QMenu(self)
        act_del = QAction(tr("移除该自定义模型", "Remove Custom Model"), self)
        act_del.triggered.connect(lambda: self.vm.remove_custom_hf_model(model_id))
        menu.addAction(act_del)
        menu.exec(btn.mapToGlobal(pos))  # type: ignore[arg-type]

    def _open_add_custom_model_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("添加自定义 HuggingFace 模型仓库", "Add Custom HuggingFace Repository"))
        dlg.setMinimumWidth(640)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        sub = QLabel(
            tr(
                "支持从下方实时拉取 HuggingFace 热门趋势模型一键填入，或输入任意 Repo ID。若为需登录/受限模型 (Gated Repo)，请填写 HF Token 并同意模型页协议。",
                "Pick from live HuggingFace trending models below or enter any Repo ID. For gated/private repos, enter your HF Token and accept the license on HuggingFace.",
            )
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size: 11.5px; color: #64748B;")
        lay.addWidget(sub)

        trend_hdr = QHBoxLayout()
        trend_hdr.addWidget(
            QLabel(
                tr(
                    "HuggingFace 实时热榜与搜索 (含参数量 & Colab 显存部署评估)",
                    "Live HuggingFace Trending & Search (with Params & Colab Fit)",
                )
            )
        )
        trend_hdr.addStretch(1)
        cat_combo = QComboBox()
        cat_combo.addItem(tr("综合热榜", "Trending All"), "all")
        cat_combo.addItem(tr("GGUF 量化", "GGUF"), "gguf")
        cat_combo.addItem(tr("对话 / 视觉", "LLM / VLM"), "llm")
        cat_combo.addItem(tr("生图 / 视频", "Image / Video"), "image_video")
        cat_combo.setFixedWidth(124)
        trend_hdr.addWidget(cat_combo)

        refresh_trend_btn = QPushButton(tr("刷新热榜", "Refresh"))
        trend_hdr.addWidget(refresh_trend_btn)
        lay.addLayout(trend_hdr)

        search_row = QHBoxLayout()
        search_edit = QLineEdit()
        search_edit.setPlaceholderText(
            tr(
                "搜索 HuggingFace 模型 (如 Qwen3 GGUF / DeepSeek 9B / Flux)，回车在线检索...",
                "Search HuggingFace models (e.g. Qwen3 GGUF / DeepSeek 9B), press Enter...",
            )
        )
        search_row.addWidget(search_edit, 1)
        search_btn = QPushButton(tr("在线搜索", "Search HF"))
        search_row.addWidget(search_btn)
        lay.addLayout(search_row)

        trend_scroll = QScrollArea()
        trend_scroll.setWidgetResizable(True)
        trend_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        trend_scroll.setFixedHeight(185)
        trend_container = QWidget()
        trend_grid = QGridLayout(trend_container)
        trend_grid.setContentsMargins(6, 6, 6, 6)
        trend_grid.setHorizontalSpacing(8)
        trend_grid.setVerticalSpacing(7)
        trend_grid.setColumnStretch(0, 1)
        trend_grid.setColumnStretch(1, 1)
        trend_scroll.setWidget(trend_container)
        lay.addWidget(trend_scroll)

        repo_hdr = QHBoxLayout()
        repo_hdr.addWidget(QLabel(tr("1. HuggingFace 仓库地址 (Repo ID 或 URL)", "1. HuggingFace Repo ID or URL")))
        repo_hdr.addStretch(1)
        inspect_repo_btn = set_btn_role(
            QPushButton(tr("查看该模型详情与分片体积", "Inspect Model Details & Shards")), "ghost"
        )
        repo_hdr.addWidget(inspect_repo_btn)
        lay.addLayout(repo_hdr)
        repo_edit = QLineEdit()
        repo_edit.setPlaceholderText(
            tr("从上方实时热榜点选，或输入任意 Owner/Repo", "Click a trending card above or enter any Owner/Repo")
        )
        lay.addWidget(repo_edit)

        lay.addWidget(
            QLabel(
                tr(
                    "2. 文件名 / 通配符过滤 (Include Pattern，可选)",
                    "2. Filename / Wildcard Filter (Include Pattern, Optional)",
                )
            )
        )
        pat_edit = QLineEdit()
        pat_edit.setPlaceholderText(
            tr(
                "留空默认智能选择；或填 *Q4_K_M*.gguf, *IQ2_XS*.gguf, *.safetensors",
                "Blank = auto-select; or *Q4_K_M*.gguf, *IQ2_XS*.gguf, *.safetensors",
            )
        )
        lay.addWidget(pat_edit)

        row3 = QHBoxLayout()
        col_name = QVBoxLayout()
        col_name.addWidget(QLabel(tr("3. 自定义显示名称 (可选)", "3. Display Name (Optional)")))
        name_edit = QLineEdit()
        name_edit.setPlaceholderText(tr("留空使用仓库名称", "Blank = repo short name"))
        col_name.addWidget(name_edit)
        row3.addLayout(col_name, 1)

        col_mod = QVBoxLayout()
        col_mod.addWidget(QLabel(tr("4. 任务模态", "4. Task Modality")))
        mod_combo = QComboBox()
        mod_combo.addItem(tr("自动识别 (推荐)", "Auto-detect"), "auto")
        mod_combo.addItem(tr("对话 / 视觉 / API (LLM/VLM)", "Chat / Vision / API"), "llm_vlm")
        mod_combo.addItem(tr("文生图 / 图像编辑 (Image)", "Image Generation"), "image")
        mod_combo.addItem(tr("音视频生成 (Video+Audio)", "Video + Audio"), "video_audio")
        col_mod.addWidget(mod_combo)
        row3.addLayout(col_mod, 1)
        lay.addLayout(row3)

        tok_hdr = QHBoxLayout()
        tok_hdr.addWidget(
            QLabel(
                tr(
                    "5. HuggingFace Token (受限/需登录模型必填，自动保存)",
                    "5. HuggingFace Token (Required for Gated/Private Repos)",
                )
            )
        )
        tok_hdr.addStretch(1)
        get_tok_btn = set_btn_role(QPushButton(tr("获取 HF Token", "Get HF Token")), "ghost")
        get_tok_btn.clicked.connect(lambda: webbrowser.open("https://huggingface.co/settings/tokens"))
        tok_hdr.addWidget(get_tok_btn)

        open_repo_btn = set_btn_role(
            QPushButton(tr("打开模型主页同意协议", "Open Repo & Accept License")), "ghost"
        )

        def _open_repo_license() -> None:
            r_clean = repo_edit.text().strip()
            url = (
                f"https://huggingface.co/{r_clean}"
                if "/" in r_clean
                else "https://huggingface.co/models?sort=trending"
            )
            webbrowser.open(url)

        open_repo_btn.clicked.connect(_open_repo_license)
        tok_hdr.addWidget(open_repo_btn)
        lay.addLayout(tok_hdr)

        tok_edit = QLineEdit(self.vm.hf_token)
        tok_edit.setEchoMode(QLineEdit.EchoMode.Password)
        tok_edit.setPlaceholderText("hf_xxxxxxxxxxxxxxxxxxxxxxxx")
        tok_edit.textChanged.connect(self.vm.set_hf_token)
        lay.addWidget(tok_edit)

        def _clear_trend_grid() -> None:
            while trend_grid.count():
                item = trend_grid.takeAt(0)
                w = item.widget() if item else None
                if w is not None:
                    w.deleteLater()

        def _select_trend_item(data: dict) -> None:
            repo_edit.setText(str(data.get("repo_id") or ""))
            pat_edit.setText(str(data.get("suggested_pattern") or ""))
            name_edit.setText(str(data.get("name") or ""))
            mod_val = str(data.get("modality") or "auto")
            m_idx = mod_combo.findData(mod_val)
            if m_idx >= 0:
                mod_combo.setCurrentIndex(m_idx)

        def _show_model_detail_dialog(target_repo: str) -> None:
            r_clean = (target_repo or "").strip()
            if not r_clean:
                return
            det_dlg = QDialog(dlg)
            det_dlg.setWindowTitle(tr(f"模型详情 — {r_clean}", f"Model Details — {r_clean}"))
            det_dlg.setMinimumWidth(600)
            det_lay = QVBoxLayout(det_dlg)
            det_lay.setContentsMargins(16, 16, 16, 16)
            det_lay.setSpacing(10)

            status_lbl = QLabel(
                tr("正在从 HuggingFace Hub 解析模型详情、张量参数与分片体积...", "Inspecting HuggingFace model metadata, parameters & shards...")
            )
            status_lbl.setWordWrap(True)
            det_lay.addWidget(status_lbl)

            files_scroll = QScrollArea()
            files_scroll.setWidgetResizable(True)
            files_scroll.setFixedHeight(170)
            files_wrap = QWidget()
            files_vbox = QVBoxLayout(files_wrap)
            files_vbox.setContentsMargins(6, 6, 6, 6)
            files_vbox.setSpacing(5)
            files_scroll.setWidget(files_wrap)
            det_lay.addWidget(files_scroll)

            readme_box = QTextBrowser()
            readme_box.setReadOnly(True)
            readme_box.setOpenExternalLinks(True)
            readme_box.setFixedHeight(115)
            det_lay.addWidget(readme_box)

            btm = QHBoxLayout()
            open_hf_btn = QPushButton(tr("在浏览器打开 HuggingFace 主页", "Open on HuggingFace"))
            open_hf_btn.clicked.connect(lambda: webbrowser.open(f"https://huggingface.co/{r_clean}"))
            btm.addWidget(open_hf_btn)
            btm.addStretch(1)
            close_det_btn = QPushButton(tr("关闭", "Close"))
            close_det_btn.clicked.connect(det_dlg.accept)
            btm.addWidget(close_det_btn)
            det_lay.addLayout(btm)

            def _on_detail(d: dict) -> None:
                if not isinstance(d, dict) or not d.get("ok"):
                    status_lbl.setText(
                        tr("无法获取该模型详情，请检查 Repo ID 或填写 HF Token。", "Failed to load model details. Check Repo ID or HF Token.")
                    )
                    return
                p_lbl = str(d.get("param_label") or tr("未标注", "N/A"))
                dep_lbl = strip_emoji(tr(str(d.get("deploy_label_zh") or ""), str(d.get("deploy_label_en") or "")))
                arch = str(d.get("architecture") or d.get("pipeline_tag") or "-")
                ctx_k = int(d.get("context_length") or 0) // 1024
                ctx_str = f" · {ctx_k}K" if ctx_k > 0 else ""
                lic = strip_emoji(str(d.get("license") or "-"))
                stor = float(d.get("used_storage_gb") or 0.0)
                status_lbl.setText(
                    f"<b>{d.get('repo_id')}</b> &nbsp; | &nbsp; "
                    f"{tr('参数量', 'Params')}: <b>{p_lbl}</b> &nbsp; | &nbsp; "
                    f"<b>{dep_lbl}</b><br>"
                    f"{tr('架构/上下文', 'Arch/Context')}: {arch}{ctx_str} &nbsp; · &nbsp; "
                    f"License: {lic} &nbsp; · &nbsp; "
                    f"{tr('仓库总大小', 'Repo Size')}: {stor:.1f} GB &nbsp; · &nbsp; "
                    f"Likes: {d.get('likes', 0)} &nbsp; Downloads: {d.get('downloads', 0)}"
                )
                wfiles = d.get("weight_files") or []
                if not wfiles:
                    files_vbox.addWidget(
                        QLabel(tr("未列出单独的顶层 .gguf/.safetensors 分片，添加后将按完整仓库拉取。", "No top-level .gguf/.safetensors shards listed."))
                    )
                else:
                    for wf in wfiles:
                        fn = str(wf.get("filename") or "")
                        sgb = float(wf.get("size_gb") or 0.0)
                        fit_txt = strip_emoji(tr(str(wf.get("fit_zh") or ""), str(wf.get("fit_en") or "")))
                        row_w = QHBoxLayout()
                        lbl = QLabel(f"{fn}   ({sgb:.2f} GB · {fit_txt})")
                        lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
                        row_w.addWidget(lbl, 1)
                        use_btn = QPushButton(tr("选用此文件", "Select File"))

                        def _pick_wf(_c: bool = False, fname: str = fn, det: dict = d) -> None:
                            repo_edit.setText(str(det.get("repo_id") or ""))
                            pat_edit.setText(fname)
                            name_edit.setText(str(det.get("name") or ""))
                            det_dlg.accept()

                        use_btn.clicked.connect(_pick_wf)
                        row_w.addWidget(use_btn)
                        files_vbox.addLayout(row_w)
                readme_box.setMarkdown(str(d.get("readme_excerpt") or tr("暂无 README 摘要", "No README excerpt available.")))

            self.vm.fetch_hf_model_detail(r_clean, on_loaded=_on_detail)
            det_dlg.exec()

        inspect_repo_btn.clicked.connect(lambda: _show_model_detail_dialog(repo_edit.text().strip()))

        def _populate_trending(items: list) -> None:
            _clear_trend_grid()
            if not items:
                empty_lbl = QLabel(
                    tr("未获取到匹配模型，可更换搜索词、点击刷新或直接输入 Repo ID", "No models found; try another keyword, click Refresh, or enter Repo ID below")
                )
                empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty_lbl.setStyleSheet("font-size: 11.5px; color: #64748B; padding: 18px;")
                trend_grid.addWidget(empty_lbl, 0, 0, 1, 2)
                return
            for idx, m in enumerate(items):
                if not isinstance(m, dict):
                    continue
                rid = str(m.get("repo_id") or "")
                m_name = str(m.get("name") or rid)
                lock_tag = tr("[受限] ", "[Gated] ") if m.get("is_gated") else ""
                p_lbl = str(m.get("param_label") or "")
                p_part = f"[{p_lbl}]" if p_lbl else ""
                tag = "GGUF" if m.get("is_gguf") else str(m.get("pipeline_tag") or "")
                likes = int(m.get("likes") or 0)
                dep_lbl = strip_emoji(
                    tr(
                        str(m.get("deploy_label_zh") or "显存待探测"),
                        str(m.get("deploy_label_en") or "VRAM TBD"),
                    )
                )
                cell_frame = QFrame()
                cell_lay = QHBoxLayout(cell_frame)
                cell_lay.setContentsMargins(0, 0, 0, 0)
                cell_lay.setSpacing(4)
                card_btn = QPushButton(f"{lock_tag}{m_name} {p_part}  [{tag} · Likes {likes}]\n{rid}\n{dep_lbl}")
                card_btn.setToolTip(f"{rid}\n{dep_lbl}")
                card_btn.setStyleSheet(
                    "QPushButton { text-align: left; padding: 6px 8px; border-radius: 7px; font-size: 11px; }"
                )
                card_btn.clicked.connect(lambda _c=False, d=m: _select_trend_item(d))
                cell_lay.addWidget(card_btn, 1)

                info_btn = QPushButton(tr("详情", "Details"))
                info_btn.setFixedWidth(52)
                info_btn.setToolTip(tr("查看模型参数、架构、分片体积与 README 详情", "View model parameters, shards & README details"))
                info_btn.clicked.connect(
                    lambda _c=False, d=m: (_select_trend_item(d), _show_model_detail_dialog(str(d.get("repo_id") or "")))
                )
                cell_lay.addWidget(info_btn)
                trend_grid.addWidget(cell_frame, idx // 2, idx % 2)

        def _trigger_fetch(force: bool = False) -> None:
            cat_val = str(cat_combo.currentData() or "all")
            sq_val = search_edit.text().strip()
            _clear_trend_grid()
            loading_lbl = QLabel(
                tr("正在从 HuggingFace Hub 实时拉取模型及参数量/显存评估...", "Fetching models, parameter counts & Colab VRAM fit from HuggingFace Hub...")
            )
            loading_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            loading_lbl.setStyleSheet("font-size: 11.5px; color: #64748B; padding: 18px;")
            trend_grid.addWidget(loading_lbl, 0, 0, 1, 2)
            self.vm.fetch_trending_hf_models(
                cat_val, force_refresh=force, on_loaded=_populate_trending, search_query=sq_val
            )

        cat_combo.currentIndexChanged.connect(lambda _i: _trigger_fetch(False))
        refresh_trend_btn.clicked.connect(lambda: _trigger_fetch(True))
        search_btn.clicked.connect(lambda: _trigger_fetch(True))
        search_edit.returnPressed.connect(lambda: _trigger_fetch(True))
        _trigger_fetch(False)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton(tr("取消", "Cancel"))
        cancel_btn.clicked.connect(dlg.reject)
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch(1)

        add_btn = QPushButton(tr("添加到模型中心", "Add to Model Center"))

        def do_add(auto_dl: bool = False) -> None:
            r_txt = repo_edit.text().strip()
            if not r_txt:
                return
            self.vm.set_hf_token(tok_edit.text().strip())
            self.vm.register_custom_hf_model(
                repo_id=r_txt,
                include_pattern=pat_edit.text().strip(),
                display_name=name_edit.text().strip(),
                modality=str(mod_combo.currentData() or "auto"),
                auto_download=auto_dl,
            )
            dlg.accept()

        add_btn.clicked.connect(lambda: do_add(False))
        btn_row.addWidget(add_btn)

        if self.vm.is_connected:
            dl_btn = set_btn_role(
                QPushButton(tr("添加并立即下载权重", "Add & Download Weights Now")), "primary"
            )
            dl_btn.clicked.connect(lambda: do_add(True))
            btn_row.addWidget(dl_btn)

        lay.addLayout(btn_row)
        dlg.exec()


    def _refresh_comfyui_studio_cards(self) -> None:
        if self.vm.comfy_running:
            if self.vm.comfy_queue_running > 0 or self.vm.comfy_queue_pending > 0:
                self.cfy_status_badge.setText(
                    tr(
                        f"队列渲染中 ({self.vm.comfy_queue_running} 运行 / {self.vm.comfy_queue_pending} 排队)",
                        f"Rendering ({self.vm.comfy_queue_running} running / {self.vm.comfy_queue_pending} queued)",
                    )
                )
                self.cfy_status_badge.set_badge_style("#60A5FA", "rgba(59,130,246,0.16)")
            else:
                self.cfy_status_badge.setText(tr("画布在线待命", "Canvas Online"))
                self.cfy_status_badge.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
        elif self.vm.comfy_starting:
            self.cfy_status_badge.setText(tr("正在部署启动...", "Deploying..."))
            self.cfy_status_badge.set_badge_style("#F59E0B", "rgba(245,158,11,0.16)")
        else:
            self.cfy_status_badge.setText(tr("未启动", "Stopped"))
            self.cfy_status_badge.set_badge_style("#94A3B8", "rgba(148,163,184,0.16)")

        self.cfy_launch_btn.setVisible(not self.vm.comfy_running)
        self.cfy_launch_btn.setEnabled(not self.vm.comfy_starting)
        self.cfy_running_bar.setVisible(self.vm.comfy_running)
        if hasattr(self, "cfy_stop_top_btn"):
            self.cfy_stop_top_btn.setEnabled(self.vm.comfy_running)

        busy = self.vm.comfy_starting or self.vm.comfy_downloading_weight or bool(self.vm.comfy_installing_pack_id)
        self.cfy_main_prog.setVisible(busy)
        self.cfy_main_prog.setValue(int(self.vm.comfy_progress * 100))

        tunnel_str = self.vm.masked_url(self.vm.comfy_public_url) if self.vm.comfy_public_url else ""
        tunnel_tag = tr(f"  |  画布隧道: {tunnel_str}", f"  |  Tunnel: {tunnel_str}") if tunnel_str else ""
        self.cfy_tunnel_lbl.setText(f"{self.vm.comfy_status_message}{tunnel_tag}")

        # Preset Packs
        ready_cnt = sum(1 for p in self.vm.comfy_preset_packs if p.ready)
        total_packs = len(self.vm.comfy_preset_packs)
        self.cfy_packs_badge.setText(
            tr(f"已就绪 {ready_cnt} / {total_packs} 套", f"{ready_cnt} / {total_packs} Packs Ready")
        )
        packs_sig = (
            get_lang(),
            tuple(
                (p.id, p.ready, p.installed_models, p.total_models, p.workflows_installed)
                for p in self.vm.comfy_preset_packs
            ),
            self.vm.comfy_installing_pack_id,
            int(self.vm.comfy_progress * 100) if self.vm.comfy_installing_pack_id else 0,
            self.vm.comfy_downloading_weight,
            self.vm.dark_mode,
        )
        if packs_sig != self._last_packs_sig:
            self._last_packs_sig = packs_sig
            self._clear_layout(self.cfy_packs_container)
            for pack in self.vm.comfy_preset_packs:
                self.cfy_packs_container.addWidget(self._build_comfy_pack_row(pack))
            self.cfy_packs_widget.updateGeometry()

        self.cfy_tile_models[1].setText(
            tr(f"{self.vm.comfy_models_count} 个文件", f"{self.vm.comfy_models_count} files")
        )
        self.cfy_tile_nodes[1].setText(
            tr(f"{self.vm.comfy_custom_nodes_count} 个插件", f"{self.vm.comfy_custom_nodes_count} nodes")
        )
        self.cfy_tile_wfs[1].setText(
            tr(f"{self.vm.comfy_workflows_count} 套模板", f"{self.vm.comfy_workflows_count} templates")
        )

        # Cloud outputs list
        out_sig = (get_lang(), tuple((o.rel_path, o.mtime) for o in self.vm.comfy_recent_outputs))
        if out_sig != self._last_cfy_out_sig:
            self._last_cfy_out_sig = out_sig
            self._clear_layout(self.comfy_outputs_lay)
            if not self.vm.comfy_recent_outputs:
                empty = QLabel(tr("云端 output 目录暂无新成片", "No new outputs in cloud output/ folder"))
                empty.setStyleSheet("color: #64748B; font-size: 11.5px; padding: 12px;")
                self.comfy_outputs_lay.addWidget(empty)
            else:
                for item in self.vm.comfy_recent_outputs:
                    self.comfy_outputs_lay.addWidget(self._build_comfy_output_row(item))
            self.comfy_outputs_lay.addStretch(1)

    def _build_comfy_pack_row(self, pack: ComfyPresetPackItem) -> QFrame:
        f = QFrame()
        f.setObjectName("SubtlePanel")
        f.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        f.setMinimumHeight(88)
        hl = QHBoxLayout(f)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(4)
        t_row = QHBoxLayout()
        t_row.setSpacing(6)
        tl = QLabel(pack.title)
        tl.setWordWrap(True)
        tl.setStyleSheet("font-size: 12.5px; font-weight: 700;")
        t_row.addWidget(tl, 1)
        is_dark = self.vm.dark_mode
        bg_col = "rgba(16,185,129,0.14)" if pack.is_primary_recommended else "rgba(59,130,246,0.14)"
        if pack.is_primary_recommended:
            fg_col = "#10B981" if is_dark else "#059669"
        else:
            fg_col = "#60A5FA" if is_dark else "#2563EB"
        t_row.addWidget(PillBadge(pack.badge, fg=fg_col, bg=bg_col))
        left.addLayout(t_row)

        sc = QLabel(pack.scenario)
        sc.setWordWrap(True)
        sc.setStyleSheet("font-size: 11.5px; color: #64748B;")
        left.addWidget(sc)

        meta_prefix = tr(
            f"权重 {pack.installed_models}/{pack.total_models} · 约 {pack.approx_size_gb:.1f} GB  |  ",
            f"Weights {pack.installed_models}/{pack.total_models} · ~{pack.approx_size_gb:.1f} GB  |  ",
        )
        meta = QLabel(meta_prefix + " · ".join(pack.workflows))
        meta.setWordWrap(True)
        meta.setStyleSheet("font-family: Consolas, monospace; font-size: 10.5px; color: #64748B;")
        left.addWidget(meta)
        hl.addLayout(left, 1)

        right = QVBoxLayout()
        right.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        is_installing = self.vm.comfy_installing_pack_id == pack.id
        if pack.ready and not is_installing:
            open_b = set_btn_role(QPushButton(tr("打开画布", "Open Canvas")), "success")
            open_b.setMinimumWidth(110)
            open_b.clicked.connect(self._on_comfy_side_primary)
            rew_b = QPushButton(tr("重写模板", "Rewrite WFs"))
            rew_b.setMinimumWidth(110)
            rew_b.clicked.connect(lambda _c=False, pid=pack.id: self.vm.install_comfy_pack(pid, open_when_ready=False))
            right.addWidget(open_b)
            right.addWidget(rew_b)
        else:
            pct = int(self.vm.comfy_progress * 100)
            lbl = (
                tr(f"配齐中 {pct}%", f"Installing {pct}%")
                if is_installing
                else tr("一键配齐", "Install Pack")
            )
            inst_b = set_btn_role(QPushButton(lbl), "primary")
            inst_b.setMinimumWidth(110)
            inst_b.setToolTip(tr("一键配齐该工作流所需的模型权重与中文模板", "1-click install official models and workflows"))
            inst_b.setEnabled(not is_installing and not self.vm.comfy_downloading_weight)
            inst_b.clicked.connect(lambda _c=False, pid=pack.id: self.vm.install_comfy_pack(pid, open_when_ready=True))
            right.addWidget(inst_b)
        hl.addLayout(right)
        return f

    def _build_comfy_output_row(self, item: ComfyOutputMediaItem) -> QFrame:
        f = QFrame()
        f.setObjectName("SubtlePanel")
        hl = QHBoxLayout(f)
        hl.setContentsMargins(8, 6, 8, 6)
        hl.setSpacing(6)
        ic = tr("[视频]", "[Vid]") if item.media_type == "video" else tr("[图片]", "[Img]")
        lbl = QLabel(f"{ic} {item.filename}\n{item.size_mb:.1f} MB")
        lbl.setStyleSheet("font-size: 11px;")
        hl.addWidget(lbl, 1)
        pull_b = set_btn_role(QPushButton(tr("拉回", "Pull")), "primary")
        pull_b.setFixedWidth(56)
        pull_b.clicked.connect(lambda _c=False, it=item: self.vm.pull_comfy_output_media(it))
        hl.addWidget(pull_b)
        return f

    def _api_snippets(self) -> Dict[str, str]:
        base_host = self.vm.normalized_base_url or "https://xxxx.gradio.live"
        shown_host = self.vm.masked_url(base_host)
        oai_base_real = f"{base_host}/v1"
        oai_base_shown = f"{shown_host}/v1"
        key = self.vm.api_access_key if self.vm.api_key_enabled else "sk-no-key-required"
        repo = self.vm.current_claude_model_repo()
        local_url = self.vm.local_gateway_url

        py_msg = tr("帮我设计一个高并发网关架构", "Design a high-concurrency API gateway architecture")
        oai_curl_msg = tr("用三句话解释量子纠缠", "Explain quantum entanglement in three sentences")
        ant_curl_msg = tr("分析 Rust 所有权机制的核心优势", "Explain the core advantages of Rust ownership")
        ps_comment = tr("# PowerShell 直连云端隧道", "# PowerShell (Direct Cloud Tunnel)")

        def make_py(b: str) -> str:
            return (
                "from openai import OpenAI\n\n"
                f'client = OpenAI(base_url="{b}", api_key="{key}")\n'
                "stream = client.chat.completions.create(\n"
                f'    model="{repo}",\n'
                f'    messages=[{{"role": "user", "content": "{py_msg}"}}],\n'
                "    stream=True,\n"
                ")\n"
                "for chunk in stream:\n"
                "    delta = chunk.choices[0].delta\n"
                '    if getattr(delta, "reasoning_content", None):\n'
                '        print(delta.reasoning_content, end="", flush=True)\n'
                "    if delta.content:\n"
                '        print(delta.content, end="", flush=True)'
            )

        oai_curl = (
            f"curl {oai_base_real}/chat/completions \\\n"
            '  -H "Content-Type: application/json" \\\n'
            f'  -H "Authorization: Bearer {key}" \\\n'
            f'  -d \'{{"model": "{repo}", "stream": true, "messages": [{{"role": "user", "content": "{oai_curl_msg}"}}]}}\''
        )
        ant_curl = (
            f"curl {base_host}/v1/messages \\\n"
            '  -H "Content-Type: application/json" \\\n'
            f'  -H "x-api-key: {key}" \\\n'
            '  -H "anthropic-version: 2023-06-01" \\\n'
            f'  -d \'{{"model": "{repo}", "max_tokens": 2048, "stream": true, "messages": [{{"role": "user", "content": "{ant_curl_msg}"}}]}}\''
        )
        local_ps = (
            "Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue\n"
            f'$env:ANTHROPIC_BASE_URL="{local_url}"\n'
            '$env:ANTHROPIC_AUTH_TOKEN="sk-omnihub-local"\n'
            '$env:CLAUDE_CODE_ATTRIBUTION_HEADER="0"\n'
            f'$env:ANTHROPIC_MODEL="{repo}"\n'
            "claude"
        )
        claude_ps = (
            "Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue\n"
            f'$env:ANTHROPIC_BASE_URL="{base_host}"\n'
            f'$env:ANTHROPIC_AUTH_TOKEN="{key}"\n'
            '$env:CLAUDE_CODE_ATTRIBUTION_HEADER="0"\n'
            f'$env:ANTHROPIC_MODEL="{repo}"\n'
            "claude"
        )
        claude_ps_shown = (
            f'{ps_comment}\n'
            "Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue\n"
            f'$env:ANTHROPIC_BASE_URL="{shown_host}"\n'
            f'$env:ANTHROPIC_AUTH_TOKEN="{key}"\n'
            '$env:CLAUDE_CODE_ATTRIBUTION_HEADER="0"\n'
            f'$env:ANTHROPIC_MODEL="{repo}"\n\n'
            "# Git Bash / WSL\n"
            "unset ANTHROPIC_API_KEY\n"
            f'export ANTHROPIC_BASE_URL="{shown_host}"\n'
            f'export ANTHROPIC_AUTH_TOKEN="{key}"\n'
            'export CLAUDE_CODE_ATTRIBUTION_HEADER="0"\n'
            f'export ANTHROPIC_MODEL="{repo}"'
        )
        claude_sh = (
            "unset ANTHROPIC_API_KEY\n"
            f'export ANTHROPIC_BASE_URL="{base_host}"\n'
            f'export ANTHROPIC_AUTH_TOKEN="{key}"\n'
            'export CLAUDE_CODE_ATTRIBUTION_HEADER="0"\n'
            f'export ANTHROPIC_MODEL="{repo}"'
        )
        return {
            "repo": repo,
            "oai_base": oai_base_real,
            "oai_base_shown": oai_base_shown,
            "oai_chat": f"{oai_base_real}/chat/completions",
            "oai_chat_shown": f"{oai_base_shown}/chat/completions",
            "oai_py": make_py(oai_base_real),
            "oai_py_shown": make_py(oai_base_shown),
            "oai_curl": oai_curl,
            "ant_base": base_host,
            "ant_base_shown": shown_host,
            "ant_msg": f"{base_host}/v1/messages",
            "ant_msg_shown": f"{shown_host}/v1/messages",
            "ant_curl": ant_curl,
            "local_ps": local_ps,
            "claude_ps": claude_ps,
            "claude_ps_shown": claude_ps_shown,
            "claude_sh": claude_sh,
        }

    def _refresh_api_gateway_cards(self) -> None:
        sn = self._api_snippets()

        # 0. Top readiness banner
        loaded_spec = self.vm.active_loaded_llm_spec
        if not self.vm.is_connected:
            self.claude_banner_dot.set_color("#F59E0B")
            self.claude_banner_lbl.setText(
                tr(
                    "尚未连接云端 Colab GPU：请先前往「1. 算力与模型」唤醒或连接实例并加载编程模型。",
                    "Cloud GPU offline: go to '1. Cloud & Models' to wake a runtime and load a coding model first.",
                )
            )
            self.claude_goto_models_btn.setVisible(True)
        elif loaded_spec is None:
            self.claude_banner_dot.set_color("#F59E0B")
            self.claude_banner_lbl.setText(
                tr(
                    "Colab 实例已在线，但尚未加载开源编程 / 大语言模型到显存（推荐 Devstral Small 2 或 Qwen3-Coder 30B）。",
                    "Colab is online, but no coding/LLM model is loaded in VRAM yet (Devstral Small 2 or Qwen3-Coder 30B recommended).",
                )
            )
            self.claude_goto_models_btn.setVisible(True)
        else:
            self.claude_banner_dot.set_color("#10B981")
            ctx_k = self.vm.loaded_context_length // 1024 if self.vm.loaded_context_length else self.vm.context_length_k
            self.claude_banner_lbl.setText(
                tr(
                    f"云端编程模型已就绪：{loaded_spec.name}（上下文 {ctx_k}K）· 本地网关自动路由中",
                    f"Cloud Coding Model Ready: {loaded_spec.name} ({ctx_k}K Context) · Auto-routed via local gateway",
                )
            )
            self.claude_goto_models_btn.setVisible(False)

        # 1. Local Fixed-Port Gateway Card
        if self.vm.local_gateway_running:
            self.local_gw_status_badge.setText(
                tr(f"运行中 · {self.vm.local_gateway_url}", f"Running · {self.vm.local_gateway_url}")
            )
            self.local_gw_status_badge.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
            self.local_gw_toggle_btn.setText(tr("停止网关", "Stop"))
        else:
            self.local_gw_status_badge.setText(tr("已停止", "Stopped"))
            self.local_gw_status_badge.set_badge_style("#94A3B8", "rgba(148,163,184,0.16)")
            self.local_gw_toggle_btn.setText(tr("启动网关", "Start"))

        self.local_gw_url_lbl.setText(self.vm.local_gateway_url)
        if not self.local_gw_port_spin.hasFocus():
            self.local_gw_port_spin.setValue(self.vm.local_gateway_port)

        self.local_gw_probe_btn.setEnabled(not self.vm.gateway_probe_busy)
        self.local_gw_probe_btn.setText(
            tr("正在测速...", "Probing...")
            if self.vm.gateway_probe_busy
            else tr("一键测试全链路连通性", "Test End-to-End Connection")
        )
        if self.vm.gateway_probe_message:
            self.local_gw_probe_lbl.setText(self.vm.gateway_probe_message)
            if self.vm.gateway_probe_ok is True:
                self.local_gw_probe_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #10B981;")
            elif self.vm.gateway_probe_ok is False:
                self.local_gw_probe_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #F59E0B;")
            else:
                self.local_gw_probe_lbl.setStyleSheet("font-size: 11.5px; color: #60A5FA;")
        else:
            self.local_gw_probe_lbl.setText(
                tr(
                    "点击左侧「一键测试」可立即验证：本地网关 → Colab 隧道 → 当前显存模型推理",
                    "Click 'Test Connection' to verify: Local Gateway -> Colab Tunnel -> Active Model",
                )
            )
            self.local_gw_probe_lbl.setStyleSheet("font-size: 11.5px; color: #64748B;")
        self.local_gw_stats_lbl.setText(
            tr(f"本地已转发: {self.vm.local_gateway_forwarded} 次", f"Forwarded: {self.vm.local_gateway_forwarded}")
        )

        # 2. Claude Code CLI & Official Claude Desktop Cards
        if self.vm.claude_cli_installed:
            ver_str = self.vm.claude_cli_version or "OK"
            self.cli_status_badge.setText(tr(f"已就绪 · {ver_str}", f"Ready · {ver_str}"))
            self.cli_status_badge.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
            self.cli_install_box.setVisible(False)
        else:
            self.cli_status_badge.setText(tr("未检测到 CLI", "CLI Not Found"))
            self.cli_status_badge.set_badge_style("#F59E0B", "rgba(245,158,11,0.16)")
            self.cli_install_box.setVisible(True)

        if not self.claude_proj_input.hasFocus():
            self.claude_proj_input.setText(self.vm.claude_project_dir)
        self.restore_settings_btn.setEnabled(self.vm.claude_settings_has_backup)

        if self.vm.claude_desktop_installed:
            self.desk_status_badge.setText(tr("本机已安装", "Installed"))
            self.desk_status_badge.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
            self.open_desk_btn.setEnabled(True)
        else:
            self.desk_status_badge.setText(tr("未安装客户端", "Not Installed"))
            self.desk_status_badge.set_badge_style("#94A3B8", "rgba(148,163,184,0.16)")
            self.open_desk_btn.setEnabled(False)

        self.desk_gw_url_lbl.setText(self.vm.local_gateway_url)
        self.desk_gw_key_lbl.setText("sk-omnihub-local")
        self.desk_model_lbl.setText(sn["repo"])

        # 3. Advanced Direct Cloud Gateway Section
        self.api_req_count_lbl.setText(
            tr(f"累计 API 请求: {self.vm.api_request_count} 次", f"Total API Requests: {self.vm.api_request_count}")
        )
        self.api_auth_chk.setChecked(self.vm.api_key_enabled)
        self.api_key_row_w.setVisible(self.vm.api_key_enabled)
        if not self.api_key_input.hasFocus():
            self.api_key_input.setText(self.vm.api_access_key)

        loaded_spec = self.vm.active_loaded_llm_spec
        disp_name = loaded_spec.name if loaded_spec else self.vm.active_model_spec.name
        if not self.vm.is_any_llm_loaded_in_vram:
            self.api_coresident_hint.setText(
                tr(
                    f"提示：请先在左侧点击「加载到显存」装载 {disp_name}",
                    f"Tip: Click 'Load to VRAM' on the left to load {disp_name} first",
                )
            )
            self.api_coresident_hint.setStyleSheet("color: #F59E0B; font-size: 11.5px;")
        elif len(self.vm.loaded_model_ids) > 1:
            self.api_coresident_hint.setText(
                tr(
                    f"多模型共驻已激活：外部 API 可随时调用 {disp_name}",
                    f"Multi-model co-residency active: external APIs can call {disp_name} anytime",
                )
            )
            self.api_coresident_hint.setStyleSheet("color: #10B981; font-size: 11.5px;")
        else:
            self.api_coresident_hint.setText(
                tr(f"{disp_name} 网关已就绪", f"{disp_name} API Gateway Ready")
            )
            self.api_coresident_hint.setStyleSheet("color: #10B981; font-size: 11.5px;")

        self.oai_base_lbl.setText(sn["oai_base_shown"])
        self.oai_chat_lbl.setText(sn["oai_chat_shown"])
        self.oai_model_lbl.setText(sn["repo"])
        self.oai_code_box.setPlainText(sn["oai_py_shown"])

        self.ant_base_lbl.setText(sn["ant_base_shown"])
        self.ant_msg_lbl.setText(sn["ant_msg_shown"])
        self.ant_code_box.setPlainText(sn["claude_ps_shown"])

