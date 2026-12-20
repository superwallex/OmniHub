"""
Page 2 ("3. Media Studio" — clean 2-column split matching Option B) and
Page 3 ("4. ComfyUI Studio" — 2-column node workflow workspace) for OmniHub Windows Client.
"""
from __future__ import annotations

from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from windows_app.models import (
    COMFY_WEIGHT_SUBFOLDERS,
    IMAGE_RESOLUTIONS,
    PRESET_TEMPLATES,
    VIDEO_DURATION_PRESETS,
    VIDEO_RESOLUTIONS,
    ModelModality,
    get_lang,
    get_local_save_dir,
    is_en,
    open_path_in_os,
    snap_video_frames,
    tr,
)
from windows_app.theme import icon_glyph
from windows_app.widgets import (
    AutoHeightStackedWidget,
    FrameDropWell,
    MediaPreviewWidget,
    ModeRadioCard,
    PillBadge,
    WorkspaceCard,
    set_btn_role,
)


class MediaAndComfyPagesMixin:
    """Builds and refreshes Page 2 (Media & Chat Studio) and Page 3 (ComfyUI Studio)."""

    # ═══════════════════════════════════════════════════════════════════════════
    # PAGE 2: 3. MULTIMODAL MEDIA & CHAT STUDIO (Option B Split Layout)
    # ═══════════════════════════════════════════════════════════════════════════

    def _build_media_studio_page(self) -> QWidget:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(20, 14, 20, 16)
        vbox.setSpacing(12)

        # Top slim switcher bar: Quick studio model pills + Presets + Output folder
        top_bar = QFrame()
        top_bar.setObjectName("SubtlePanel")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(10, 6, 10, 6)
        tb_lay.setSpacing(6)

        lbl = QLabel(tr("创作模型:", "Active Studio:"))
        lbl.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #64748B;")
        tb_lay.addWidget(lbl)

        self._media_model_pills_lay = QHBoxLayout()
        self._media_model_pills_lay.setSpacing(6)
        self._media_model_pills: Dict[str, QPushButton] = {}
        tb_lay.addLayout(self._media_model_pills_lay)
        tb_lay.addStretch(1)

        self.ms_vram_pill = PillBadge(tr("待加载", "Not Loaded"), fg="#D97706", bg="rgba(245,158,11,0.14)")
        tb_lay.addWidget(self.ms_vram_pill)

        self.media_goto_load_btn = set_btn_role(QPushButton(tr("去装载显存 →", "Load VRAM →")), "ghost")
        self.media_goto_load_btn.clicked.connect(lambda: self.vm.set_active_nav_page("cloud_models"))
        tb_lay.addWidget(self.media_goto_load_btn)

        self.preset_btn = QPushButton(tr("示例模板", "Presets"))
        self.preset_menu = QMenu(self)
        self.preset_btn.setMenu(self.preset_menu)
        tb_lay.addWidget(self.preset_btn)

        open_out_btn = QPushButton(tr("输出目录", "Output Folder"))
        open_out_btn.clicked.connect(lambda: open_path_in_os(get_local_save_dir()))
        tb_lay.addWidget(open_out_btn)
        vbox.addWidget(top_bar)

        # Main 2-column split: Left Controls (440px scrollable) | Right Stage (expanding)
        split = QHBoxLayout()
        split.setSpacing(16)

        # ── Left Controls Column ──
        left_scroll = QScrollArea()
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setFixedWidth(478)
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_w = QWidget()
        left_w.setFixedWidth(454)
        left_lay = QVBoxLayout(left_w)
        left_lay.setContentsMargins(0, 0, 6, 0)
        left_lay.setSpacing(12)

        # Compact Mode Switcher
        mode_card = QFrame()
        mode_card.setObjectName("WorkspaceCard")
        mc_lay = QVBoxLayout(mode_card)
        mc_lay.setContentsMargins(14, 10, 14, 10)
        mc_lay.setSpacing(8)
        mc_hdr = QHBoxLayout()
        self.ms_title_lbl = QLabel()
        self.ms_title_lbl.setStyleSheet("font-size: 14px; font-weight: 800;")
        mc_hdr.addWidget(self.ms_title_lbl)
        self.ms_repo_pill = PillBadge("", fg="#64748B", bg="rgba(148,163,184,0.16)", mono=True)
        mc_hdr.addWidget(self.ms_repo_pill)
        mc_hdr.addStretch(1)
        self.ms_coresident_pill = PillBadge("", fg="#2563EB", bg="rgba(59,130,246,0.14)")
        self.ms_coresident_pill.setVisible(False)
        mc_hdr.addWidget(self.ms_coresident_pill)
        mc_lay.addLayout(mc_hdr)

        self.ms_summary_lbl = QLabel()
        self.ms_summary_lbl.setWordWrap(True)
        self.ms_summary_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        mc_lay.addWidget(self.ms_summary_lbl)

        self.mode_buttons_row = QHBoxLayout()
        self.mode_buttons_row.setSpacing(8)
        mc_lay.addLayout(self.mode_buttons_row)
        left_lay.addWidget(mode_card)

        # Left Form Stack: 0 = Video/Audio, 1 = Image, 2 = Chat/VLM
        self.media_form_stack = AutoHeightStackedWidget()
        self.media_form_stack.addWidget(self._build_video_left_controls())
        self.media_form_stack.addWidget(self._build_image_left_controls())
        self.media_form_stack.addWidget(self._build_chat_left_controls())
        left_lay.addWidget(self.media_form_stack)
        left_lay.addStretch(1)

        left_scroll.setWidget(left_w)
        split.addWidget(left_scroll)

        # ── Right Stage Column (Page 0 = Media Preview + Local Gallery, Page 1 = Chat Transcript) ──
        self.media_stage_stack = QStackedWidget()

        # Stage Page 0: Large MediaPreviewWidget + Horizontal/Compact Local Library
        media_stage = QWidget()
        ms_lay = QVBoxLayout(media_stage)
        ms_lay.setContentsMargins(0, 0, 0, 0)
        ms_lay.setSpacing(12)

        self.media_preview = MediaPreviewWidget()
        self.media_preview.setMinimumHeight(400)
        ms_lay.addWidget(self.media_preview, 1)

        lib_card = WorkspaceCard(
            tr("本机成片库", "Local Output Library"),
            tr("点击历史作品立即回放，自动保存至 Videos/OmniHub", "Click any output to preview; auto-saved to Videos/OmniHub"),
        )
        lib_scroll = QScrollArea()
        lib_scroll.setWidgetResizable(True)
        lib_scroll.setFixedHeight(140)
        lib_w = QWidget()
        self.local_gallery_lay = QHBoxLayout(lib_w)
        self.local_gallery_lay.setContentsMargins(0, 0, 0, 4)
        self.local_gallery_lay.setSpacing(8)
        lib_scroll.setWidget(lib_w)
        lib_card.body.addWidget(lib_scroll)
        ms_lay.addWidget(lib_card)
        self.media_stage_stack.addWidget(media_stage)

        # Stage Page 1: Spacious Multi-Turn Chat & Reasoning Transcript
        chat_stage = QWidget()
        cs_lay = QVBoxLayout(chat_stage)
        cs_lay.setContentsMargins(0, 0, 0, 0)
        cs_lay.setSpacing(10)

        conv_hdr_btns = QWidget()
        ch_lay = QHBoxLayout(conv_hdr_btns)
        ch_lay.setContentsMargins(0, 0, 0, 0)
        ch_lay.setSpacing(6)
        to_api_btn = QPushButton(tr("前往 Claude 网关 →", "Open Claude Gateway →"))
        to_api_btn.clicked.connect(lambda: self.vm.set_active_nav_page("claude_coding"))
        clr_chat_btn = QPushButton(tr("清空对话", "Clear Chat"))
        clr_chat_btn.clicked.connect(self._clear_chat_history)
        ch_lay.addWidget(to_api_btn)
        ch_lay.addWidget(clr_chat_btn)

        conv_card = WorkspaceCard(
            tr("对话与深度推理记录", "Conversation & Deep Reasoning Transcript"),
            tr("流式显示思考过程与最终答复", "Streaming chain-of-thought and final response"),
            trailing=conv_hdr_btns,
        )
        conv_scroll = QScrollArea()
        conv_scroll.setWidgetResizable(True)
        conv_w = QWidget()
        self.chat_turns_container = QVBoxLayout(conv_w)
        self.chat_turns_container.setContentsMargins(0, 0, 4, 0)
        self.chat_turns_container.setSpacing(10)
        conv_scroll.setWidget(conv_w)
        conv_card.body.addWidget(conv_scroll, 1)
        cs_lay.addWidget(conv_card, 1)
        self.media_stage_stack.addWidget(chat_stage)

        split.addWidget(self.media_stage_stack, 1)
        vbox.addLayout(split, 1)
        return page

    def _build_video_left_controls(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        self.video_frames_card = WorkspaceCard(
            tr("首尾关键帧参考图", "Start & End Keyframes"),
            tr("上传首帧或尾帧控制构图与运镜过渡", "Upload start/end frames to guide composition & motion"),
        )
        wells_row = QHBoxLayout()
        wells_row.setSpacing(8)
        self.video_first_well = FrameDropWell(tr("起始首帧", "Start Frame"), tr("拖拽/点击选择", "Drop / click"))
        self.video_last_well = FrameDropWell(tr("结束尾帧 (可选)", "End Frame (Opt)"), tr("拖拽/点击选择", "Drop / click"))
        wells_row.addWidget(self.video_first_well, 1)
        wells_row.addWidget(self.video_last_well, 1)
        self.video_frames_card.body.addLayout(wells_row)
        lay.addWidget(self.video_frames_card)

        p_card = WorkspaceCard(tr("画面与音频提示词", "Video & Audio Prompts"))
        p_card.body.addWidget(QLabel(tr("视觉画面与运镜描述", "Visual & Camera Prompt")))
        self.vid_visual_edit = QPlainTextEdit(self.vm.visual_prompt)
        self.vid_visual_edit.setPlaceholderText(tr("输入主体、构图、运镜与光影描述...", "Describe subject, camera, and lighting..."))
        self.vid_visual_edit.setFixedHeight(88)
        self.vid_visual_edit.textChanged.connect(self._on_vid_visual_edited)
        p_card.body.addWidget(self.vid_visual_edit)

        p_card.body.addWidget(QLabel(tr("环境音效与对白（可选）", "Soundscape & Dialogue (Optional)")))
        self.vid_sound_edit = QPlainTextEdit(self.vm.soundscape_prompt)
        self.vid_sound_edit.setFixedHeight(50)
        self.vid_sound_edit.textChanged.connect(
            lambda: setattr(self.vm, "soundscape_prompt", self.vid_sound_edit.toPlainText())
        )
        p_card.body.addWidget(self.vid_sound_edit)

        p_card.body.addWidget(QLabel(tr("背景音乐风格（可选）", "Background Music (Optional)")))
        self.vid_music_edit = QPlainTextEdit(self.vm.music_prompt)
        self.vid_music_edit.setFixedHeight(48)
        self.vid_music_edit.textChanged.connect(
            lambda: setattr(self.vm, "music_prompt", self.vid_music_edit.toPlainText())
        )
        p_card.body.addWidget(self.vid_music_edit)
        lay.addWidget(p_card)

        # Video Params Card (moved cleanly out of left sidebar!)
        par_card = WorkspaceCard(tr("规格与采样参数", "Resolution & Sampling"))
        par_card.body.addWidget(QLabel(tr("视频分辨率", "Video Resolution")))
        self.vid_res_combo = QComboBox()
        for r in VIDEO_RESOLUTIONS:
            self.vid_res_combo.addItem(r.label, r.id)
        vr_idx = self.vid_res_combo.findData(self.vm.selected_video_res.id)
        if vr_idx >= 0:
            self.vid_res_combo.setCurrentIndex(vr_idx)
        self.vid_res_combo.currentIndexChanged.connect(self._on_vid_res_changed)
        par_card.body.addWidget(self.vid_res_combo)

        init_fr = snap_video_frames(self.vm.num_frames)
        fr_hdr = QHBoxLayout()
        fr_hdr.addWidget(QLabel(tr("视频时长 / 帧数", "Duration / Frames")))
        self.vid_frames_lbl = QLabel(
            tr(f"{init_fr} 帧 · 约 {init_fr / 24.0:.1f} 秒", f"{init_fr} frames · ~{init_fr / 24.0:.1f}s")
        )
        self.vid_frames_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; color: #60A5FA;")
        fr_hdr.addWidget(self.vid_frames_lbl, 0, Qt.AlignmentFlag.AlignRight)
        par_card.body.addLayout(fr_hdr)

        self.vid_frames_slider = QSlider(Qt.Orientation.Horizontal)
        self.vid_frames_slider.setRange(90, 362)
        self.vid_frames_slider.setValue(init_fr)
        self.vid_frames_slider.valueChanged.connect(self._on_vid_frames_changed)
        par_card.body.addWidget(self.vid_frames_slider)

        dur_chips = QHBoxLayout()
        dur_chips.setSpacing(4)
        for fr_val, d_txt in VIDEO_DURATION_PRESETS:
            b = QPushButton(d_txt)
            b.setFixedHeight(24)
            b.setMinimumWidth(0)
            b.setStyleSheet("QPushButton { padding: 2px 4px; font-size: 11px; }")
            b.clicked.connect(lambda _c=False, f=fr_val: self.vid_frames_slider.setValue(f))
            dur_chips.addWidget(b)
        par_card.body.addLayout(dur_chips)

        vs_hdr = QHBoxLayout()
        vs_hdr.addWidget(QLabel(tr("采样步数", "Sampling Steps")))
        self.vid_steps_lbl = QLabel(tr(f"{self.vm.inference_steps} 步", f"{self.vm.inference_steps} steps"))
        self.vid_steps_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        vs_hdr.addWidget(self.vid_steps_lbl, 0, Qt.AlignmentFlag.AlignRight)
        par_card.body.addLayout(vs_hdr)

        self.vid_steps_slider = QSlider(Qt.Orientation.Horizontal)
        self.vid_steps_slider.setRange(10, 60)
        self.vid_steps_slider.setSingleStep(5)
        self.vid_steps_slider.setValue(max(10, min(60, self.vm.inference_steps)))
        self.vid_steps_slider.valueChanged.connect(self._on_vid_steps_changed)
        par_card.body.addWidget(self.vid_steps_slider)

        par_card.body.addLayout(self._build_seed_and_batch_controls(is_video=True))
        par_card.body.addLayout(self._build_generate_action_bar("vid"))
        lay.addWidget(par_card)
        return w

    def _build_image_left_controls(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        self.img_refs_card = WorkspaceCard(
            tr("指令修图 / 风格重绘参考图", "Reference Image(s)"),
            tr("上传原图并用自然语言修改（Qwen-Image-2.1 支持双图融合）", "Upload source image(s) for editing or restyling"),
        )
        r_row = QHBoxLayout()
        r_row.setSpacing(8)
        self.img_ref1_well = FrameDropWell(tr("主参考图 1", "Reference 1"), tr("拖拽/点击上传", "Drop / click"))
        self.img_ref2_well = FrameDropWell(tr("融合参考图 2 (可选)", "Reference 2 (Opt)"), tr("拖拽/点击上传", "Drop / click"))
        r_row.addWidget(self.img_ref1_well, 1)
        r_row.addWidget(self.img_ref2_well, 1)
        self.img_refs_card.body.addLayout(r_row)
        lay.addWidget(self.img_refs_card)

        p_card = WorkspaceCard(tr("图像生成提示词", "Image Prompts"))
        p_card.body.addWidget(QLabel(tr("正向提示词 (Prompt)", "Positive Prompt")))
        self.img_visual_edit = QPlainTextEdit(self.vm.visual_prompt)
        self.img_visual_edit.setPlaceholderText(tr("描述画面主体、光影质感或海报排版文字...", "Describe subject, lighting, or quoted typography..."))
        self.img_visual_edit.setFixedHeight(92)
        self.img_visual_edit.textChanged.connect(self._on_img_visual_edited)
        p_card.body.addWidget(self.img_visual_edit)

        p_card.body.addWidget(QLabel(tr("反向提示词 Negative Prompt（可选）", "Negative Prompt (Optional)")))
        self.img_neg_edit = QPlainTextEdit(self.vm.negative_prompt)
        self.img_neg_edit.setFixedHeight(48)
        self.img_neg_edit.textChanged.connect(
            lambda: setattr(self.vm, "negative_prompt", self.img_neg_edit.toPlainText())
        )
        p_card.body.addWidget(self.img_neg_edit)
        lay.addWidget(p_card)

        par_card = WorkspaceCard(tr("画幅与采样参数", "Size & Sampling"))
        par_card.body.addWidget(QLabel(tr("输出画幅", "Aspect Ratio & Size")))
        self.img_res_combo = QComboBox()
        for r in IMAGE_RESOLUTIONS:
            self.img_res_combo.addItem(r.label, r.id)
        ir_idx = self.img_res_combo.findData(self.vm.selected_image_res.id)
        if ir_idx >= 0:
            self.img_res_combo.setCurrentIndex(ir_idx)
        self.img_res_combo.currentIndexChanged.connect(self._on_img_res_changed)
        par_card.body.addWidget(self.img_res_combo)

        is_hdr = QHBoxLayout()
        is_hdr.addWidget(QLabel(tr("采样步数", "Sampling Steps")))
        self.img_steps_lbl = QLabel(tr(f"{self.vm.inference_steps} 步", f"{self.vm.inference_steps} steps"))
        self.img_steps_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        is_hdr.addWidget(self.img_steps_lbl, 0, Qt.AlignmentFlag.AlignRight)
        par_card.body.addLayout(is_hdr)

        self.img_steps_slider = QSlider(Qt.Orientation.Horizontal)
        self.img_steps_slider.setRange(4, 50)
        self.img_steps_slider.setValue(max(4, min(50, self.vm.inference_steps)))
        self.img_steps_slider.valueChanged.connect(self._on_img_steps_changed)
        par_card.body.addWidget(self.img_steps_slider)

        self.denoise_box = QWidget()
        dn_lay = QVBoxLayout(self.denoise_box)
        dn_lay.setContentsMargins(0, 0, 0, 0)
        dn_lay.setSpacing(4)
        dn_hdr = QHBoxLayout()
        dn_hdr.addWidget(QLabel(tr("重绘幅度 (Denoising)", "Denoising Strength")))
        self.denoise_lbl = QLabel(f"{self.vm.denoising_strength:.2f}")
        self.denoise_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        dn_hdr.addWidget(self.denoise_lbl, 0, Qt.AlignmentFlag.AlignRight)
        dn_lay.addLayout(dn_hdr)
        self.denoise_slider = QSlider(Qt.Orientation.Horizontal)
        self.denoise_slider.setRange(20, 100)
        self.denoise_slider.setValue(int(round(self.vm.denoising_strength * 100)))
        self.denoise_slider.valueChanged.connect(self._on_denoise_changed)
        dn_lay.addWidget(self.denoise_slider)
        par_card.body.addWidget(self.denoise_box)

        par_card.body.addLayout(self._build_seed_and_batch_controls(is_video=False))
        par_card.body.addLayout(self._build_generate_action_bar("img"))
        lay.addWidget(par_card)
        return w

    def _build_chat_left_controls(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        self.vlm_images_card = WorkspaceCard(
            tr("待分析视觉图像", "Vision Input Images"),
            tr("拖入 1~2 张图片进行画面解析、OCR 或代码截图排错", "Drop 1-2 images for scene analysis, OCR, or UI/error inspection"),
        )
        vlm_row = QHBoxLayout()
        vlm_row.setSpacing(8)
        self.vlm_img1_well = FrameDropWell(tr("输入图像 1", "Image 1"), tr("拖拽/点击选择", "Drop / click"))
        self.vlm_img2_well = FrameDropWell(tr("对比图像 2 (可选)", "Image 2 (Opt)"), tr("拖拽/点击选择", "Drop / click"))
        vlm_row.addWidget(self.vlm_img1_well, 1)
        vlm_row.addWidget(self.vlm_img2_well, 1)
        self.vlm_images_card.body.addLayout(vlm_row)
        lay.addWidget(self.vlm_images_card)

        q_card = WorkspaceCard(tr("问题与指令输入", "Prompt & Instruction"))
        self.llm_prompt_edit = QPlainTextEdit()
        self.llm_prompt_edit.setPlaceholderText(
            tr("输入问题、代码需求或视觉分析指令 (Ctrl+Enter 发送)...", "Enter prompt, coding request, or visual instruction (Ctrl+Enter)...")
        )
        self.llm_prompt_edit.setFixedHeight(120)
        self.llm_prompt_edit.textChanged.connect(self._on_llm_prompt_edited)
        q_card.body.addWidget(self.llm_prompt_edit)

        self.thinking_chk = QCheckBox(tr("启用深度思考链 (Thinking Mode)", "Enable Thinking Mode (CoT)"))
        self.thinking_chk.setChecked(self.vm.enable_thinking)
        self.thinking_chk.toggled.connect(self._on_thinking_toggled)
        q_card.body.addWidget(self.thinking_chk)

        self.effort_box = QWidget()
        ef_lay = QVBoxLayout(self.effort_box)
        ef_lay.setContentsMargins(0, 0, 0, 0)
        ef_lay.setSpacing(4)
        ef_lay.addWidget(QLabel(tr("思考深度 (Reasoning Effort)", "Reasoning Effort")))
        ef_btns = QHBoxLayout()
        ef_btns.setSpacing(4)
        self._effort_btns: Dict[str, QPushButton] = {}
        for ef_id, ef_lbl in (
            ("low", tr("精简", "Low")),
            ("medium", tr("均衡", "Med")),
            ("high", tr("深入", "High")),
            ("xhigh", tr("极深", "XHigh")),
        ):
            b = QPushButton(ef_lbl)
            b.setFixedHeight(26)
            b.clicked.connect(lambda _c=False, eid=ef_id: self.vm.set_reasoning_effort(eid))
            ef_btns.addWidget(b)
            self._effort_btns[ef_id] = b
        ef_lay.addLayout(ef_btns)
        q_card.body.addWidget(self.effort_box)

        tok_hdr = QHBoxLayout()
        tok_hdr.addWidget(QLabel(tr("最大输出长度", "Max Output Tokens")))
        self.max_tok_lbl = QLabel(str(self.vm.max_new_tokens))
        self.max_tok_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        tok_hdr.addWidget(self.max_tok_lbl, 0, Qt.AlignmentFlag.AlignRight)
        q_card.body.addLayout(tok_hdr)
        self.max_tok_slider = QSlider(Qt.Orientation.Horizontal)
        self.max_tok_slider.setRange(1024, 65536)
        self.max_tok_slider.setSingleStep(512)
        self.max_tok_slider.setValue(self.vm.max_new_tokens)
        self.max_tok_slider.valueChanged.connect(self._on_max_tokens_changed)
        q_card.body.addWidget(self.max_tok_slider)

        tmp_hdr = QHBoxLayout()
        tmp_hdr.addWidget(QLabel(tr("采样温度 (Temperature)", "Temperature")))
        self.temp_lbl = QLabel(f"{self.vm.temperature:.2f} · Top-P {self.vm.top_p:.2f} · Top-K 20")
        self.temp_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 10.5px; color: #64748B;")
        tmp_hdr.addWidget(self.temp_lbl, 0, Qt.AlignmentFlag.AlignRight)
        q_card.body.addLayout(tmp_hdr)
        self.temp_slider = QSlider(Qt.Orientation.Horizontal)
        self.temp_slider.setRange(10, 150)
        self.temp_slider.setValue(int(round(self.vm.temperature * 100)))
        self.temp_slider.valueChanged.connect(self._on_temp_changed)
        q_card.body.addWidget(self.temp_slider)

        q_card.body.addLayout(self._build_generate_action_bar("llm"))
        lay.addWidget(q_card)
        return w

    def _build_seed_and_batch_controls(self, is_video: bool) -> QVBoxLayout:
        lay = QVBoxLayout()
        lay.setSpacing(6)

        seed_row = QHBoxLayout()
        seed_row.addWidget(QLabel(tr("随机种子", "Seed")))
        spin = QSpinBox()
        spin.setRange(0, 2147483647)
        spin.setValue(self.vm.seed)
        spin.valueChanged.connect(lambda v: setattr(self.vm, "seed", int(v)))
        seed_row.addWidget(spin, 1)
        chk = QCheckBox(tr("随机", "Random"))
        chk.setChecked(self.vm.randomize_seed)
        chk.toggled.connect(self._sync_rand_seed)
        seed_row.addWidget(chk)
        lay.addLayout(seed_row)

        lay.addWidget(QLabel(tr("批量连抽", "Batch Count")))
        b_row = QHBoxLayout()
        b_row.setSpacing(4)
        btns: Dict[int, QPushButton] = {}
        for n in (1, 2, 3, 4):
            btn_lbl = f"{n}x" if is_en() else (f"{n} 条" if is_video else f"{n} 张")
            b = QPushButton(btn_lbl)
            b.setFixedHeight(26)
            b.clicked.connect(lambda _c=False, cnt=n: self._set_batch_count(cnt))
            b_row.addWidget(b)
            btns[n] = b
        lay.addLayout(b_row)

        if is_video:
            self.vid_seed_spin = spin
            self.vid_rand_chk = chk
            self._vid_batch_btns = btns
        else:
            self.img_seed_spin = spin
            self.img_rand_chk = chk
            self._img_batch_btns = btns
        return lay

    def _refresh_media_studio_page(self) -> None:
        pal = self.palette_obj
        spec = self.vm.active_model_spec

        # Refresh quick media/chat model switcher pills (exclude comfyui_studio)
        studio_models = [m for m in self.vm.all_available_models if m.modality != ModelModality.COMFY_UI]
        pills_sig = (get_lang(), tuple(m.id for m in studio_models))
        if getattr(self, "_last_media_pills_sig", None) != pills_sig:
            self._last_media_pills_sig = pills_sig
            self._clear_layout(self._media_model_pills_lay)
            self._media_model_pills.clear()
            for m in studio_models:
                pb = QPushButton(m.name)
                pb.setFixedHeight(26)
                pb.setCursor(Qt.CursorShape.PointingHandCursor)
                pb.clicked.connect(lambda _c=False, mid=m.id: self._select_media_studio_model(mid))
                self._media_model_pills_lay.addWidget(pb)
                self._media_model_pills[m.id] = pb

        for m in studio_models:
            pb = self._media_model_pills.get(m.id)
            if pb is None:
                continue
            is_sel = m.id == spec.id
            is_loaded = m.id in self.vm.loaded_model_ids
            pb.setText(f"● {m.name}" if is_loaded else m.name)
            if is_sel:
                pb.setStyleSheet(
                    f"QPushButton {{ font-size: 11px; font-weight: 700; padding: 2px 10px; border-radius: 13px; "
                    f"background-color: {pal.accent_blue}; color: #FFFFFF; border: none; }}"
                )
            else:
                pb.setStyleSheet(
                    f"QPushButton {{ font-size: 11px; padding: 2px 10px; border-radius: 13px; "
                    f"background-color: {pal.sidebar_card_fill}; border: 1px solid {pal.card_border}; }}"
                )

        if spec.modality == ModelModality.COMFY_UI:
            # Fallback display to first non-comfy model if user came here directly
            fallback = studio_models[0]
            self.ms_title_lbl.setText(fallback.name)
            self.ms_repo_pill.setText(fallback.repo_id)
            self.ms_summary_lbl.setText(fallback.summary)
            return

        self._rebuild_preset_menu()
        self.ms_title_lbl.setText(spec.name)
        self.ms_repo_pill.setText(spec.repo_id)
        self.ms_summary_lbl.setText(spec.summary)

        if len(self.vm.loaded_model_ids) > 1:
            self.ms_coresident_pill.setText(
                tr(f"{len(self.vm.loaded_model_ids)} 共驻", f"{len(self.vm.loaded_model_ids)} Co-Res")
            )
            self.ms_coresident_pill.setVisible(True)
        else:
            self.ms_coresident_pill.setVisible(False)

        if self.vm.is_selected_model_loaded_in_vram:
            self.ms_vram_pill.setText(tr("显存已就绪", "VRAM Ready"))
            self.ms_vram_pill.set_badge_style("#10B981", "rgba(16,185,129,0.16)")
            self.media_goto_load_btn.setVisible(False)
        else:
            self.ms_vram_pill.setText(tr("尚未装载至显存", "Not Loaded in VRAM"))
            self.ms_vram_pill.set_badge_style("#F59E0B", "rgba(245,158,11,0.16)")
            self.media_goto_load_btn.setVisible(True)

        # Build mode radio cards (exclude 'api' since Claude Gateway has its own dedicated page)
        visible_modes = [m for m in spec.modes if m.id != "api"]
        if visible_modes and self.vm.task_mode_id not in {m.id for m in visible_modes}:
            self.vm.task_mode_id = visible_modes[0].id
        modes_sig = (get_lang(), spec.id, self.vm.task_mode_id, self.vm.dark_mode)
        if modes_sig != self._last_modes_sig:
            self._last_modes_sig = modes_sig
            self._clear_layout(self.mode_buttons_row)
            for m in visible_modes:
                card = ModeRadioCard(
                    glyph=icon_glyph(m.icon),
                    title=m.title,
                    subtitle=m.subtitle,
                    selected=(m.id == self.vm.task_mode_id),
                    pal=pal,
                )
                card.clicked.connect(lambda mid=m.id: self.vm.set_task_mode(mid))
                self.mode_buttons_row.addWidget(card, 1)

        if spec.modality in (ModelModality.VIDEO_AUDIO, ModelModality.VIDEO):
            self.media_form_stack.setCurrentIndex(0)
            self.media_stage_stack.setCurrentIndex(0)
            self.video_frames_card.setVisible(self.vm.task_mode_id == "fl2va")
            self.vid_steps_slider.setValue(self.vm.inference_steps)
            self.vid_steps_lbl.setText(tr(f"{self.vm.inference_steps} 步", f"{self.vm.inference_steps} steps"))
            self._update_gen_bar(
                "vid",
                tr(f"连续生成 {self.vm.batch_count} 条音视频 (Ctrl+Enter)", f"Generate {self.vm.batch_count}x Audio-Video (Ctrl+Enter)")
                if self.vm.batch_count > 1
                else tr("开始生成音视频 (Ctrl+Enter)", "Generate Audio-Video (Ctrl+Enter)"),
            )
        elif spec.modality == ModelModality.IMAGE:
            self.media_form_stack.setCurrentIndex(1)
            self.media_stage_stack.setCurrentIndex(0)
            self.img_refs_card.setVisible(self.vm.task_mode_id == "i2i_edit")
            self.img_ref2_well.setVisible(spec.id == "qwen_image_21")
            self.img_steps_slider.setValue(self.vm.inference_steps)
            self.img_steps_lbl.setText(tr(f"{self.vm.inference_steps} 步", f"{self.vm.inference_steps} steps"))
            self.denoise_box.setVisible(spec.id == "z_image_turbo" and self.vm.task_mode_id == "i2i_edit")
            self._update_gen_bar(
                "img",
                tr(f"连续生成 {self.vm.batch_count} 张图像 (Ctrl+Enter)", f"Generate {self.vm.batch_count}x Images (Ctrl+Enter)")
                if self.vm.batch_count > 1
                else tr("开始生成图像 (Ctrl+Enter)", "Generate Image (Ctrl+Enter)"),
            )
        elif spec.modality == ModelModality.LLM_VLM:
            self.media_form_stack.setCurrentIndex(2)
            self.media_stage_stack.setCurrentIndex(1)
            self.vlm_images_card.setVisible(self.vm.task_mode_id == "vlm")
            self.thinking_chk.setVisible(spec.supports_thinking)
            self.thinking_chk.setChecked(self.vm.enable_thinking and spec.supports_thinking)
            self.effort_box.setVisible(spec.supports_thinking and self.vm.enable_thinking)
            for ef_id, b in self._effort_btns.items():
                if ef_id == self.vm.reasoning_effort:
                    b.setStyleSheet(
                        f"background-color: {pal.accent_blue}; color: #FFFFFF; font-weight: 700; border-radius: 5px;"
                    )
                else:
                    b.setStyleSheet("")
            self.temp_slider.setValue(int(round(self.vm.temperature * 100)))
            self.temp_lbl.setText(f"{self.vm.temperature:.2f} · Top-P {self.vm.top_p:.2f} · Top-K 20")
            self._update_gen_bar("llm", tr("发送并开始推理 (Ctrl+Enter)", "Send & Infer (Ctrl+Enter)"))

        self._refresh_batch_buttons()

    def _select_media_studio_model(self, model_id: str) -> None:
        self.vm.select_model(model_id)
        spec = self.vm.active_model_spec
        if spec.modality == ModelModality.LLM_VLM and self.vm.task_mode_id == "api":
            self.vm.set_task_mode("chat")

    # ═══════════════════════════════════════════════════════════════════════════
    # PAGE 3: 4. COMFYUI NODE STUDIO (2-Column Dedicated Workspace)
    # ═══════════════════════════════════════════════════════════════════════════

    def _build_comfyui_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        canvas = QWidget()
        root = QHBoxLayout(canvas)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(16)

        # Left column: Canvas launch + 4 preset packs
        left_col = QWidget()
        left_col.setMinimumWidth(0)
        l_lay = QVBoxLayout(left_col)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.setSpacing(14)

        self.cfy_status_badge = PillBadge(tr("未启动", "Stopped"), fg="#64748B", bg="rgba(148,163,184,0.16)")
        c1 = WorkspaceCard(
            tr("云端 ComfyUI 全屏节点画布", "Cloud ComfyUI Fullscreen Node Canvas"),
            tr("一键部署 ComfyUI + Manager 并自动开通 Cloudflare HTTPS 加密隧道", "1-click deploy ComfyUI + Manager over Cloudflare HTTPS tunnel"),
            trailing=self.cfy_status_badge,
        )
        launch_row = QHBoxLayout()
        launch_row.setSpacing(8)
        self.cfy_launch_btn = set_btn_role(
            QPushButton(tr("一键拉起云端 ComfyUI 并在浏览器打开", "1-Click Launch Cloud ComfyUI & Open Browser")),
            "primary",
        )
        self.cfy_launch_btn.setFixedHeight(38)
        self.cfy_launch_btn.clicked.connect(lambda: self.vm.start_comfyui(force_restart=False, auto_open_browser=True))
        launch_row.addWidget(self.cfy_launch_btn, 1)

        self.cfy_stop_top_btn = set_btn_role(QPushButton(tr("停止", "Stop")), "danger")
        self.cfy_stop_top_btn.setFixedHeight(38)
        self.cfy_stop_top_btn.clicked.connect(self.vm.stop_comfyui)
        launch_row.addWidget(self.cfy_stop_top_btn)
        c1.body.addLayout(launch_row)

        self.cfy_running_bar = QWidget()
        rb_lay = QHBoxLayout(self.cfy_running_bar)
        rb_lay.setContentsMargins(0, 0, 0, 0)
        rb_lay.setSpacing(8)
        open_cfy_btn = set_btn_role(QPushButton(tr("打开全屏节点画布", "Open Canvas in Browser")), "success")
        open_cfy_btn.setFixedHeight(34)
        open_cfy_btn.clicked.connect(self._open_comfy_browser)
        copy_cfy_btn = QPushButton(tr("复制链接", "Copy URL"))
        copy_cfy_btn.clicked.connect(self._copy_comfy_url)
        restart_cfy_btn = QPushButton(tr("重启生效", "Restart"))
        restart_cfy_btn.clicked.connect(lambda: self.vm.start_comfyui(force_restart=True, auto_open_browser=False))
        rb_lay.addWidget(open_cfy_btn, 1)
        rb_lay.addWidget(copy_cfy_btn)
        rb_lay.addWidget(restart_cfy_btn)
        c1.body.addWidget(self.cfy_running_bar)

        self.cfy_main_prog = QProgressBar()
        self.cfy_main_prog.setRange(0, 100)
        self.cfy_main_prog.setVisible(False)
        c1.body.addWidget(self.cfy_main_prog)

        self.cfy_tunnel_lbl = QLabel(tr("云端 ComfyUI 尚未启动", "Cloud ComfyUI not started"))
        self.cfy_tunnel_lbl.setWordWrap(True)
        self.cfy_tunnel_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; color: #64748B;")
        c1.body.addWidget(self.cfy_tunnel_lbl)
        l_lay.addWidget(c1)

        # Card 2: 4 Preset Packs
        self.cfy_packs_badge = PillBadge(tr("已就绪 0 / 4 套", "0 / 4 Ready"), fg="#2563EB", bg="rgba(59,130,246,0.14)")
        c2 = WorkspaceCard(
            tr("预置图生视频 / 首尾帧工作流包", "Preset I2V & Keyframe Workflow Packs"),
            tr("一键高速拉取全套官方权重并自动生成中文指引模板", "1-click download official weights + guided workflow templates"),
            trailing=self.cfy_packs_badge,
        )
        self.cfy_packs_widget = QWidget()
        self.cfy_packs_container = QVBoxLayout(self.cfy_packs_widget)
        self.cfy_packs_container.setContentsMargins(0, 0, 0, 0)
        self.cfy_packs_container.setSpacing(8)
        for init_pack in self.vm.comfy_preset_packs:
            self.cfy_packs_container.addWidget(self._build_comfy_pack_row(init_pack))
        c2.body.addWidget(self.cfy_packs_widget)
        l_lay.addWidget(c2)
        l_lay.addStretch(1)
        root.addWidget(left_col, 11)

        # Right column: Drive persistence + custom downloader + cloud outputs
        right_col = QWidget()
        right_col.setMinimumWidth(0)
        r_lay = QVBoxLayout(right_col)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.setSpacing(14)

        sync_drv_btn = QPushButton(tr("立即同步云盘", "Sync Drive"))
        sync_drv_btn.clicked.connect(self.vm.sync_comfy_drive)
        c3 = WorkspaceCard(
            tr("Google Drive 软链持久化与控制", "Google Drive Persistence & Controls"),
            tr("路径: /content/drive/MyDrive/OmniHub/ComfyUI", "Path: /content/drive/MyDrive/OmniHub/ComfyUI"),
            trailing=sync_drv_btn,
        )
        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(8)
        self.cfy_tile_models = self._make_metric_tile(tr("models/* 权重", "models/*"), tr("0 个文件", "0 files"))
        self.cfy_tile_nodes = self._make_metric_tile(tr("custom_nodes", "custom_nodes"), tr("0 个插件", "0 nodes"))
        self.cfy_tile_wfs = self._make_metric_tile(tr("workflows", "workflows"), tr("0 套模板", "0 templates"))
        tiles_row.addWidget(self.cfy_tile_models[0], 1)
        tiles_row.addWidget(self.cfy_tile_nodes[0], 1)
        tiles_row.addWidget(self.cfy_tile_wfs[0], 1)
        c3.body.addLayout(tiles_row)

        cfy_ctl_row = QHBoxLayout()
        self.cfy_unload_chk = QCheckBox(tr("启动前释放其它常驻显存", "Free co-resident VRAM on start"))
        self.cfy_unload_chk.setChecked(self.vm.comfy_unload_others_on_start)
        self.cfy_unload_chk.toggled.connect(lambda v: setattr(self.vm, "comfy_unload_others_on_start", v))
        cfy_ctl_row.addWidget(self.cfy_unload_chk)
        cfy_ctl_row.addStretch(1)
        free_b = QPushButton(tr("清缓存显存", "Free VRAM Cache"))
        free_b.clicked.connect(self.vm.free_comfy_vram)
        cfy_ctl_row.addWidget(free_b)
        c3.body.addLayout(cfy_ctl_row)

        self.cfy_persist_lbl = QLabel("")
        self.cfy_persist_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        self.cfy_counts_lbl = QLabel("")
        self.cfy_counts_lbl.setVisible(False)
        self.cfy_queue_lbl = QLabel("")
        self.cfy_queue_lbl.setStyleSheet("font-size: 11px; font-family: Consolas, monospace; color: #64748B;")
        c3.body.addWidget(self.cfy_persist_lbl)
        c3.body.addWidget(self.cfy_queue_lbl)
        r_lay.addWidget(c3)

        # Card 4: 8-thread downloader
        c4 = WorkspaceCard(
            tr("8 线程下载权重至 ComfyUI 云盘", "8-Thread ComfyUI Weight Downloader"),
            tr("粘贴 HF / Civitai 直链或 HF Repo ID", "Paste direct URL or HF Repo ID + filename"),
        )
        dl_row1 = QHBoxLayout()
        dl_row1.setSpacing(8)
        self.cfy_subfolder_combo = QComboBox()
        for sf in COMFY_WEIGHT_SUBFOLDERS:
            self.cfy_subfolder_combo.addItem(f"models/{sf}", sf)
        dl_row1.addWidget(self.cfy_subfolder_combo)
        self.cfy_src_input = QLineEdit()
        self.cfy_src_input.setPlaceholderText(tr("https://... 或 HF Repo ID", "Direct URL or HF Repo ID"))
        dl_row1.addWidget(self.cfy_src_input, 1)
        c4.body.addLayout(dl_row1)

        dl_row2 = QHBoxLayout()
        dl_row2.setSpacing(8)
        self.cfy_fname_input = QLineEdit()
        self.cfy_fname_input.setPlaceholderText(tr("可选：子路径或文件名", "Optional: subpath or filename"))
        dl_row2.addWidget(self.cfy_fname_input, 1)
        self.cfy_dl_weight_btn = set_btn_role(QPushButton(tr("8 线程下载", "Download")), "primary")
        self.cfy_dl_weight_btn.clicked.connect(self._on_comfy_custom_dl)
        dl_row2.addWidget(self.cfy_dl_weight_btn)
        c4.body.addLayout(dl_row2)
        r_lay.addWidget(c4)

        # Card 5: Cloud Outputs
        cfy_out_card = WorkspaceCard(
            tr("ComfyUI 云端输出成片", "ComfyUI Cloud Outputs"),
            tr("一键拉回本机并跳转到「多模态创作」预览舞台", "Pull to local storage & preview in Media Studio"),
        )
        cfy_scroll = QScrollArea()
        cfy_scroll.setWidgetResizable(True)
        cfy_scroll.setMinimumHeight(200)
        cfy_w = QWidget()
        self.comfy_outputs_lay = QVBoxLayout(cfy_w)
        self.comfy_outputs_lay.setContentsMargins(0, 0, 4, 0)
        self.comfy_outputs_lay.setSpacing(6)
        cfy_scroll.setWidget(cfy_w)
        cfy_out_card.body.addWidget(cfy_scroll)
        r_lay.addWidget(cfy_out_card)
        r_lay.addStretch(1)
        root.addWidget(right_col, 9)

        scroll.setWidget(canvas)
        return scroll
