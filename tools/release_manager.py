#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Local regression and release manager for project maintainers."""

import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
import build_release

MANUAL_CHECKS = (
    ("platforms", "Level 0: cross-platform builds and package checks"),
    ("gpu", "Level 2: homebrew GPU baseline comparisons"),
    ("game", "Level 3: gameplay and release-candidate validation"),
    ("intel", "Level 4: Intel GPU validation on Windows"),
    ("audio", "Historical audio and recording checks"),
)


def source_digest(root=ROOT):
    root = Path(root)
    paths = {root / name for name in build_release.CORE}
    paths.update(root / name for name in ("REGRESSION.md", "ReleaseManager.bat", "ReleaseManager.sh"))
    paths.update(root / "launcher" / name for name in build_release.LAUNCHER)
    paths.update((root / "tools" / name) for name in ("build_nvn.py", "s2r_paths.py", "run_regressions.py",
                                                        "release_manager.py"))
    for folder in (root / "runtime", root / "tools" / "nxshader", root / "tests"):
        if not folder.is_dir():
            raise FileNotFoundError("Required source folder is missing: " + str(folder))
        paths.update(p for p in folder.rglob("*") if p.is_file()
                     and "__pycache__" not in p.parts and "regress" not in p.parts
                     and p.suffix.lower() not in (".pyc", ".pyo"))
    digest = hashlib.sha256()
    tracked = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "runtime"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if tracked.returncode:
        raise RuntimeError("Could not list tracked runtime files: " + tracked.stderr.decode(errors="replace"))
    digest.update(tracked.stdout)
    digest.update(b"\0")
    for path in sorted(paths, key=lambda p: str(p.relative_to(root))):
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        digest.update(b"\0")
    return digest.hexdigest()


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def console_python():
    python = Path(sys.executable)
    if sys.platform == "win32" and python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    return python


def archive_name():
    return "SonicSuperstarsRecomp-Windows-x64.zip" if sys.platform == "win32" else "SonicSuperstarsRecomp-Linux-x64.tar.gz"


def save_candidate_state(candidate, digest, source, tested_at, compiler):
    state = Path(str(candidate) + ".checks.json")
    data = {"version": 1, "archive_sha256": digest, "source_sha256": source,
            "automated_checks_utc": tested_at, "compiler": compiler}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=state.parent,
                                         prefix=".candidate-", delete=False) as out:
            temporary = Path(out.name)
            json.dump(data, out, indent=2)
            out.write("\n")
        os.link(temporary, state)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return state


def load_candidate_state(folder):
    candidate = Path(folder).resolve() / archive_name()
    state = Path(str(candidate) + ".checks.json")
    with state.open(encoding="utf-8") as source:
        data = json.load(source)
    if not isinstance(data, dict) or data.get("version") != 1 or not all(
            isinstance(data.get(key), str) and data[key] for key in
            ("archive_sha256", "source_sha256", "automated_checks_utc")) or not isinstance(data.get("compiler"), str):
        raise ValueError("Invalid candidate check record.")
    if source_digest() != data["source_sha256"] or file_digest(candidate) != data["archive_sha256"]:
        raise ValueError("Candidate or project sources changed; rerun checks and build a new candidate.")
    return candidate, data


def default_python(windows):
    return str(ROOT / "python") if windows else shutil.which("python3") or ""


def default_clang_paths(windows):
    if windows:
        return str(ROOT / "clang"), str(ROOT / "clang" / "notices")
    return shutil.which("clang") or "", ""


