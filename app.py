from __future__ import annotations

import argparse
import sys
import threading
import tkinter as tk
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, messagebox, ttk

from image_tool.processor import (
    FORMAT_LABELS,
    PRESET_LABELS,
    SUPPORTED_INPUT_SUFFIXES,
    ProcessOptions,
    ProcessingResult,
    discover_inputs,
    format_bytes,
    process_sources,
    summarize_results,
)

FORMAT_KEY_BY_LABEL = {label: key for key, label in FORMAT_LABELS.items()}
PRESET_KEY_BY_LABEL = {label: key for key, label in PRESET_LABELS.items()}
PNG_PALETTE_VALUES = {
    "关闭": None,
    "自动 (256 色)": 256,
    "256 色": 256,
    "128 色": 128,
    "64 色": 64,
    "32 色": 32,
}


class ImageToolApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("本地图片压缩工具")
        self.geometry("1080x840")
        self.minsize(960, 700)

        self.selected_entries: list[Path] = []
        self.event_queue: Queue[tuple[str, object]] = Queue()
        self.worker: threading.Thread | None = None

        self.output_dir_var = tk.StringVar()
        self.format_var = tk.StringVar(value=FORMAT_LABELS["png"])
        self.preset_var = tk.StringVar(value=PRESET_LABELS["standard"])
        self.recursive_var = tk.BooleanVar(value=True)
        self.keep_structure_var = tk.BooleanVar(value=True)
        self.overwrite_var = tk.BooleanVar(value=False)
        self.webp_lossless_var = tk.BooleanVar(value=True)
        self.jpg_quality_var = tk.IntVar(value=92)
        self.max_edge_var = tk.StringVar(value="0")
        self.png_palette_var = tk.StringVar(value="自动 (256 色)")
        self.status_var = tk.StringVar(value="准备就绪")
        self.note_var = tk.StringVar()
        self.max_edge_hint_var = tk.StringVar()
        self.palette_hint_var = tk.StringVar()

        self._configure_style()
        self._build_ui()
        self._update_quality_label()
        self.after(120, self._poll_events)

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        self.configure(bg="#eef2f7")
        style.configure("Root.TFrame", background="#eef2f7")
        style.configure("Card.TLabelframe", background="#ffffff", borderwidth=1, relief="solid")
        style.configure("Card.TLabelframe.Label", background="#ffffff", foreground="#1b2a41", font=("Segoe UI", 10, "bold"))
        style.configure("Action.TButton", padding=(14, 8), font=("Segoe UI", 10, "bold"))
        style.configure("Hint.TLabel", background="#ffffff", foreground="#4b5d79", font=("Segoe UI", 9))
        style.configure("Status.TLabel", background="#eef2f7", foreground="#1b2a41", font=("Segoe UI", 10, "bold"))

    def _build_ui(self) -> None:
        root = ttk.Frame(self, style="Root.TFrame", padding=18)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)

        header = ttk.Frame(root, style="Root.TFrame")
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        title = tk.Label(
            header,
            text="本地图片压缩与格式转换",
            font=("Microsoft YaHei UI", 19, "bold"),
            bg="#eef2f7",
            fg="#10233e",
        )
        title.grid(row=0, column=0, sticky="w")

        subtitle = tk.Label(
            header,
            text="重点优化 PNG / JPG 的批量压缩；极致体积模式支持 PNG 降色与 JPG 强压缩。",
            font=("Microsoft YaHei UI", 10),
            bg="#eef2f7",
            fg="#49607e",
        )
        subtitle.grid(row=1, column=0, sticky="w", pady=(6, 0))

        source_card = ttk.LabelFrame(root, text="输入来源", style="Card.TLabelframe", padding=16)
        source_card.grid(row=1, column=0, sticky="nsew", pady=(18, 12))
        source_card.columnconfigure(0, weight=1)
        source_card.rowconfigure(1, weight=1)

        source_buttons = ttk.Frame(source_card)
        source_buttons.grid(row=0, column=0, sticky="ew")
        source_buttons.columnconfigure(3, weight=1)

        ttk.Button(source_buttons, text="选择文件", command=self._choose_files, style="Action.TButton").grid(
            row=0, column=0, padx=(0, 8)
        )
        ttk.Button(source_buttons, text="选择文件夹", command=self._choose_folder, style="Action.TButton").grid(
            row=0, column=1, padx=(0, 8)
        )
        ttk.Button(source_buttons, text="清空列表", command=self._clear_entries).grid(row=0, column=2)

        self.source_list = tk.Listbox(
            source_card,
            activestyle="none",
            borderwidth=0,
            font=("Consolas", 10),
            selectbackground="#d4e3ff",
            selectforeground="#10233e",
            bg="#f8fbff",
            fg="#1b2a41",
            height=8,
        )
        self.source_list.grid(row=1, column=0, sticky="nsew", pady=(14, 0))

        options_card = ttk.LabelFrame(root, text="输出设置", style="Card.TLabelframe", padding=16)
        options_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        options_card.columnconfigure(1, weight=1)

        ttk.Label(options_card, text="输出目录").grid(row=0, column=0, sticky="w")
        ttk.Entry(options_card, textvariable=self.output_dir_var).grid(row=0, column=1, sticky="ew", padx=10)
        ttk.Button(options_card, text="浏览", command=self._choose_output_dir).grid(row=0, column=2, sticky="e")

        ttk.Label(options_card, text="输出格式").grid(row=1, column=0, sticky="w", pady=(12, 0))
        format_box = ttk.Combobox(
            options_card,
            textvariable=self.format_var,
            state="readonly",
            values=list(FORMAT_LABELS.values()),
        )
        format_box.grid(row=1, column=1, sticky="w", padx=10, pady=(12, 0))
        format_box.bind("<<ComboboxSelected>>", self._on_format_changed)

        self.format_preview = ttk.Label(options_card, text="", style="Hint.TLabel")
        self.format_preview.grid(row=1, column=2, sticky="w", pady=(12, 0))

        ttk.Label(options_card, text="压缩预设").grid(row=2, column=0, sticky="w", pady=(12, 0))
        preset_box = ttk.Combobox(
            options_card,
            textvariable=self.preset_var,
            state="readonly",
            values=list(PRESET_LABELS.values()),
        )
        preset_box.grid(row=2, column=1, sticky="w", padx=10, pady=(12, 0))
        preset_box.bind("<<ComboboxSelected>>", self._on_preset_changed)

        self.preset_preview = ttk.Label(options_card, text="", style="Hint.TLabel")
        self.preset_preview.grid(row=2, column=2, sticky="w", pady=(12, 0))

        flags = ttk.Frame(options_card)
        flags.grid(row=3, column=0, columnspan=3, sticky="w", pady=(16, 0))

        ttk.Checkbutton(flags, text="递归扫描子目录", variable=self.recursive_var).grid(row=0, column=0, padx=(0, 18))
        ttk.Checkbutton(flags, text="保留目录结构", variable=self.keep_structure_var).grid(row=0, column=1, padx=(0, 18))
        ttk.Checkbutton(flags, text="允许覆盖同名文件", variable=self.overwrite_var).grid(row=0, column=2)

        self.webp_check = ttk.Checkbutton(
            options_card,
            text="WEBP 使用无损模式",
            variable=self.webp_lossless_var,
            command=self._update_quality_label,
        )
        self.webp_check.grid(row=4, column=0, sticky="w", pady=(16, 0))

        ttk.Label(options_card, text="JPG / WEBP 质量").grid(row=4, column=1, sticky="w", padx=(10, 0), pady=(16, 0))
        self.quality_scale = ttk.Scale(
            options_card,
            orient="horizontal",
            from_=10,
            to=100,
            variable=self.jpg_quality_var,
            command=lambda _value: self._update_quality_label(),
        )
        self.quality_scale.grid(row=4, column=1, sticky="ew", padx=(130, 88), pady=(16, 0))
        self.quality_value = ttk.Label(options_card, text="92")
        self.quality_value.grid(row=4, column=2, sticky="w", pady=(16, 0))

        ttk.Label(options_card, text="最大长边").grid(row=5, column=0, sticky="w", pady=(12, 0))
        self.max_edge_entry = ttk.Entry(options_card, textvariable=self.max_edge_var, width=18)
        self.max_edge_entry.grid(row=5, column=1, sticky="w", padx=10, pady=(12, 0))
        ttk.Label(options_card, textvariable=self.max_edge_hint_var, style="Hint.TLabel").grid(
            row=5, column=2, sticky="w", pady=(12, 0)
        )

        ttk.Label(options_card, text="PNG 降色").grid(row=6, column=0, sticky="w", pady=(12, 0))
        self.png_palette_box = ttk.Combobox(
            options_card,
            textvariable=self.png_palette_var,
            state="readonly",
            values=list(PNG_PALETTE_VALUES.keys()),
            width=18,
        )
        self.png_palette_box.grid(row=6, column=1, sticky="w", padx=10, pady=(12, 0))
        ttk.Label(options_card, textvariable=self.palette_hint_var, style="Hint.TLabel").grid(
            row=6, column=2, sticky="w", pady=(12, 0)
        )

        ttk.Label(
            options_card,
            textvariable=self.note_var,
            style="Hint.TLabel",
            wraplength=760,
            justify="left",
        ).grid(row=7, column=0, columnspan=3, sticky="ew", pady=(14, 0))

        log_card = ttk.LabelFrame(root, text="处理日志", style="Card.TLabelframe", padding=16)
        log_card.grid(row=3, column=0, sticky="nsew")
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_card,
            font=("Consolas", 10),
            bg="#f8fbff",
            fg="#1f2f46",
            borderwidth=0,
            wrap="word",
            state="disabled",
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

        action_bar = ttk.Frame(root, style="Root.TFrame")
        action_bar.grid(row=4, column=0, sticky="ew", pady=(14, 0))
        action_bar.columnconfigure(1, weight=1)

        self.run_btn = ttk.Button(action_bar, text="开始处理", command=self._start_processing, style="Action.TButton")
        self.run_btn.grid(row=0, column=0, sticky="w")

        self.progress = ttk.Progressbar(action_bar, mode="determinate")
        self.progress.grid(row=0, column=1, sticky="ew", padx=14)

        ttk.Label(action_bar, textvariable=self.status_var, style="Status.TLabel").grid(row=0, column=2, sticky="e")

    def _current_format_key(self) -> str:
        return FORMAT_KEY_BY_LABEL.get(self.format_var.get(), "png")

    def _current_preset_key(self) -> str:
        return PRESET_KEY_BY_LABEL.get(self.preset_var.get(), "standard")

    def _choose_files(self) -> None:
        filetypes = [("Image files", " ".join(f"*{suffix}" for suffix in sorted(SUPPORTED_INPUT_SUFFIXES))), ("All files", "*.*")]
        selected = filedialog.askopenfilenames(title="选择图片文件", filetypes=filetypes)
        if selected:
            self._add_entries(Path(path) for path in selected)

    def _choose_folder(self) -> None:
        selected = filedialog.askdirectory(title="选择图片目录")
        if selected:
            self._add_entries([Path(selected)])

    def _choose_output_dir(self) -> None:
        selected = filedialog.askdirectory(title="选择输出目录")
        if selected:
            self.output_dir_var.set(selected)

    def _add_entries(self, entries: list[Path] | tuple[Path, ...] | object) -> None:
        added_any = False
        for entry in entries:
            path = Path(entry).resolve()
            if path not in self.selected_entries:
                self.selected_entries.append(path)
                self.source_list.insert("end", str(path))
                added_any = True
        if added_any and not self.output_dir_var.get().strip():
            self.output_dir_var.set(str(self._default_output_dir()))
        self.status_var.set(f"已选择 {len(self.selected_entries)} 个来源")

    def _default_output_dir(self) -> Path:
        if not self.selected_entries:
            return Path.cwd() / "output"
        first = self.selected_entries[0]
        base = first if first.is_dir() else first.parent
        return base / "output"

    def _clear_entries(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showwarning("处理中", "当前任务仍在执行，暂时不能清空。")
            return
        self.selected_entries.clear()
        self.source_list.delete(0, "end")
        self.progress["value"] = 0
        self.status_var.set("准备就绪")
        self._append_log("已清空输入列表。")

    def _on_format_changed(self, _event: object | None = None) -> None:
        if self._current_preset_key() == "extreme":
            if self._current_format_key() in {"jpg", "webp"} and int(self.jpg_quality_var.get()) > 60:
                self.jpg_quality_var.set(45)
            if self._current_format_key() == "png" and self.png_palette_var.get() == "关闭":
                self.png_palette_var.set("自动 (256 色)")
        self._update_quality_label()

    def _on_preset_changed(self, _event: object | None = None) -> None:
        if self._current_preset_key() == "extreme":
            if self._current_format_key() in {"jpg", "webp"} and int(self.jpg_quality_var.get()) > 60:
                self.jpg_quality_var.set(45)
            if self.png_palette_var.get() == "关闭":
                self.png_palette_var.set("自动 (256 色)")
        self._update_quality_label()

    def _update_quality_label(self) -> None:
        self.quality_value.config(text=str(int(self.jpg_quality_var.get())))
        self._update_option_state()

    def _update_option_state(self) -> None:
        format_key = self._current_format_key()
        preset_key = self._current_preset_key()

        self.format_preview.config(text=FORMAT_LABELS.get(format_key, ""))
        self.preset_preview.config(text=PRESET_LABELS.get(preset_key, ""))

        self.max_edge_hint_var.set("0 表示不缩放；设为 1920 / 1280 常能明显减小 JPG 体积。")

        is_webp = format_key == "webp"
        if is_webp:
            self.webp_check.state(["!disabled"])
        else:
            self.webp_check.state(["disabled"])

        quality_enabled = format_key == "jpg" or (format_key == "webp" and not self.webp_lossless_var.get())
        if quality_enabled:
            self.quality_scale.state(["!disabled"])
        else:
            self.quality_scale.state(["disabled"])

        png_quantize_enabled = format_key == "png" and preset_key == "extreme"
        self.png_palette_box.configure(state="readonly" if png_quantize_enabled else "disabled")
        if png_quantize_enabled:
            self.palette_hint_var.set("色数越低，体积越小，但失真越明显。")
        else:
            self.palette_hint_var.set("只在 PNG + 极致体积 时生效。")

        if format_key == "png":
            if preset_key == "extreme":
                palette_label = self.png_palette_var.get()
                note = (
                    f"PNG 极致体积会输出索引色 PNG。当前降色设置为 {palette_label}，"
                    "再配合最大长边可以继续减小体积。该模式是有损的。"
                )
            else:
                note = "PNG 标准模式是无损重编码。它能省一点体积，但不会像 JPG 那样压得很狠。"
        elif format_key == "jpg":
            if preset_key == "extreme":
                note = (
                    f"JPG 极致体积当前质量为 {int(self.jpg_quality_var.get())}。"
                    "该模式会去掉元数据，并使用更激进的编码参数。"
                )
            else:
                note = "JPG 标准模式适合常规压缩。若只看体积，JPG 通常比 PNG 更小。"
        elif format_key == "webp":
            if self.webp_lossless_var.get():
                note = "WEBP 当前为无损模式，体积通常介于 PNG 和 JPG 之间。"
            else:
                note = f"WEBP 当前为有损模式，质量约 {int(self.jpg_quality_var.get())}。"
        else:
            note = "保持原格式时，PNG / JPG 仍会按当前预设处理；其他格式只做常规重编码。"

        self.note_var.set(note)

    def _parse_max_long_edge(self) -> int | None:
        raw_value = self.max_edge_var.get().strip()
        if not raw_value or raw_value == "0":
            return None

        try:
            parsed = int(raw_value)
        except ValueError as exc:
            raise ValueError("最大长边必须是整数。") from exc

        if parsed <= 0:
            raise ValueError("最大长边必须大于 0，或者直接填 0 表示不缩放。")
        return parsed

    def _start_processing(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("处理中", "当前批处理尚未结束。")
            return
        if not self.selected_entries:
            messagebox.showwarning("缺少输入", "请先选择文件或文件夹。")
            return

        try:
            max_long_edge = self._parse_max_long_edge()
        except ValueError as exc:
            messagebox.showwarning("参数无效", str(exc))
            return

        output_dir = Path(self.output_dir_var.get().strip() or self._default_output_dir()).resolve()
        preset_key = self._current_preset_key()
        format_key = self._current_format_key()

        options = ProcessOptions(
            output_format=format_key,
            output_dir=output_dir,
            recursive=self.recursive_var.get(),
            keep_structure=self.keep_structure_var.get(),
            overwrite=self.overwrite_var.get(),
            jpg_quality=int(self.jpg_quality_var.get()),
            webp_lossless=self.webp_lossless_var.get(),
            compression_preset=preset_key,
            max_long_edge=max_long_edge,
            png_palette_colors=PNG_PALETTE_VALUES[self.png_palette_var.get()] if preset_key == "extreme" else None,
            strip_metadata=preset_key == "extreme",
        )

        self.run_btn.state(["disabled"])
        self.progress["value"] = 0
        self.status_var.set("正在扫描文件...")
        self._append_log("")
        self._append_log(
            f"开始处理，输出目录: {output_dir} | 格式: {FORMAT_LABELS[format_key]} | 预设: {PRESET_LABELS[preset_key]}"
        )

        self.worker = threading.Thread(target=self._process_worker, args=(list(self.selected_entries), options), daemon=True)
        self.worker.start()

    def _process_worker(self, entries: list[Path], options: ProcessOptions) -> None:
        try:
            sources = discover_inputs(entries, recursive=options.recursive)
            if not sources:
                self.event_queue.put(("error", "未找到支持的图片文件。"))
                return

            self.event_queue.put(("start", len(sources)))

            def progress_callback(current: int, total: int, result: ProcessingResult) -> None:
                self.event_queue.put(("progress", (current, total, result)))

            results = process_sources(sources, options, progress_callback=progress_callback)
            self.event_queue.put(("complete", results))
        except Exception as exc:  # pragma: no cover - UI fallback
            self.event_queue.put(("error", str(exc)))

    def _poll_events(self) -> None:
        try:
            while True:
                event, payload = self.event_queue.get_nowait()
                if event == "start":
                    total = int(payload)
                    self.progress.configure(maximum=max(total, 1), value=0)
                    self.status_var.set(f"已找到 {total} 个文件")
                elif event == "progress":
                    current, total, result = payload  # type: ignore[misc]
                    self.progress["value"] = current
                    self.status_var.set(f"处理中 {current}/{total}")
                    self._append_log(self._format_result_line(current, total, result))
                elif event == "complete":
                    self.run_btn.state(["!disabled"])
                    summary = summarize_results(payload)  # type: ignore[arg-type]
                    self.status_var.set(
                        f"完成: 成功 {summary['done']}，失败 {summary['failed']}，节省 {format_bytes(summary['saved'])}"
                    )
                    self._append_log(self._format_summary(summary))
                elif event == "error":
                    self.run_btn.state(["!disabled"])
                    self.status_var.set("处理失败")
                    messagebox.showerror("处理失败", str(payload))
        except Empty:
            pass

        self.after(120, self._poll_events)

    def _format_result_line(self, current: int, total: int, result: ProcessingResult) -> str:
        if result.status == "done":
            return (
                f"[{current}/{total}] OK  {result.source.name} -> {result.target.name} | "
                f"{format_bytes(result.before_size)} -> {format_bytes(result.after_size)} | {result.message}"
            )
        return f"[{current}/{total}] ERR {result.source.name} | {result.message}"

    def _format_summary(self, summary: dict[str, int]) -> str:
        return (
            "批处理结束: "
            f"成功 {summary['done']} 个，失败 {summary['failed']} 个，"
            f"输入 {format_bytes(summary['before'])}，输出 {format_bytes(summary['after'])}，"
            f"净节省 {format_bytes(summary['saved'])}。"
        )

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local image compressor and converter")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Create the window once, then exit immediately. Used for smoke tests.",
    )
    args = parser.parse_args(argv)

    app = ImageToolApp()
    if args.self_test:
        app.update_idletasks()
        print("self-test ok")
        app.destroy()
        return 0

    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
