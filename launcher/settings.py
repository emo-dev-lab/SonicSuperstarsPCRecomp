#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Launcher settings for an installed game."""

import math
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk

from setup_game import ROOT
from prerequisites import DotnetUnavailable, require_dotnet_10

LANGUAGES = ("Japanese", "English (US)", "French", "German", "Italian", "Spanish", "Chinese",
             "Korean", "Dutch", "Portuguese", "Russian", "Taiwanese", "English (UK)",
             "French (Canada)", "Spanish (Latin America)")
KEYS = (
    ("A", "key_a", "x"), ("B", "key_b", "z"), ("X", "key_x", "c"), ("Y", "key_y", "v"),
    ("L", "key_l", "q"), ("R", "key_r", "e"), ("ZL", "key_zl", "1"), ("ZR", "key_zr", "3"),
    ("+", "key_plus", "enter"), ("-", "key_minus", "backspace"),
    ("D-pad left", "key_left", "left"), ("D-pad up", "key_up", "up"),
    ("D-pad right", "key_right", "right"), ("D-pad down", "key_down", "down"),
    ("Left stick left", "key_lstick_left", "a"), ("Left stick up", "key_lstick_up", "w"),
    ("Left stick right", "key_lstick_right", "d"), ("Left stick down", "key_lstick_down", "s"),
    ("Right stick left", "key_rstick_left", "j"), ("Right stick up", "key_rstick_up", "i"),
    ("Right stick right", "key_rstick_right", "l"), ("Right stick down", "key_rstick_down", "k"),
)
PAD = (
    ("A", "pad_a", "Right / Xbox B"), ("B", "pad_b", "Bottom / Xbox A"),
    ("X", "pad_x", "Top / Xbox Y"), ("Y", "pad_y", "Left / Xbox X"),
    ("Left stick click", "pad_lstick", "Left stick click"), ("Right stick click", "pad_rstick", "Right stick click"),
    ("L", "pad_l", "Left shoulder"), ("R", "pad_r", "Right shoulder"),
    ("ZL", "pad_zl", "Left trigger"), ("ZR", "pad_zr", "Right trigger"),
    ("+", "pad_plus", "Start"), ("-", "pad_minus", "Back"),
    ("D-pad left", "pad_left", "D-pad left"), ("D-pad up", "pad_up", "D-pad up"),
    ("D-pad right", "pad_right", "D-pad right"), ("D-pad down", "pad_down", "D-pad down"),
)
KEY_CHOICES = tuple("abcdefghijklmnopqrstuvwxyz0123456789") + ("space", "enter", "backspace", "left", "up", "right", "down")
PAD_CHOICES = tuple(item[2] for item in PAD)
RENDERERS = {"OpenGL": "opengl", "Vulkan": "vulkan"}
RESOLUTION_SCALES = {
    "Native (1x)": "1",
    "1.25x": "1.25",
    "1.5x": "1.5",
    "1.75x": "1.75",
    "2x": "2",
    "2.5x": "2.5",
    "3x": "3",
    "4x": "4",
}


def configure_style(owner):
    style = ttk.Style(owner)
    style.theme_use("clam")
    style.configure(".", font=("Arial", 10), background="#f5f9ff", foreground="#284674")
    style.configure("TFrame", background="#f5f9ff")
    style.configure("TLabel", background="#f5f9ff", foreground="#284674")
    style.configure("TCheckbutton", background="#f5f9ff", foreground="#284674")
    style.configure("TButton", background="#e4efff", foreground="#214274", padding=(10, 5), borderwidth=0)
    style.map("TButton", background=[("active", "#cfe4ff")], foreground=[("disabled", "#93a5c1")])
    style.configure("SonicAccent.TButton", background="#ffce39", foreground="#173565", font=("Arial", 10, "bold"))
    style.map("SonicAccent.TButton", background=[("disabled", "#e4e9ef"), ("active", "#ffdf74")],
              foreground=[("disabled", "#93a5c1")])
    style.configure("TNotebook", background="#f5f9ff", borderwidth=0)
    style.configure("TNotebook.Tab", padding=(14, 8), background="#e4efff", foreground="#284674")
    style.map("TNotebook.Tab", background=[("selected", "#d0e7ff")], foreground=[("selected", "#0754bf")])
    style.configure("Horizontal.TProgressbar", background="#08b6ad", troughcolor="#dceaf8", borderwidth=0)


