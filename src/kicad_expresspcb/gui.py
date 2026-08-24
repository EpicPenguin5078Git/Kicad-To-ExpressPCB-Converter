from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from kicad_expresspcb import __version__
from kicad_expresspcb.workflow import ProjectConversionResult, convert_project_to_bundle, diagnostic_summary
from kicad_expresspcb.windows_runtime import (
    find_expresspcb_plus,
    is_windows,
    open_directory,
    open_path_in_expresspcb,
)


class ConverterApp:
    def __init__(self, root: tk.Tk, initial_input: str = "") -> None:
        self.root = root
        self.root.title(f"KiCad to ExpressPCB {__version__}")
        self.root.geometry("900x620")
        self.root.minsize(760, 520)

        self.input_var = tk.StringVar(value=initial_input)
        self.output_var = tk.StringVar()
        self.include_fab_text_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Ready")
        self.summary_var = tk.StringVar(value="Diagnostics: 0 errors, 0 warnings, 0 info")
        self.last_output_dir: Path | None = None
        self.last_board_output: Path | None = None
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._worker: threading.Thread | None = None

        self._build_ui()
        self.root.after(100, self._poll_queue)

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        frame = ttk.Frame(self.root, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Input project or .kicad_pcb").grid(row=0, column=0, sticky="w", pady=(0, 6))
        input_entry = ttk.Entry(frame, textvariable=self.input_var)
        input_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 6))
        ttk.Button(frame, text="Board File...", command=self._browse_board).grid(row=1, column=2, padx=(0, 6))
        ttk.Button(frame, text="Project Folder...", command=self._browse_folder).grid(row=1, column=3)

        ttk.Label(frame, text="Output root folder").grid(row=2, column=0, sticky="w", pady=(12, 6))
        output_entry = ttk.Entry(frame, textvariable=self.output_var)
        output_entry.grid(row=3, column=0, columnspan=3, sticky="ew", padx=(0, 6))
        ttk.Button(frame, text="Choose Folder...", command=self._browse_output).grid(row=3, column=3)

        ttk.Checkbutton(
            frame,
            text="Include KiCad Fab-layer labels (advanced)",
            variable=self.include_fab_text_var,
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=(10, 0))
        ttk.Label(
            frame,
            text="Native .rrb output is experimental. Inspect the generated board before manufacture.",
            foreground="#8a4b00",
        ).grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))

        actions = ttk.Frame(frame)
        actions.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(12, 0))
        actions.columnconfigure(4, weight=1)

        self.convert_button = ttk.Button(actions, text="Convert", command=self._start_convert)
        self.convert_button.grid(row=0, column=0, padx=(0, 8))
        self.open_button = ttk.Button(actions, text="Open Output Folder", command=self._open_output, state="disabled")
        self.open_button.grid(row=0, column=1, padx=(0, 8))
        self.open_expresspcb_button = ttk.Button(
            actions,
            text="Open in ExpressPCB Plus" if is_windows() else "ExpressPCB Plus (Windows only)",
            command=self._open_in_expresspcb,
            state="disabled",
        )
        self.open_expresspcb_button.grid(row=0, column=2, padx=(0, 8))
        ttk.Label(actions, textvariable=self.status_var).grid(row=0, column=4, sticky="e")

        notebook = ttk.Notebook(self.root)
        notebook.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        log_frame = ttk.Frame(notebook, padding=8)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        notebook.add(log_frame, text="Live Log")

        self.log_text = tk.Text(log_frame, wrap="word", state="disabled", height=16)
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_scroll.set)

        diag_frame = ttk.Frame(notebook, padding=8)
        diag_frame.columnconfigure(0, weight=1)
        diag_frame.rowconfigure(1, weight=1)
        notebook.add(diag_frame, text="Diagnostics")

        ttk.Label(diag_frame, textvariable=self.summary_var).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.diag_list = tk.Listbox(diag_frame)
        self.diag_list.grid(row=1, column=0, sticky="nsew")
        diag_scroll = ttk.Scrollbar(diag_frame, orient="vertical", command=self.diag_list.yview)
        diag_scroll.grid(row=1, column=1, sticky="ns")
        self.diag_list.configure(yscrollcommand=diag_scroll.set)

    def _browse_board(self) -> None:
        path = filedialog.askopenfilename(
            title="Choose KiCad board",
            filetypes=[
                ("KiCad files", "*.kicad_pcb *.kicad_pro"),
                ("KiCad board", "*.kicad_pcb"),
                ("KiCad project", "*.kicad_pro"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.input_var.set(path)

    def _browse_folder(self) -> None:
        path = filedialog.askdirectory(title="Choose KiCad project folder")
        if path:
            self.input_var.set(path)

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(title="Choose output root folder")
        if path:
            self.output_var.set(path)

    def _start_convert(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        input_value = self.input_var.get().strip()
        if not input_value:
            messagebox.showerror("Missing input", "Choose a KiCad project folder or .kicad_pcb file first.")
            return
        output_value = self.output_var.get().strip() or None
        self._clear_log()
        self.diag_list.delete(0, tk.END)
        self.summary_var.set("Diagnostics: running...")
        self.status_var.set("Converting...")
        self.convert_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.open_expresspcb_button.configure(state="disabled")
        self.last_output_dir = None
        self.last_board_output = None

        def worker() -> None:
            try:
                result = convert_project_to_bundle(
                    input_value,
                    output_dir=output_value,
                    include_fabrication_text=self.include_fab_text_var.get(),
                    log=lambda message: self._queue.put(("log", message)),
                )
                self._queue.put(("done", result))
            except Exception as exc:  # pragma: no cover - GUI path
                self._queue.put(("error", str(exc)))

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "done":
                    self._finish_convert(payload)
                elif kind == "error":
                    self._handle_error(str(payload))
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _finish_convert(self, result: ProjectConversionResult) -> None:
        summary = diagnostic_summary(result.diagnostics)
        self.summary_var.set(
            f"Diagnostics: {summary['error']} errors, {summary['warning']} warnings, {summary['info']} info"
        )
        self.diag_list.delete(0, tk.END)
        for item in result.diagnostics:
            self.diag_list.insert(tk.END, f"{item.code} [{item.severity.value}] {item.message}")
        self.last_output_dir = result.bundle.bundle_dir
        self.last_board_output = result.bundle.board_output_path
        self.status_var.set(f"Done: {result.bundle.board_output_path.name}")
        self.convert_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.open_expresspcb_button.configure(state="normal" if find_expresspcb_plus() is not None else "disabled")
        self._append_log(f"Finished. Output bundle: {result.bundle.bundle_dir}")
        if summary["error"] > 0:
            messagebox.showwarning(
                "Conversion finished with errors",
                f"Conversion completed, but there were {summary['error']} errors. Check the diagnostics tab.",
            )

    def _handle_error(self, message: str) -> None:
        self.status_var.set("Failed")
        self.convert_button.configure(state="normal")
        self.open_button.configure(state="disabled")
        self.open_expresspcb_button.configure(state="disabled")
        self.summary_var.set("Diagnostics: conversion failed")
        self._append_log(f"ERROR: {message}")
        messagebox.showerror("Conversion failed", message)

    def _open_output(self) -> None:
        if self.last_output_dir is None:
            return
        try:
            open_directory(self.last_output_dir)
        except FileNotFoundError as exc:
            messagebox.showinfo("Open output folder", str(exc))

    def _open_in_expresspcb(self) -> None:
        if self.last_board_output is None:
            return
        try:
            open_path_in_expresspcb(self.last_board_output)
        except FileNotFoundError as exc:
            messagebox.showinfo("ExpressPCB Plus not found", str(exc))

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    initial_input = args[0] if args else ""
    root = tk.Tk()
    app = ConverterApp(root, initial_input=initial_input)
    if initial_input:
        app.status_var.set("Input preloaded. Choose an output folder or click Convert.")
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
