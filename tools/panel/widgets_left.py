"""Left-column Tk widgets for plan, task placement, events, and timeline."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from common.testplan import (
    INPUT_PATTERNS,
    MODES,
    PLACEMENTS,
    VIDEO_PRESETS,
    WORKLOADS,
)
from tools.panel import plan_model as pm
from tools.panel import state_model as sm
from tools.panel.theme import FONTS, PALETTE, filter_plan_names


class PlanFormPanel(ttk.LabelFrame):
    """Plan settings, per-tier video/Z-window controls, and filterable bundled picker."""

    def __init__(self, parent, plan_dir, callbacks, plan_file_var=None):
        super().__init__(parent, text="Test Plan", style="Card.TLabelframe",
                         padding=(10, 6))
        self.plan_dir = plan_dir
        self.form_vars = {}
        self.video_vars = {}
        self.display_vars = {}
        self.controls = {}
        self.plan_file_var = plan_file_var or tk.StringVar(value="")
        self._all_plans = [path.name for path in pm.plan_files(plan_dir)]
        self.filter_var = tk.StringVar(value="")

        self.columnconfigure(1, weight=1)
        self.columnconfigure(3, weight=1)

        def field(row, column, label, key, values=None):
            ttk.Label(self, text=label, style="Muted.TLabel").grid(
                row=row, column=column, sticky="w", padx=(0, 6), pady=2)
            var = tk.StringVar()
            self.form_vars[key] = var
            if values:
                widget = ttk.Combobox(self, textvariable=var, values=values,
                                      width=12, state="readonly")
            else:
                widget = ttk.Entry(self, textvariable=var, width=12)
            widget.grid(row=row, column=column + 1, sticky="ew",
                        padx=(0, 10), pady=2)
            return widget

        ttk.Label(self, text="Name", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 6), pady=2)
        name_var = tk.StringVar()
        self.form_vars["name"] = name_var
        ttk.Entry(self, textvariable=name_var).grid(
            row=0, column=1, columnspan=3, sticky="ew", padx=(0, 10), pady=2)
        field(1, 0, "Warm-up s", "warmup_s")
        field(1, 2, "Duration s", "duration_s")
        field(2, 0, "Seed", "seed")
        field(2, 2, "Workload", "workload", WORKLOADS)
        field(3, 0, "Mode", "mode", MODES)
        field(3, 2, "Video preset", "video_preset", VIDEO_PRESETS)
        field(4, 0, "Input", "input_pattern", INPUT_PATTERNS)
        self.placement_combo = field(4, 2, "Placement", "placement", PLACEMENTS)
        self.placement_combo.bind("<<ComboboxSelected>>",
                                  callbacks["on_placement_preset"])

        ttk.Separator(self, orient="horizontal").grid(
            row=5, column=0, columnspan=4, sticky="ew", pady=(6, 6))

        # WS2.3 extension: runtime resolution/fps per tier and Z window policy.
        sizes, rates = sm.video_choices()
        video = ttk.Frame(self, style="Surface.TFrame")
        video.grid(row=6, column=0, columnspan=4, sticky="ew")
        video.columnconfigure(4, weight=1)
        defaults = {"x": ("1280x720", "60"), "y": ("960x540", "30")}
        for index, tier in enumerate(("x", "y")):
            size_default, fps_default = defaults[tier]
            size_var = tk.StringVar(value=size_default)
            fps_var = tk.StringVar(value=fps_default)
            self.video_vars[f"{tier}_size"] = size_var
            self.video_vars[f"{tier}_fps"] = fps_var
            ttk.Label(video, text=tier.upper(), style="Accent.TLabel").grid(
                row=index, column=0, sticky="w", pady=2)
            ttk.Combobox(video, textvariable=size_var, values=sizes, width=10,
                         state="readonly").grid(row=index, column=1,
                                                sticky="w", padx=(6, 6), pady=2)
            ttk.Combobox(video, textvariable=fps_var, values=rates, width=4,
                         state="readonly").grid(row=index, column=2,
                                                sticky="w", padx=(0, 4), pady=2)
            ttk.Label(video, text="fps", style="Muted.TLabel").grid(
                row=index, column=3, sticky="w", pady=2)
            ttk.Button(video, text=f"Apply {tier.upper()}",
                       command=lambda t=tier: callbacks["on_apply_video_tier"](t)
                       ).grid(row=index, column=5, sticky="e", padx=(8, 0),
                              pady=2)

        display_mode = tk.StringVar(value="auto")
        display_size = tk.StringVar(value="1280x720")
        self.display_vars = {"mode": display_mode, "size": display_size}
        ttk.Label(video, text="Z", style="Accent.TLabel").grid(
            row=2, column=0, sticky="w", pady=2)
        ttk.Combobox(video, textvariable=display_mode,
                     values=list(sm.DISPLAY_MODES), width=10,
                     state="readonly").grid(row=2, column=1, sticky="w",
                                            padx=(6, 6), pady=2)
        ttk.Combobox(video, textvariable=display_size, values=sizes, width=10,
                     state="readonly").grid(row=2, column=2, sticky="w",
                                            padx=(0, 4), pady=2)
        ttk.Label(video, text="window", style="Muted.TLabel").grid(
            row=2, column=3, sticky="w", pady=2)
        ttk.Button(video, text="Apply Z",
                   command=callbacks["on_apply_display"]).grid(
            row=2, column=5, sticky="e", padx=(8, 0), pady=2)

        buttons = ttk.Frame(self, style="Surface.TFrame")
        buttons.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        for column in range(3):
            buttons.columnconfigure(column, weight=1)
        self.controls["apply"] = ttk.Button(buttons, text="Apply",
                                            style="Primary.TButton",
                                            command=callbacks["on_apply"])
        self.controls["apply"].grid(row=0, column=0, sticky="ew")
        ttk.Button(buttons, text="Load\u2026",
                   command=callbacks["on_load"]).grid(
            row=0, column=1, sticky="ew", padx=4)
        ttk.Button(buttons, text="Save as\u2026",
                   command=callbacks["on_save"]).grid(
            row=0, column=2, sticky="ew")
        self.controls["preview"] = ttk.Button(buttons, text="Preview",
                                              command=callbacks["on_preview"])
        self.controls["preview"].grid(row=1, column=0, sticky="ew",
                                      pady=(4, 0))
        self.controls["apply_video"] = ttk.Button(
            buttons, text="Apply video to X",
            command=callbacks["on_apply_video"])
        self.controls["apply_video"].grid(row=1, column=1, sticky="ew",
                                          padx=4, pady=(4, 0))
        self.controls["apply_placement"] = ttk.Button(
            buttons, text="Apply placement",
            command=callbacks["on_apply_placement"])
        self.controls["apply_placement"].grid(row=1, column=2, sticky="ew",
                                              pady=(4, 0))

        bundled = ttk.Frame(self, style="Surface.TFrame")
        bundled.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        bundled.columnconfigure(3, weight=1)
        ttk.Label(bundled, text="filter:", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 4))
        filter_entry = ttk.Entry(bundled, textvariable=self.filter_var, width=12)
        filter_entry.grid(row=0, column=1, sticky="w", padx=(0, 8))
        filter_entry.bind("<KeyRelease>", lambda _e: self.apply_plan_filter())
        self.filter_var.trace_add("write", lambda *_a: self.apply_plan_filter())

        ttk.Label(bundled, text="bundled:", style="Muted.TLabel").grid(
            row=0, column=2, sticky="e", padx=(0, 4))
        self.plan_picker = ttk.Combobox(bundled, textvariable=self.plan_file_var,
                                        values=self._all_plans, width=22,
                                        state="readonly")
        self.plan_picker.grid(row=0, column=3, sticky="ew")
        self.plan_picker.bind("<<ComboboxSelected>>", callbacks["on_pick_plan"])

    def apply_plan_filter(self):
        """Filter the bundled plan picker values by the current search string."""
        filtered = filter_plan_names(self._all_plans, self.filter_var.get())
        self.plan_picker.configure(values=filtered)

    def load_plan(self, plan):
        for key in pm.PLAN_FIELDS:
            value = getattr(plan, key)
            text = (f"{float(value):g}" if key in ("warmup_s", "duration_s")
                    else str(value))
            self.form_vars[key].set(text)
        self.load_video_vars(plan)

    def load_video_vars(self, plan):
        """Show a plan's explicit X/Y video blocks in the panel combos."""
        for tier in ("x", "y"):
            block = (plan.x_video if tier == "x" else plan.y_video) or {}
            size = block.get("size")
            if size:
                self.video_vars[f"{tier}_size"].set(f"{size[0]}x{size[1]}")
            if block.get("fps"):
                self.video_vars[f"{tier}_fps"].set(str(block["fps"]))

    def form_fields(self):
        return {key: var.get() for key, var in self.form_vars.items()}

    def video_blocks(self):
        """Return ``(x_video, y_video)`` dicts built from the tier dropdowns."""
        blocks = []
        for tier in ("x", "y"):
            size = self.video_vars[f"{tier}_size"].get().strip()
            fps_raw = self.video_vars[f"{tier}_fps"].get().strip()
            block = {}
            if size:
                block["size"] = size
            if fps_raw:
                try:
                    block["fps"] = int(fps_raw)
                except ValueError:
                    block["fps"] = fps_raw
            blocks.append(block)
        return blocks[0], blocks[1]

    def refresh_picker(self, plan_dir=None):
        self._all_plans = [path.name for path in pm.plan_files(plan_dir or self.plan_dir)]
        self.apply_plan_filter()