def publish_local(candidate, destination, expected_digest, source_before, evidence, checks_time):
    candidate, destination = Path(candidate), Path(destination)
    if not checks_time:
        raise ValueError("Automated checks must pass before publishing.")
    if set(evidence) != {key for key, _ in MANUAL_CHECKS} or any(not value.strip() for value in evidence.values()):
        raise ValueError("Provide evidence for every manual check before publishing.")
    if source_digest() != source_before:
        raise ValueError("Project sources changed after testing. Run checks and rebuild the candidate.")
    if file_digest(candidate) != expected_digest:
        raise ValueError("The release candidate changed after it was built.")
    destination.mkdir(parents=True, exist_ok=True)
    published = destination / candidate.name
    report = destination / (candidate.name + ".validation.json")
    if published.exists() or report.exists():
        raise FileExistsError("The release or its validation report already exists in " + str(destination))
    data = {"archive": candidate.name, "archive_sha256": expected_digest, "source_sha256": source_before,
            "automated_checks_utc": checks_time,
            "published_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "manual_validation": evidence}
    created_report = False
    archive_tmp = report_tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination, prefix=".release-", delete=False) as out:
            archive_tmp = Path(out.name)
            with candidate.open("rb") as source:
                shutil.copyfileobj(source, out, length=1024 * 1024)
        if file_digest(archive_tmp) != expected_digest or source_digest() != source_before:
            raise ValueError("The candidate or project sources changed during publication.")
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=destination,
                                         prefix=".validation-", delete=False) as out:
            report_tmp = Path(out.name)
            json.dump(data, out, indent=2)
            out.write("\n")
        os.link(report_tmp, report)
        created_report = True
        os.link(archive_tmp, published)
    except (OSError, ValueError):
        if created_report:
            report.unlink()
        raise
    finally:
        if archive_tmp is not None and archive_tmp.exists():
            archive_tmp.unlink()
        if report_tmp is not None and report_tmp.exists():
            report_tmp.unlink()
    return published, report


