#!/usr/bin/env python3
# Sonic Superstars Recomp - Copyright 2026 EMO Dev LAB
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Standalone setup and play window."""

import argparse
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from setup_game import ROOT, default_jobs, find_clang, game_paths, installed, positive_jobs, validate_dump
from settings import SettingsWindow, ini_values, save_ini, configure_style
from prerequisites import (DotnetUnavailable, VulkanUnavailable, install_command, require_dotnet_10,
                           require_vulkan_hardware)

DATA = ROOT / "data"


def format_elapsed(seconds):
    seconds = max(0, int(seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return "%02d:%02d:%02d" % (hours, minutes, seconds)


def parse_progress(line):
    match = re.match(r"^\s*(Scanning shader assets:|Precompiling shaders:)\s+(\d+)/(\d+)\b", line)
    if match:
        done, total = int(match.group(2)), int(match.group(3))
        if total > 0 and done <= total:
            return ("Scanning shader assets" if match.group(1).startswith("Scanning") else
                    "Precompiling shaders", done, total)
    match = re.match(r"^\s*(C generated:|compiled)\s+(\d+)/(\d+)\b", line)
    if match:
        done, total = int(match.group(2)), int(match.group(3))
        if total > 0 and done <= total:
            return ("Generating C" if match.group(1) == "C generated:" else "Compiling", done, total)
    for prefix, stage in (("Analyzing the code", "Analyzing game code"),
                          ("Translating ARM64 to C", "Generating C"),
                          ("Copying romfs", "Copying game data"),
                          ("Compiling with", "Compiling"),
                          ("Linking ", "Linking")):
        if line.strip().startswith(prefix):
            return (stage, None, None)
    return None


class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sonic Superstars Recomp")
        self.geometry("1100x700")
        self.minsize(720, 540)
        self.configure(bg="#b8eaff")
        configure_style(self)
        icon = ROOT / "assets" / "launcher.png"
        if icon.is_file():
            self.icon_image = tk.PhotoImage(file=str(icon))
            self.iconphoto(True, self.icon_image)
        self.messages = queue.Queue()
        self.process = None
        self.source = tk.StringVar()
        self.status = tk.StringVar()
        self.compiler = tk.StringVar(value="clang")
        self.jobs = tk.StringVar(value=str(default_jobs()))
        self.progress_text = tk.StringVar(value="Waiting to install")
        self.elapsed_text = tk.StringVar(value="Elapsed time: 00:00:00")
        self.install_started = None
        self.setup_vulkan_checked = False
        self.setup_force_opengl = False
        self.dependency_package = None
        self.dependency_callback = None
        self.progress_stage = None
        self.shader_work = None
        self.poll_timer = None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.build_ui()
        self.refresh()
        self.poll_timer = self.after(100, self.poll)

    def build_ui(self):
        shell = tk.Frame(self, bg="#f5f9ff", highlightbackground="#16a8e8", highlightthickness=2)
        shell.pack(fill="both", expand=True, padx=10, pady=10)
        top = tk.Frame(shell, bg="#0754bf", padx=22, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="SONIC SUPERSTARS", bg="#0754bf", fg="white",
                 font=("Arial", 19, "bold")).pack(anchor="w")
        tk.Label(top, text="RECOMP  /  SETUP & PLAY", bg="#0754bf", fg="#cbeeff",
                 font=("Arial", 9, "bold")).pack(anchor="w")
        tk.Label(top, textvariable=self.status, bg="#d6f7ed", fg="#176f68",
                 padx=12, pady=5, font=("Arial", 9, "bold")).place(relx=1, rely=.5, anchor="e", x=-4)
        tk.Frame(shell, bg="#ffce39", height=5).pack(fill="x")

        footer = tk.Frame(shell, bg="#f5f9ff", padx=18, pady=7)
        footer.pack(side="bottom", fill="x")
        tk.Label(footer, text="POWERED BY SwitchRecomp / EMO Dev LAB", bg="#f5f9ff", fg="#61769e",
                 font=("Arial", 8, "bold")).pack(side="right")

        body = tk.Frame(shell, bg="#f5f9ff")
        body.pack(fill="both", expand=True)
        nav = tk.Frame(body, bg="#e8f3ff", width=150, padx=12, pady=20)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        tk.Label(nav, text="MENU", bg="#e8f3ff", fg="#7187ab", font=("Arial", 8, "bold")).pack(anchor="w", padx=8, pady=(0, 10))
        self.nav_buttons = {}
        for key, label in (("play", "Play"), ("files", "Game files")):
            button = tk.Button(nav, text=label, anchor="w", relief="flat", borderwidth=0,
                               padx=12, pady=8, font=("Arial", 10, "bold"),
                               command=lambda page=key: self.show_page(page))
            button.pack(fill="x", pady=2)
            self.nav_buttons[key] = button
        self.settings_button = tk.Button(nav, text="Settings", anchor="w", relief="flat", borderwidth=0,
                                         padx=12, pady=8, font=("Arial", 10, "bold"),
                                         bg="#e8f3ff", fg="#284674", activebackground="#d6e8ff",
                                         command=self.open_settings)
        self.settings_button.pack(fill="x", pady=2)
        tk.Button(nav, text="Quit", anchor="w", relief="flat", borderwidth=0, padx=12, pady=8,
                  bg="#e8f3ff", fg="#284674", activebackground="#d6e8ff",
                  font=("Arial", 10, "bold"), command=self.close).pack(side="bottom", fill="x")

        content = tk.Frame(body, bg="#f5f9ff", padx=20, pady=16)
        content.pack(side="left", fill="both", expand=True)
        self.pages = {}
        play = tk.Frame(content, bg="#f5f9ff")
        files = tk.Frame(content, bg="#f5f9ff")
        self.pages.update(play=play, files=files)

        self.hero_canvas = tk.Canvas(play, bg="#0754bf", highlightthickness=0)
        self.hero_canvas.pack(fill="both", expand=True)
        self.hero_source = self.hero_image = None
        self.hero_canvas.bind("<Configure>", self.draw_hero)
        hero = tk.Frame(self.hero_canvas, bg="#0754bf", padx=26, pady=26)
        self.hero_canvas.create_window(0, 0, window=hero, anchor="nw", tags="content")
        tk.Label(hero, text="READY FOR A NEW", bg="#0754bf", fg="#a9ddff",
                 font=("Arial", 10, "bold")).pack(anchor="w")
        tk.Label(hero, text="SUPER ADVENTURE", bg="#0754bf", fg="white",
                 font=("Arial", 23, "bold"), wraplength=550, justify="left").pack(anchor="w", pady=(6, 8))
        tk.Label(hero, text="Your game. Your adventure.\nSet up your files, choose your settings, and play.",
                 bg="#0754bf", fg="#d7efff", font=("Arial", 11), justify="left").pack(anchor="w")
        self.play_button = ttk.Button(hero, text="PLAY  >", style="SonicAccent.TButton", command=self.play)
        self.play_button.pack(anchor="w", pady=(24, 10), ipadx=24, ipady=4)
        ttk.Button(hero, text="Manage game files", command=lambda: self.show_page("files")).pack(anchor="w")
        ttk.Button(hero, text="Choose background...", command=self.choose_background).pack(anchor="w", pady=(8, 0))
        self.background_note = tk.StringVar(value="GAME FILES STAY ON YOUR PC")
        tk.Label(hero, textvariable=self.background_note, bg="#0754bf", fg="#ffda59",
                 wraplength=320, justify="left", font=("Arial", 9, "bold")).pack(anchor="w", pady=(20, 0))
        self.load_background()

        tk.Label(files, text="YOUR GAME FILES", bg="#f5f9ff", fg="#1c3e73",
                 font=("Arial", 15, "bold")).pack(anchor="w")
        tk.Label(files, text="Choose your extracted game folder containing exefs and romfs.",
                 bg="#f5f9ff", fg="#526b92", wraplength=680, justify="left").pack(anchor="w", pady=(3, 5))
        row = tk.Frame(files, bg="#f5f9ff")
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.source).pack(side="left", fill="x", expand=True, ipady=4)
        ttk.Button(row, text="Browse...", command=self.browse).pack(side="left", padx=(8, 0))
        choices = tk.Frame(files, bg="#f5f9ff")
        choices.pack(fill="x", pady=(8, 0))
        choices.columnconfigure(0, weight=1)
        tk.Label(choices, text="COMPILER", bg="#f5f9ff", fg="#7187ab", font=("Arial", 8, "bold")).grid(row=0, column=0, sticky="w")
        for index, (text, value) in enumerate((("Faster install (Clang-O1)", "clang"),
                                               ("Faster install (GCC -O1)", "fast"),
                                               ("More optimized (GCC -O2)", "optimized")), 1):
            tk.Radiobutton(choices, text=text, variable=self.compiler, value=value, anchor="w",
                           bg="#f5f9ff", fg="#284674", selectcolor="white",
                           activebackground="#f5f9ff", activeforeground="#0754bf").grid(row=index, column=0, sticky="ew")
        workers = tk.Frame(choices, bg="#f5f9ff")
        workers.grid(row=0, column=1, rowspan=4, sticky="ne", padx=(12, 0))
        tk.Label(workers, text="CPU core threads:", bg="#f5f9ff", fg="#284674").pack(side="left")
        ttk.Spinbox(workers, from_=1, to=max(1, os.cpu_count() or 1), width=4,
                    textvariable=self.jobs).pack(side="left", padx=(4, 0))
        buttons = tk.Frame(files, bg="#f5f9ff")
        buttons.pack(fill="x", pady=(8, 0))
        self.setup_button = ttk.Button(buttons, text="Install game", style="SonicAccent.TButton", command=self.start_setup)
        self.setup_button.pack(side="left")
        self.shader_button = ttk.Button(buttons, text="Prepare shaders", command=self.offer_shader_preparation)
        self.shader_button.pack(side="left", padx=(8, 0))
        self.cancel_shader_button = ttk.Button(buttons, text="Cancel shaders", command=self.cancel_shader_preparation)
        self.cancel_shader_button.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Open data folder", command=self.open_data).pack(side="left", padx=(8, 0))
        self.progress = ttk.Progressbar(files, maximum=100, mode="determinate")
        self.progress.pack(fill="x", pady=(10, 0))
        progress_row = tk.Frame(files, bg="#f5f9ff")
        progress_row.pack(fill="x")
        tk.Label(progress_row, textvariable=self.progress_text, bg="#f5f9ff", fg="#284674").pack(side="left")
        tk.Label(progress_row, textvariable=self.elapsed_text, bg="#f5f9ff", fg="#60799e").pack(side="right")
        tk.Label(files, text="SETUP LOG", bg="#f5f9ff", fg="#7187ab",
                 font=("Arial", 8, "bold")).pack(anchor="w", pady=(8, 3))
        logframe = tk.Frame(files, bg="#d9e8f8", padx=1, pady=1)
        logframe.pack(fill="both", expand=True)
        self.log = tk.Text(logframe, height=4, bg="#edf5ff", fg="#284674", insertbackground="#284674",
                           relief="flat", wrap="word", state="disabled", padx=10, pady=8)
        scroll = ttk.Scrollbar(logframe, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.show_page("play" if installed(DATA) else "files")

    def show_page(self, page):
        for name, frame in self.pages.items():
            frame.pack_forget()
            self.nav_buttons[name].configure(bg="#cfe4ff" if name == page else "#e8f3ff",
                                             fg="#0754bf" if name == page else "#284674",
                                             activebackground="#d6e8ff")
        self.pages[page].pack(fill="both", expand=True)

    def draw_hero(self, event=None):
        self.hero_canvas.delete("background")
        width = event.width if event else self.hero_canvas.winfo_width()
        height = event.height if event else self.hero_canvas.winfo_height()
        if self.hero_source:
            divisor = max(1, min(self.hero_source.width() // max(1, width),
                                 self.hero_source.height() // max(1, height)))
            self.hero_image = self.hero_source.subsample(divisor, divisor)
            self.hero_canvas.create_image(width, height // 2, image=self.hero_image, anchor="e", tags="background")
        else:
            self.hero_canvas.create_oval(width - 380, -100, width + 220, 500, outline="#1c86dd", width=42, tags="background")
            self.hero_canvas.create_oval(width - 220, height - 250, width + 80, height + 50,
                                         outline="#08b6ad", width=25, tags="background")
            self.hero_canvas.create_oval(width - 120, 35, width - 65, 90, outline="#ffce39", width=8, tags="background")
        self.hero_canvas.tag_lower("background")

    def load_background(self):
        path_file = DATA / "launcher-background.txt"
        if not path_file.exists():
            return
        try:
            path = path_file.read_text(encoding="utf-8").strip()
            if not path:
                raise ValueError("The saved background path is empty.")
            self.hero_source = tk.PhotoImage(file=path)
        except (OSError, UnicodeError, ValueError, tk.TclError) as exc:
            self.background_note.set("Background unavailable: " + str(exc))

    def choose_background(self):
        path = filedialog.askopenfilename(title="Choose your own screenshot", filetypes=(("PNG image", "*.png"),))
        if not path:
            return
        try:
            image = tk.PhotoImage(file=path)
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "launcher-background.txt").write_text(path, encoding="utf-8")
        except (OSError, UnicodeError, tk.TclError) as exc:
            messagebox.showerror("Could not set background", str(exc), parent=self)
            return
        self.hero_source = image
        self.background_note.set("BACKGROUND: " + Path(path).name)
        self.draw_hero()

    def append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def refresh(self):
        ready = installed(DATA)
        self.status.set("Ready to play" if ready else "Game files required")
        self.play_button.configure(state="normal" if ready and not self.process else "disabled")
        self.settings_button.configure(state="normal" if ready and not self.process else "disabled")
        self.shader_button.configure(state="normal" if ready and not self.process else "disabled")
        self.cancel_shader_button.configure(state="normal" if self.shader_work and self.process else "disabled")
        self.setup_button.configure(state="disabled" if ready or self.process else "normal")

    def update_progress(self, line):
        state = parse_progress(line)
        if state is None:
            return
        stage, done, total = state
        if done is None:
            if self.progress_stage != stage or str(self.progress["mode"]) != "indeterminate":
                self.progress.stop()
                self.progress.configure(mode="indeterminate")
                self.progress.start(15)
            self.progress_text.set(stage + "...")
        else:
            old = float(self.progress["value"]) if self.progress_stage == stage and str(self.progress["mode"]) == "determinate" else 0
            done = max(done, min(total, int(old)))
            self.progress.stop()
            self.progress.configure(mode="determinate", maximum=total, value=done)
            self.progress_text.set("%s: %d / %d (%.1f%%)" % (stage, done, total, 100 * done / total))
        self.progress_stage = stage

    def browse(self):
        path = filedialog.askdirectory(title="Choose your extracted Sonic Superstars game folder")
        if path:
            self.source.set(path)

    def start_setup(self):
        if self.process:
            return
        source = self.source.get().strip()
        if not source:
            messagebox.showerror("Game files required", "Choose your extracted game folder first.", parent=self)
            return
        try:
            jobs = positive_jobs(self.jobs.get())
        except argparse.ArgumentTypeError as exc:
            messagebox.showerror("Invalid CPU core threads", str(exc), parent=self)
            return
        try:
            validate_dump(source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Invalid game files", str(exc), parent=self)
            return
        if self.install_started is None:
            self.install_started = time.monotonic()
            self.elapsed_text.set("Elapsed time: 00:00:00")
        if not self.check_setup_vulkan():
            return
        if self.compiler.get() == "clang" and not find_clang():
            self.install_clang()
            return
        python = Path(sys.executable)
        if sys.platform == "win32" and python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        cmd = [str(python), "-u", str(ROOT / "launcher" / "setup_game.py"),
               "--game", source, "--data-root", str(DATA), "--compiler", self.compiler.get(), "--jobs", str(jobs)]
        if self.setup_force_opengl:
            cmd.extend(["--renderer", "opengl"])
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        try:
            self.process = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace", creationflags=flags,
                                            env=env)
        except OSError as exc:
            self.install_started = None
            self.setup_vulkan_checked = self.setup_force_opengl = False
            messagebox.showerror("Could not start setup", str(exc), parent=self)
            return
        self.status.set("Installing...")
        self.refresh()
        self.status.set("Installing...")
        self.progress_stage = None
        self.progress.configure(mode="indeterminate", maximum=100, value=0)
        self.progress.start(15)
        self.progress_text.set("Preparing installation...")
        threading.Thread(target=self.read_output, daemon=True).start()

    def check_setup_vulkan(self):
        if self.setup_vulkan_checked or not (ROOT / "assets" / "vulkan-enabled").is_file():
            return True
        try:
            require_vulkan_hardware()
            require_dotnet_10()
        except DotnetUnavailable as exc:
            if self.install_dependency("dotnet", self.start_setup):
                return False
            reason = str(exc)
        except VulkanUnavailable as exc:
            reason = str(exc)
        except (OSError, ValueError) as exc:
            self.update_elapsed()
            self.install_started = None
            messagebox.showerror("Could not check Vulkan", str(exc), parent=self)
            return False
        else:
            self.setup_vulkan_checked = True
            return True
        if not messagebox.askyesno("Vulkan unavailable",
                                   reason + "\n\nInstall the game with OpenGL instead?", parent=self):
            self.update_elapsed()
            self.install_started = None
            return False
        self.setup_vulkan_checked = True
        self.setup_force_opengl = True
        return True

    def install_clang(self):
        if not self.install_dependency("clang", self.start_setup):
            self.update_elapsed()
            self.install_started = None
            self.setup_vulkan_checked = self.setup_force_opengl = False

    def install_dependency(self, package, callback):
        if self.process:
            messagebox.showwarning("Operation in progress", "Wait for the current operation to finish.", parent=self)
            return False
        name = "Clang" if package == "clang" else ".NET 10 runtime"
        try:
            cmd = install_command(package)
        except (OSError, ValueError) as exc:
            messagebox.showerror(name + " unavailable", str(exc), parent=self)
            return False
        if not messagebox.askyesno(
                "Install " + name,
                name + " was not found. Download and install it using your system package manager?\n\n"
                "This may require administrator approval and accepts the package and source agreements. "
                "It changes the system installation.",
                parent=self):
            return False
        try:
            self.process = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace",
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            messagebox.showerror("Could not install " + name, str(exc), parent=self)
            return False
        self.dependency_package = package
        self.dependency_callback = callback
        self.refresh()
        self.status.set("Installing " + name + "...")
        self.progress_stage = None
        self.progress.configure(mode="indeterminate")
        self.progress.start(15)
        threading.Thread(target=self.read_output, args=("dependency_done",), daemon=True).start()
        return True

    def read_output(self, done_kind="done"):
        process = self.process
        for line in process.stdout:
            self.messages.put(("line", line))
        self.messages.put((done_kind, process.wait()))

    def update_elapsed(self):
        if self.install_started is not None:
            self.elapsed_text.set("Elapsed time: " + format_elapsed(time.monotonic() - self.install_started))

    def poll(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "line":
                    self.append(value)
                    self.update_progress(value)
                elif kind == "dependency_done":
                    package, callback = self.dependency_package, self.dependency_callback
                    self.dependency_package = self.dependency_callback = None
                    self.process = None
                    self.progress.stop()
                    self.refresh()
                    try:
                        if value:
                            raise ValueError("The package manager exited with code %d." % value)
                        if package == "clang" and not find_clang():
                            raise ValueError("Clang is still unavailable after installation.")
                        if package == "dotnet":
                            require_dotnet_10()
                    except (OSError, ValueError) as exc:
                        self.update_elapsed()
                        self.install_started = None
                        self.setup_vulkan_checked = self.setup_force_opengl = False
                        messagebox.showerror("Prerequisite installation failed",
                                             str(exc) + " See the setup log.", parent=self)
                    else:
                        callback()
                elif kind == "shader_done":
                    self.update_elapsed()
                    self.install_started = None
                    self.process = None
                    if self.shader_work:
                        self.shader_work.cleanup()
                        self.shader_work = None
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=100, value=0 if value else 100)
                    self.progress_text.set("Shader preparation cancelled" if value == 130 else
                                           "Shader preparation incomplete" if value else "Shader preparation complete (100%)")
                    self.progress_stage = None
                    self.refresh()
                    if value == 130:
                        messagebox.showinfo("Shader preparation cancelled",
                                            "Already prepared shaders remain in the cache.", parent=self)
                    elif value:
                        messagebox.showwarning("Shader preparation incomplete",
                                               "The game is installed, but some shaders were not prepared. "
                                               "See the setup log.", parent=self)
                    else:
                        messagebox.showinfo("Shader preparation complete",
                                            "Vulkan shader stages are prepared. GPU pipelines may still "
                                            "compile during gameplay.", parent=self)
                else:
                    self.update_elapsed()
                    self.setup_vulkan_checked = False
                    self.setup_force_opengl = False
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=100, value=0 if value else 100)
                    self.progress_text.set("Installation failed" if value else "Installation complete (100%)")
                    self.progress_stage = None
                    self.process = None
                    self.refresh()
                    if value:
                        self.install_started = None
                        messagebox.showerror("Setup failed", "See the setup log for details.", parent=self)
                    else:
                        self.install_started = None
                        self.offer_shader_preparation()
        except queue.Empty:
            pass
        self.update_elapsed()
        self.poll_timer = self.after(100, self.poll)

    def offer_shader_preparation(self):
        if self.process or not installed(DATA):
            return
        if not messagebox.askyesno(
                "Prepare Vulkan shaders",
                "The game is installed. Prepare Vulkan shader stages now?\n\n"
                "This can take 30 minutes or longer and requires .NET 10. "
                "Close the game first. GPU pipelines may still compile during gameplay. "
                "You can cancel or prepare shaders later.",
                parent=self):
            self.update_elapsed()
            self.install_started = None
            return
        self.prepare_shaders()

    def prepare_shaders(self):
        if self.process or not installed(DATA):
            return
        try:
            jobs = positive_jobs(self.jobs.get())
            require_dotnet_10()
        except DotnetUnavailable:
            if not self.install_dependency("dotnet", self.prepare_shaders):
                self.update_elapsed()
                self.install_started = None
            return
        except (argparse.ArgumentTypeError, OSError, ValueError) as exc:
            self.update_elapsed()
            self.install_started = None
            messagebox.showerror("Cannot prepare shaders", str(exc), parent=self)
            return
        exe, _ = game_paths(DATA)
        python = Path(sys.executable)
        if sys.platform == "win32" and python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        try:
            self.shader_work = tempfile.TemporaryDirectory(prefix="sonic-shader-control-")
            cancel_file = Path(self.shader_work.name) / "cancel"
            command = [str(python), "-u", str(ROOT / "tools" / "nxshader" / "nxs_offline.py"),
                       "--game", str(exe.parent), "--cancel-file", str(cancel_file), "--jobs", str(jobs)]
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace",
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                            env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        except OSError as exc:
            if self.shader_work:
                self.shader_work.cleanup()
                self.shader_work = None
            self.update_elapsed()
            self.install_started = None
            messagebox.showerror("Cannot prepare shaders", str(exc), parent=self)
            return
        self.refresh()
        self.status.set("Preparing Vulkan shaders...")
        self.progress_stage = None
        self.progress.configure(mode="indeterminate")
        self.progress.start(15)
        self.progress_text.set("Scanning shader assets...")
        threading.Thread(target=self.read_output, args=("shader_done",), daemon=True).start()

    def cancel_shader_preparation(self):
        if not self.shader_work or not self.process:
            return
        try:
            (Path(self.shader_work.name) / "cancel").touch()
        except OSError as exc:
            messagebox.showerror("Cannot cancel shader preparation", str(exc), parent=self)
            return
        self.cancel_shader_button.configure(state="disabled")
        self.status.set("Cancelling shader preparation...")

    def play(self):
        exe, _ = game_paths(DATA)
        if not installed(DATA):
            self.refresh()
            messagebox.showerror("Game not ready", "Install the game files first.", parent=self)
            return
        try:
            ini = exe.with_suffix(".ini")
            renderer = ini_values(ini.read_text(encoding="utf-8")).get("renderer", "opengl")
            env = None
            if renderer == "vulkan":
                try:
                    if not (ROOT / "assets" / "vulkan-enabled").is_file():
                        raise VulkanUnavailable("This release was not built with Vulkan support.")
                    require_vulkan_hardware()
                    dotnet = require_dotnet_10()
                except DotnetUnavailable:
                    if self.install_dependency("dotnet", self.play):
                        return
                    if not self.offer_opengl(ini, ".NET 10 is unavailable."):
                        return
                except VulkanUnavailable as exc:
                    if not self.offer_opengl(ini, str(exc)):
                        return
                else:
                    env = dict(os.environ, PATH=str(Path(dotnet).parent) + os.pathsep + os.environ.get("PATH", ""))
            subprocess.Popen([str(exe)], cwd=exe.parent, env=env)
        except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Could not start the game", str(exc), parent=self)

    def offer_opengl(self, ini, reason):
        if not messagebox.askyesno("Vulkan unavailable",
                                   reason + "\n\nSwitch to OpenGL and continue?", parent=self):
            return False
        save_ini(ini, {"renderer": "opengl"})
        return True

    def open_data(self):
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(DATA)
            else:
                subprocess.Popen(["xdg-open", str(DATA)])
        except OSError as exc:
            messagebox.showerror("Could not open the data folder", str(exc), parent=self)

    def open_settings(self):
        exe, _ = game_paths(DATA)
        try:
            SettingsWindow(self, exe.with_suffix(".ini"))
        except (OSError, UnicodeError, ValueError) as exc:
            messagebox.showerror("Could not open settings", str(exc), parent=self)

    def close(self):
        if self.process:
            messagebox.showinfo("Setup is running", "Wait for setup to finish before closing the launcher.", parent=self)
            return
        self.destroy()

    def destroy(self):
        if self.poll_timer:
            self.after_cancel(self.poll_timer)
            self.poll_timer = None
        super().destroy()


if __name__ == "__main__":
    Launcher().mainloop()