class TasksPanel(ttk.LabelFrame):
    """WS3.5: per-stage placement rows (A-E + L) with a cost label."""

    def __init__(self, parent, on_task_changed):
        super().__init__(parent, text="Task Placement (X / Y)",
                         style="Card.TLabelframe", padding=(10, 6))
        for column in range(4):
            self.columnconfigure(column, weight=1)
        self.task_vars = {}
        self.task_combos = {}
        for index, task in enumerate(pm.TASK_ROWS):
            row, column = divmod(index, 3)
            title = pm.stage_title(task)
            ttk.Label(self, text=title, style="Muted.TLabel").grid(
                row=row, column=column * 2, sticky="w", padx=(0, 4), pady=2)
            var = tk.StringVar(value="X")
            combo = ttk.Combobox(self, textvariable=var, width=5,
                                 values=pm.TIER_CHOICES, state="normal")
            if task == "L":
                combo.configure(state="disabled")   # pinned to X by design
            combo.grid(row=row, column=column * 2 + 1, sticky="w",
                       padx=(0, 10), pady=2)
            combo.bind("<<ComboboxSelected>>", on_task_changed)
            self.task_vars[task] = var
            self.task_combos[task] = combo
        ttk.Label(self, text="U \u2192 Z (fixed)", style="Muted.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))
        self.chain_var = tk.StringVar(value="0 crossing(s) \u00b7 stream from X")
        ttk.Label(self, textvariable=self.chain_var,
                  style="Accent.TLabel").grid(row=2, column=2, columnspan=4,
                                              sticky="w", pady=(2, 0))

    def tasks_from_form(self):
        return {task: var.get().strip().upper() or "X"
                for task, var in self.task_vars.items()}

    def set_tasks(self, tasks):
        for task, var in self.task_vars.items():
            if task in tasks:
                var.set(str(tasks[task]).upper())
        self.update_chain_label()

    def update_chain_label(self):
        self.chain_var.set(pm.chain_summary(self.tasks_from_form()))

    def refresh_states(self, editable):
        for task, combo in self.task_combos.items():
            if task == "L":
                combo.configure(state="disabled")   # pinned to X
            else:
                combo.configure(state="normal" if editable else "disabled")


class EventsPanel(ttk.LabelFrame):
    """Timeline event list and Add/Remove editor."""

    def __init__(self, parent, on_add_event, on_remove_event):
        super().__init__(parent, text="Timeline Events",
                         style="Card.TLabelframe", padding=(10, 6))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.event_vars = {}
        self.controls = {}

        self.event_tree = ttk.Treeview(
            self, columns=("at", "kind", "label", "hold", "window"),
            show="headings", height=6, selectmode="browse")
        for column, title, width in (("at", "at_s", 60), ("kind", "kind", 80),
                                     ("label", "value", 210),
                                     ("hold", "hold", 70),
                                     ("window", "window", 150)):
            self.event_tree.heading(column, text=title)
            self.event_tree.column(column, width=width, anchor="w")
        self.event_tree.tag_configure("odd", background=PALETTE["row_odd"])
        self.event_tree.tag_configure("even", background=PALETTE["row_even"])
        self.event_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical",
                               command=self.event_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.event_tree.configure(yscrollcommand=scroll.set)

        row = ttk.Frame(self, style="Surface.TFrame")
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.event_vars["at_s"] = tk.StringVar()
        self.event_vars["kind"] = tk.StringVar(value="delay")
        self.event_vars["value"] = tk.StringVar()
        self.event_vars["hold_s"] = tk.StringVar()
        # Grid, not pack: packed on one line the Remove button collapsed to
        # 1 px once Add filled the row (the delete button looked missing).
        row.columnconfigure(1, weight=1)
        row.columnconfigure(3, weight=1)
        row.columnconfigure(5, weight=1)
        ttk.Label(row, text="at s", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Entry(row, textvariable=self.event_vars["at_s"], width=6).grid(
            row=0, column=1, sticky="ew", padx=(4, 8))
        ttk.Combobox(row, textvariable=self.event_vars["kind"],
                     values=("delay", "mode", "pattern", "pause"), width=8,
                     state="readonly").grid(row=0, column=2, sticky="w")
        ttk.Label(row, text="value", style="Muted.TLabel").grid(
            row=0, column=3, sticky="w", padx=(8, 0))
        ttk.Entry(row, textvariable=self.event_vars["value"], width=8).grid(
            row=0, column=4, sticky="ew", padx=(4, 8))
        ttk.Label(row, text="hold s", style="Muted.TLabel").grid(
            row=0, column=5, sticky="w")
        ttk.Entry(row, textvariable=self.event_vars["hold_s"], width=6).grid(
            row=0, column=6, sticky="ew", padx=(4, 8))
        ttk.Button(row, text="Add", style="Primary.TButton",
                   command=on_add_event).grid(row=0, column=7, sticky="ew")
        self.controls["remove_event"] = ttk.Button(
            row, text="Remove", style="Danger.TButton",
            command=on_remove_event)
        self.controls["remove_event"].grid(row=1, column=6, columnspan=2,
                                           sticky="ew", pady=(4, 0))
        ttk.Label(row, text="delays may not overlap; hold is the window length",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=6,
                                             sticky="w", pady=(4, 0))

    def refresh(self, plan):
        self.event_tree.delete(*self.event_tree.get_children())
        for idx, row in enumerate(pm.event_rows(plan)):
            tag = "even" if idx % 2 == 0 else "odd"
            self.event_tree.insert("", "end", iid=str(row["index"]),
                                   tags=(tag,),
                                   values=(row["at_s"], row["kind"],
                                           row["label"], row["hold"],
                                           row["window"]))

    def selected_index(self):
        selection = self.event_tree.selection()
        return int(selection[0]) if selection else None


class TimelinePanel(ttk.LabelFrame):
    """ASCII timeline preview of scheduled plan events."""

    def __init__(self, parent):
        super().__init__(parent, text="Timeline Preview",
                         style="Card.TLabelframe", padding=(10, 6))
        self.columnconfigure(0, weight=1)
        self.timeline = tk.Text(
            self,
            height=6,
            wrap="none",
            font=FONTS["mono_small"],
            background=PALETTE["input_bg"],
            foreground=PALETTE["text"],
            insertbackground=PALETTE["accent"],
            selectbackground=PALETTE["select_bg"],
            selectforeground=PALETTE["select_fg"],
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=PALETTE["border"],
            padx=6,
            pady=4,
        )
        self.timeline.grid(row=0, column=0, sticky="ew")
        ttk.Label(self, text=pm.timeline_legend(), style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(4, 0))

    def refresh(self, plan):
        self.timeline.configure(state="normal")
        self.timeline.delete("1.0", "end")
        for row in pm.timeline_rows(plan, width=40):
            self.timeline.insert(
                "end", f"{row['kind']:<8}{row['bar']}  {row['labels']}\n")
        self.timeline.configure(state="disabled")