class ReleaseManager(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sonic Superstars - Release Manager")
        self.geometry("1000x760")
        self.minsize(800, 600)
        self.events = queue.Queue()
        self.busy = False
        self.tested_source = self.tested_at = self.tested_cc = None
        self.candidate = self.candidate_hash = None
        self.status = tk.StringVar(value="Run automated checks to begin.")
        clang, notices = default_clang_paths(sys.platform == "win32")
        self.paths = {
            "python": tk.StringVar(value=default_python(sys.platform == "win32")),
            "toolchain": tk.StringVar(value=str(ROOT / "gcc")),
            "candidate": tk.StringVar(value=str(ROOT / "dist" / "release-candidates")),
            "publish": tk.StringVar(value=str(ROOT / "dist" / "releases")),
            "cc": tk.StringVar(value=build_release.switchrecomp.find_cc("gcc", sys.platform == "win32") or ""),
            "clang": tk.StringVar(value=clang),
            "notices": tk.StringVar(value=notices),
        }
        self.confirmed = {key: tk.BooleanVar() for key, _ in MANUAL_CHECKS}
        self.evidence = {key: tk.StringVar() for key, _ in MANUAL_CHECKS}
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)

    def build_ui(self):
        ttk.Label(self, text="Local release manager", font=("Arial", 16, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        ttk.Label(self, textvariable=self.status, wraplength=950).pack(anchor="w", padx=16, pady=(0, 6))
        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=16, pady=4)
        config, validation, log = (ttk.Frame(tabs, padding=12) for _ in range(3))
        tabs.add(config, text="Build configuration")
        tabs.add(validation, text="Manual validation")
        tabs.add(log, text="Output")
        windows = sys.platform == "win32"
        fields = [
            ("Portable Python" if windows else "System Python (PATH)", "python", False if windows else None),
            ("GCC toolchain", "toolchain", False),
            ("Candidate folder", "candidate", False), ("Published release folder", "publish", False),
            ("Build compiler (optional)", "cc", True),
        ]
        if windows:
            fields += [("Clang folder (Windows)", "clang", False), ("Clang notices (Windows)", "notices", False)]
        else:
            fields += [("System Clang (PATH)", "clang", None)]
        for label, key, file in fields:
            row = ttk.Frame(config)
            row.pack(fill="x", pady=5)
            ttk.Label(row, text=label, width=25).pack(side="left")
            ttk.Entry(row, textvariable=self.paths[key], state="readonly" if file is None else "normal").pack(side="left", fill="x", expand=True)
            if file is not None:
                ttk.Button(row, text="Browse...", command=lambda k=key, f=file: self.browse(k, f)).pack(side="left", padx=(8, 0))
        python_help = ("Portable Python is packaged for users and must include Tkinter; "
                       "it is separate from the Python running this manager.\n"
                       "On Windows, clear both Clang fields only if you want a GCC-only release." if windows else
                       "Linux releases use python3 and optionally clang from the target system's PATH. "
                       "Python must include Tkinter; Clang is not bundled.")
        ttk.Label(config, text="Builds are local only. Existing archives are never overwritten.\n"
                              "Each operating system must build and validate its own archive.\n"
                              + python_help,
                  justify="left", wraplength=850).pack(anchor="w", pady=15)
        ttk.Label(validation, text="After building the candidate, personally confirm each check and enter evidence "
                                   "(test machine, date, results or report location). Unavailable checks are not passes.",
                  wraplength=850, justify="left").pack(anchor="w", pady=(0, 10))
        for key, label in MANUAL_CHECKS:
            ttk.Checkbutton(validation, text=label, variable=self.confirmed[key]).pack(anchor="w", pady=(5, 0))
            ttk.Entry(validation, textvariable=self.evidence[key]).pack(fill="x", padx=(22, 0), pady=(2, 4))
        self.log = tk.Text(log, wrap="word", state="disabled", height=16)
        scroll = ttk.Scrollbar(log, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=16, pady=12)
        self.test_button = ttk.Button(buttons, text="1. Run automated checks", command=self.test)
        self.test_button.pack(side="left")
        self.build_button = ttk.Button(buttons, text="2. Build candidate", command=self.build)
        self.build_button.pack(side="left", padx=8)
        self.load_button = ttk.Button(buttons, text="Load candidate", command=self.load_candidate)
        self.load_button.pack(side="left", padx=(0, 8))
        self.publish_button = ttk.Button(buttons, text="3. Publish locally", command=self.publish)
        self.publish_button.pack(side="left")
        self.update_buttons()

    def browse(self, key, file):
        path = filedialog.askopenfilename(parent=self) if file else filedialog.askdirectory(parent=self)
        if path:
            if key == "python":
                try:
                    if sys.platform == "win32":
                        build_release.validate_python_distribution(path, True)
                    else:
                        build_release.validate_python_executable(path)
                except ValueError as exc:
                    messagebox.showerror("Invalid Python", str(exc), parent=self)
                    return
            self.paths[key].set(path)

    def append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def update_buttons(self):
        self.test_button.configure(state="disabled" if self.busy else "normal")
        self.build_button.configure(state="normal" if not self.busy and self.tested_source else "disabled")
        self.load_button.configure(state="disabled" if self.busy else "normal")
        self.publish_button.configure(state="normal" if not self.busy and self.candidate else "disabled")

    def start(self, action):
        self.busy = True
        self.update_buttons()
        threading.Thread(target=action, daemon=True).start()

    def command(self, args):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = subprocess.Popen([str(arg) for arg in args], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                   creationflags=flags)
        with process.stdout:
            for line in process.stdout:
                self.events.put(("log", line))
        code = process.wait()
        if code:
            raise RuntimeError("Command failed with exit code %d. See Output." % code)

    def test(self):
        self.tested_source = self.tested_at = self.tested_cc = None
        self.candidate = self.candidate_hash = None
        cc = self.paths["cc"].get().strip()
        self.status.set("Running automated host checks...")
        def work():
            try:
                before = source_digest()
                cmd = [console_python(), "-u", ROOT / "tools" / "run_regressions.py"]
                if cc:
                    cmd += ["--cc", cc]
                self.command(cmd)
                if source_digest() != before:
                    raise ValueError("Project sources changed while tests ran; rerun them.")
                self.events.put(("tested", (before, datetime.datetime.now(datetime.timezone.utc).isoformat(), cc)))
            except (OSError, ValueError, RuntimeError) as exc:
                self.events.put(("error", str(exc)))
        self.start(work)

    def candidate_folder(self, folder):
        try:
            candidate = Path(folder).resolve() / archive_name()
            state = Path(str(candidate) + ".checks.json")
            if not candidate.exists() and not state.exists():
                return folder
        except (OSError, ValueError) as exc:
            messagebox.showerror("Invalid candidate folder", str(exc), parent=self)
            return None
        if not messagebox.askyesno(
                "Candidate already exists",
                "This folder already contains a candidate or its check record. "
                "Create a new candidate subfolder? Existing files will not be changed.",
                parent=self):
            return None
        try:
            new_folder = tempfile.mkdtemp(prefix="candidate-", dir=str(candidate.parent))
        except OSError as exc:
            messagebox.showerror("Cannot create candidate folder", str(exc), parent=self)
            return None
        self.paths["candidate"].set(new_folder)
        return new_folder

    def build(self):
        values = {key: value.get().strip() for key, value in self.paths.items()}
        if values["candidate"]:
            folder = self.candidate_folder(values["candidate"])
            if folder is None:
                return
            values["candidate"] = folder
        expected = self.tested_source
        self.candidate = self.candidate_hash = None
        for key, _ in MANUAL_CHECKS:
            self.confirmed[key].set(False)
            self.evidence[key].set("")
        self.status.set("Building a local release candidate...")
        def work():
            try:
                if source_digest() != expected:
                    raise ValueError("Project sources changed after testing; rerun checks.")
                if values["cc"] != self.tested_cc:
                    raise ValueError("The build compiler changed after testing; rerun checks.")
                if not all(values[key] for key in ("python", "toolchain", "candidate")):
                    raise ValueError("Choose Python (with Tkinter), a GCC toolchain and a candidate folder.")
                if sys.platform == "win32":
                    build_release.validate_python_distribution(values["python"], True)
                else:
                    build_release.validate_python_executable(values["python"])
                cmd = [console_python(), "-u", ROOT / "launcher" / "build_release.py",
                       "--python-home", values["python"], "--toolchain", values["toolchain"],
                       "--output", values["candidate"]]
                options = [("cc", "--build-cc")]
                if sys.platform == "win32":
                    options += [("clang", "--clang-home"), ("notices", "--clang-notices")]
                for key, flag in options:
                    if values[key]:
                        cmd += [flag, values[key]]
                self.command(cmd)
                if source_digest() != expected:
                    raise ValueError("Project sources changed during the build; the candidate is not approved.")
                candidate = Path(values["candidate"]).resolve() / archive_name()
                digest = file_digest(candidate)
                save_candidate_state(candidate, digest, expected, self.tested_at, values["cc"])
                self.events.put(("built", (candidate, digest)))
            except (OSError, ValueError, RuntimeError) as exc:
                self.events.put(("error", str(exc)))
        self.start(work)

    def load_candidate(self):
        folder = self.paths["candidate"].get().strip()
        if not folder:
            messagebox.showerror("Folder required", "Choose a candidate folder.", parent=self)
            return
        self.tested_source = self.tested_at = self.tested_cc = None
        self.candidate = self.candidate_hash = None
        for key, _ in MANUAL_CHECKS:
            self.confirmed[key].set(False)
            self.evidence[key].set("")
        self.status.set("Checking the saved candidate...")
        def work():
            try:
                self.events.put(("loaded", load_candidate_state(folder)))
            except (OSError, ValueError, RuntimeError) as exc:
                self.events.put(("error", str(exc)))
        self.start(work)

    def publish(self):
        evidence = {key: self.evidence[key].get().strip() for key, _ in MANUAL_CHECKS if self.confirmed[key].get()}
        if len(evidence) != len(MANUAL_CHECKS) or any(not value for value in evidence.values()):
            messagebox.showerror("Validation required", "Confirm every manual check and enter evidence for each.", parent=self)
            return
        folder = self.paths["publish"].get().strip()
        if not folder:
            messagebox.showerror("Folder required", "Choose a published release folder.", parent=self)
            return
        candidate, candidate_hash, source, tested_at = self.candidate, self.candidate_hash, self.tested_source, self.tested_at
        self.status.set("Publishing the verified archive locally...")
        def work():
            try:
                self.events.put(("published", publish_local(candidate, folder, candidate_hash, source, evidence, tested_at)))
            except (OSError, ValueError, RuntimeError) as exc:
                self.events.put(("error", str(exc)))
        self.start(work)

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "log":
                    self.append(value)
                    continue
                self.busy = False
                if kind == "tested":
                    self.tested_source, self.tested_at, self.tested_cc = value
                    self.status.set("Automated host checks passed. Build a candidate; manual checks remain required.")
                elif kind == "built":
                    self.candidate, self.candidate_hash = value
                    self.status.set("Candidate ready: %s. Complete manual validation before publishing." % self.candidate)
                elif kind == "loaded":
                    self.candidate, data = value
                    self.candidate_hash = data["archive_sha256"]
                    self.tested_source = data["source_sha256"]
                    self.tested_at = data["automated_checks_utc"]
                    self.tested_cc = data["compiler"]
                    self.paths["cc"].set(self.tested_cc)
                    self.status.set("Candidate loaded: %s. Complete manual validation before publishing." % self.candidate)
                elif kind == "published":
                    self.status.set("Published locally: %s" % value[0])
                    self.append("Release: %s\nValidation report: %s\n" % value)
                    messagebox.showinfo("Local release published", "Release and validation report created:\n" + str(value[0]), parent=self)
                else:
                    self.status.set("Operation failed. See Output.")
                    self.append("ERROR: " + value + "\n")
                    messagebox.showerror("Release manager", value, parent=self)
                self.update_buttons()
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showwarning("Operation in progress", "Wait for the current operation to finish.", parent=self)
            return
        self.destroy()


if __name__ == "__main__":
    ReleaseManager().mainloop()