def resolution_options(value):
    try:
        scale = float(value)
    except ValueError as exc:
        raise ValueError("Invalid resolution scale in the INI file: " + value) from exc
    if not math.isfinite(scale) or not 0.25 <= scale <= 4:
        raise ValueError("Invalid resolution scale in the INI file: " + value)
    choices = dict(RESOLUTION_SCALES)
    for label, saved in choices.items():
        if float(saved) == scale:
            return choices, label
    label = "Current (%sx)" % value
    choices[label] = value
    return choices, label


def ini_values(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and line[0] not in ";#[" and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def save_ini(path, updates):
    path = Path(path)
    original = path.read_text(encoding="utf-8")
    remaining = dict(updates)
    lines = []
    for line in original.splitlines(keepends=True):
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and stripped[:1] not in ";#[" else ""
        if key in updates:
            ending = "\n" if line.endswith(("\n", "\r")) else ""
            lines.append(key + "=" + updates[key] + ending)
            remaining.pop(key, None)
        else:
            lines.append(line)
    if remaining:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += "\n"
        lines.append("\n[Launcher settings]\n")
        lines.extend(key + "=" + value + "\n" for key, value in remaining.items())
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent,
                                         prefix=".sonic-settings-", delete=False) as f:
            temp = Path(f.name)
            f.writelines(lines)
        if path.read_text(encoding="utf-8") != original:
            raise RuntimeError("The settings changed while saving. Close the game and reopen settings.")
        os.replace(temp, path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


class SettingsWindow(tk.Toplevel):
    def __init__(self, owner, path):
        self.path = Path(path)
        self.owner = owner
        self.values = ini_values(self.path.read_text(encoding="utf-8"))
        language = self.values.get("language", "1")
        try:
            language_index = int(language)
            if language_index < 0:
                raise ValueError
            language = LANGUAGES[language_index]
            pad_selected = []
            for index, (_, key, _) in enumerate(PAD):
                physical = int(self.values.get(key, str(index)))
                if physical < 0:
                    raise ValueError
                pad_selected.append(PAD_CHOICES[physical])
        except (ValueError, IndexError) as exc:
            raise ValueError("Invalid language or controller binding in the INI file.") from exc
        renderer = self.renderer_label()
        self.resolution_choices, resolution = resolution_options(self.values.get("resolution", "1"))
        super().__init__(owner)
        self.variables = {}
        self.title("Sonic Superstars settings")
        self.geometry("720x700")
        self.minsize(520, 460)
        self.configure(bg="#f5f9ff")
        header = tk.Frame(self, bg="#0754bf", padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="QUICK SETTINGS", bg="#0754bf", fg="white",
                 font=("Arial", 16, "bold")).pack(anchor="w")
        tk.Frame(self, bg="#ffce39", height=4).pack(fill="x")
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=12, pady=12)
        game, graphics, keyboard, controller = (ttk.Frame(notebook, padding=12) for _ in range(4))
        for frame, title in ((game, "Game"), (graphics, "Graphics"), (keyboard, "Keyboard"), (controller, "Controller")):
            notebook.add(frame, text=title)
        self.check(game, "Fullscreen", "fullscreen", "1")
        self.check(game, "Docked / TV mode", "docked", "0")
        self.choice(game, "Game language", "language", LANGUAGES, language)
        renderer_choice = self.choice(graphics, "Renderer", "renderer", tuple(RENDERERS), renderer)
        if self.values.get("renderer") == "software":
            ttk.Label(graphics, text="Software Vulkan is no longer supported. Select a renderer and save.",
                      foreground="red", wraplength=500).pack(anchor="w", pady=6)
        ttk.Label(graphics, text="Vulkan needs .NET 10 and a Vulkan 1.3 hardware GPU.",
                  wraplength=500, justify="left").pack(anchor="w", pady=6)
        self.resolution_choice = self.choice(graphics, "Internal resolution scale", "resolution",
                                             tuple(self.resolution_choices), resolution)
        self.resolution_note = ttk.Label(graphics, wraplength=500, justify="left")
        self.resolution_note.pack(anchor="w", pady=6)
        renderer_choice.bind("<<ComboboxSelected>>", self.update_resolution_availability)
        self.update_resolution_availability()
        self.check(graphics, "Shadows", "shadows", "1")
        self.check(graphics, "Forced VSync", "forced_vsync", "0")
        self.check(graphics, "Sonic map compatibility", "sonic_map_base_lighting", "1")
        self.check(graphics, "Sonic video texture refresh", "sonic_texture_refresh", "1")
        self.choice(graphics, "Frame limit", "fps_limit", ("60", "30", "Unlimited"),
                    {"1": "60", "60": "60", "30": "30", "0": "Unlimited"}.get(self.values.get("fps_limit", "1"), "60"))
        keys_frame = self.scrolling(keyboard)
        for label, key, default in KEYS:
            self.choice(keys_frame, label, key, KEY_CHOICES, self.values.get(key, default))
        pad_frame = self.scrolling(controller)
        for index, (label, key, _) in enumerate(PAD):
            self.choice(pad_frame, label, key, PAD_CHOICES, pad_selected[index])
        ttk.Label(self, text="Close the game before editing. Changes apply when it next starts.").pack(pady=(0, 5))
        row = ttk.Frame(self)
        row.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(row, text="Save", style="SonicAccent.TButton", command=self.save).pack(side="right", padx=8)
        self.transient(owner)

    def renderer_label(self):
        value = self.values.get("renderer", "opengl")
        if value == "software":
            return "OpenGL"
        for label, name in RENDERERS.items():
            if name == value:
                return label
        raise ValueError("Unsupported renderer in the INI file: " + value)

    def scrolling(self, parent):
        canvas = tk.Canvas(parent, highlightthickness=0)
        scroll = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frame = ttk.Frame(canvas)
        window = canvas.create_window((0, 0), window=frame, anchor="nw")
        frame.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        return frame

    def row(self, parent, label):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, width=25).pack(side="left")
        return row

    def choice(self, parent, label, key, options, value):
        var = tk.StringVar(value=value)
        self.variables[key] = var
        combo = ttk.Combobox(self.row(parent, label), textvariable=var, values=options, state="readonly")
        combo.pack(side="left", fill="x", expand=True)
        return combo

    def update_resolution_availability(self, event=None):
        vulkan = self.variables["renderer"].get() == "Vulkan"
        self.resolution_choice.configure(state="readonly")
        self.resolution_note.configure(text=(
            "Vulkan internal scaling is experimental; some effects may use native resolution or display incorrectly. "
            "Changing this also changes the OpenGL scale." if vulkan else
            "Scales the game's internal render targets; output resolution depends on the game's base resolution. "
            "Dynamic resolution may reduce the scale."))

    def entry(self, parent, label, key, default):
        var = tk.StringVar(value=self.values.get(key, default))
        self.variables[key] = var
        ttk.Entry(self.row(parent, label), textvariable=var).pack(side="left", fill="x", expand=True)

    def check(self, parent, label, key, default):
        var = tk.StringVar(value=self.values.get(key, default))
        self.variables[key] = var
        ttk.Checkbutton(parent, text=label, variable=var, onvalue="1", offvalue="0").pack(anchor="w", pady=4)

    def save(self):
        updates = {key: var.get() for key, var in self.variables.items()}
        try:
            updates["resolution"] = self.resolution_choices[updates["resolution"]]
            resolution = float(updates["resolution"])
            if not math.isfinite(resolution) or not 0.25 <= resolution <= 4:
                raise ValueError("Resolution must be between 0.25 and 4.")
            updates["language"] = str(LANGUAGES.index(updates["language"]))
            renderer = RENDERERS[updates["renderer"]]
            if renderer != "opengl" and not (ROOT / "assets" / "vulkan-enabled").is_file():
                raise ValueError("This release was not built with Vulkan support.")
            if renderer != "opengl":
                try:
                    require_dotnet_10()
                except DotnetUnavailable:
                    self.owner.install_dependency("dotnet", self.retry_save)
                    return
            updates["renderer"] = renderer
            updates["fps_limit"] = {"60": "1", "30": "30", "Unlimited": "0"}[updates["fps_limit"]]
            for _, key, _ in PAD:
                updates[key] = str(PAD_CHOICES.index(updates[key]))
            for _, key, _ in KEYS:
                if updates[key] not in KEY_CHOICES:
                    raise ValueError("Invalid keyboard binding: " + key)
            save_ini(self.path, updates)
        except (OSError, UnicodeError, ValueError, KeyError, RuntimeError) as exc:
            messagebox.showerror("Could not save settings", str(exc), parent=self)
            return
        self.destroy()

    def retry_save(self):
        if self.winfo_exists():
            self.save()
