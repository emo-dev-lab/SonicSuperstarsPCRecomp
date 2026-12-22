#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Prepare Vulkan shader translations from the player's installed Unity assets."""

import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
for vendor in (HERE / "vendor", ROOT / ".shaderdeps"):
    if vendor.is_dir():
        sys.path.insert(0, str(vendor))
        break

import nxs_cache
import nxs_front
import nxs_live
import nxshader

SWITCH_PLATFORM = 19
CONTROL_MAGIC = b"\x34\x12\x76\x98"
CODE_MAGIC = (b"\x78\x56\x34\x12", b"\x79\x56\x34\x12")
CONTROL_SIZE = 0x880
MAX_CODE_SIZE = 1 << 24
MAX_WORKERS = 4
_worker = None


class PreparationCancelled(Exception):
    pass


def check_cancel(path):
    if path and Path(path).exists():
        raise PreparationCancelled()


def program_code(data):
    """Read the binary code from a Unity 2021 shader subprogram."""
    position = 0

    def integer():
        nonlocal position
        if position + 4 > len(data):
            raise ValueError("Shader program header is truncated")
        value = struct.unpack_from("<i", data, position)[0]
        position += 4
        return value

    def keywords():
        nonlocal position
        count = integer()
        if not 0 <= count <= len(data) // 4:
            raise ValueError("Invalid shader keyword count")
        for _ in range(count):
            length = integer()
            if length < 0 or position + length > len(data):
                raise ValueError("Shader keyword exceeds its entry")
            position = (position + length + 3) & ~3

    version = integer()
    integer()
    position += 12
    if version >= 201608170:
        position += 4
    keywords()
    if 201806140 <= version < 202012090:
        keywords()
    length = integer()
    if length < 0 or position + length > len(data):
        raise ValueError("Shader program exceeds its entry")
    return data[position:position + length]


def shader_records(data):
    offset = 0
    while True:
        offset = data.find(CONTROL_MAGIC, offset)
        if offset < 0:
            return
        start = offset
        offset += 4
        if start + CONTROL_SIZE > len(data):
            continue
        ctl = data[start:start + CONTROL_SIZE]
        own = struct.unpack_from("<I", ctl, 0x20)[0]
        size = struct.unpack_from("<I", ctl, 0x704)[0]
        end = start + CONTROL_SIZE + size
        if own != CONTROL_SIZE or not 0 < size < MAX_CODE_SIZE or end > len(data):
            continue
        code = data[start + CONTROL_SIZE:end]
        if code[:4] not in CODE_MAGIC:
            continue
        stage = nxs_live.stage_of(ctl, code)
        if not stage:
            continue
        key = hashlib.sha256(ctl + code).digest()[:8].hex()
        yield key, stage, ctl, code
        offset = end


def shader_programs(shader):
    from UnityPy.helpers import CompressionHelper

    blob = bytes(shader.compressedBlob or ())
    tables = (shader.platforms or (), shader.offsets or (), shader.compressedLengths or (),
              shader.decompressedLengths or ())
    if len({len(table) for table in tables}) != 1:
        raise ValueError("Shader platform tables have different lengths")
    for platform, offsets, compressed, decompressed in zip(
            *tables):
        if platform != SWITCH_PLATFORM:
            continue
        if not (len(offsets) == len(compressed) == len(decompressed)):
            raise ValueError("Shader segment tables have different lengths")
        segments = []
        for offset, size, expanded in zip(offsets, compressed, decompressed):
            if offset < 0 or size < 0 or expanded < 0 or offset + size > len(blob):
                raise ValueError("Shader segment is outside the compressed blob")
            segments.append(CompressionHelper.decompress_lz4(blob[offset:offset + size], expanded))
        if not segments:
            continue
        table = segments[0]
        if len(table) < 4:
            raise ValueError("Shader program table is truncated")
        count = struct.unpack_from("<I", table)[0]
        if count > (len(table) - 4) // 12:
            raise ValueError("Shader program table is truncated")
        for index in range(count):
            offset, size, segment = struct.unpack_from("<III", table, 4 + index * 12)
            if not size:
                continue
            if segment >= len(segments) or offset + size > len(segments[segment]):
                yield None, "Shader program is outside its segment"
                continue
            entry = segments[segment][offset:offset + size]
            if len(entry) < 8:
                yield None, "Shader program header is truncated"
                continue
            if struct.unpack_from("<i", entry, 4)[0] not in range(26, 31):
                continue
            try:
                yield program_code(entry), None
            except (ValueError, IndexError, UnicodeError, struct.error) as exc:
                yield None, str(exc)


def compute_programs(shader):
    for variant in shader.variants or (shader,):
        for kernel in variant.kernels or ():
            if hasattr(kernel, "code"):
                yield bytes(kernel.code)
            else:
                for program in kernel.uniqueVariants or ():
                    yield bytes(program.code)
                for _, program in kernel.variantMap or ():
                    yield bytes(program.code)


class Corpus:
    def __init__(self, database):
        self.db = database
        self.facts_raw, self.facts, self.source = {}, {}, {}

    def record(self, key):
        row = self.db.execute("SELECT stage, control, code FROM shaders WHERE key = ?", (key,)).fetchone()
        if row is None:
            raise ValueError("Discovered shader record is missing: " + key)
        stage, control, code = row
        return stage + "_offline.bin", bytes(0x38) + code + control


def asset_files(data):
    files = set(data.rglob("*.bundle"))
    files.update(data.glob("*.assets"))
    files.update(path for path in data.glob("level*") if path.is_file() and path.name[5:].isdigit())
    manager = data / "globalgamemanagers"
    if manager.is_file():
        files.add(manager)
    return sorted(files)


def translate_batch(builder, keys, tmp):
    with tempfile.TemporaryDirectory(prefix="batch-", dir=tmp) as batch:
        builder.w = batch
        result = builder.make(keys)
    notes = dict(builder.notes)
    builder.notes.clear()
    return result, notes


def init_worker(database, cache_dir, tmp, dotnet):
    global _worker
    db = sqlite3.connect(database)
    cache = nxs_cache.Cache(cache_dir)
    translator = nxs_front.Translator(str(HERE / "xlate_bin"), dotnet)
    builder = nxshader.Builder(Corpus(db), cache, translator, tmp, validate=False,
                               require_int_analysis=True)
    _worker = (db, builder, tmp)


def worker_batch(keys):
    _, builder, tmp = _worker
    return translate_batch(builder, keys, tmp)


def translate_batches(builder, keys, tmp, database, cache_dir, jobs, cancel_file):
    batches = iter(keys[start:start + 48] for start in range(0, len(keys), 48))
    if jobs == 1:
        for part in batches:
            check_cancel(cancel_file)
            yield part, translate_batch(builder, part, tmp)
        return
    with ProcessPoolExecutor(max_workers=jobs, initializer=init_worker,
                             initargs=(str(database), str(cache_dir), tmp, builder.xl.dotnet)) as pool:
        pending = {}
        exhausted = False
        while pending or not exhausted:
            check_cancel(cancel_file)
            while len(pending) < jobs and not exhausted:
                try:
                    part = next(batches)
                except StopIteration:
                    exhausted = True
                    break
                pending[pool.submit(worker_batch, part)] = part
            if not pending:
                break
            finished, _ = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
            for future in finished:
                part = pending.pop(future)
                yield part, future.result()


def precompile(game, cancel_file=None, jobs=None):
    check_cancel(cancel_file)
    import UnityPy

    if jobs is None:
        jobs = min(MAX_WORKERS, os.cpu_count() or 1)
    if jobs < 1:
        raise ValueError("Shader preparation requires at least one CPU core thread.")
    jobs = min(MAX_WORKERS, jobs)
    game = Path(game).resolve()
    data = game / "Sonic Superstars_data" / "romfs" / "Data"
    files = asset_files(data)
    if not files:
        raise ValueError("No Unity asset files were found in the installed game.")
    optimizer = nxshader.vk_tool("spirv-opt")
    if not optimizer:
        raise ValueError("SPIR-V Tools (spirv-opt) is required for shader preparation.")
    try:
        result = subprocess.run([optimizer, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, errors="replace", timeout=15,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Cannot run SPIR-V Tools (spirv-opt): " + str(exc)) from exc
    if result.returncode:
        raise RuntimeError("SPIR-V Tools (spirv-opt) failed: " + result.stderr.strip())
    translator = nxs_front.Translator(str(HERE / "xlate_bin"), nxs_live.default_dotnet())
    cache_dir = game / "Sonic Superstars_nvn" / "cache"
    with tempfile.TemporaryDirectory(prefix="sonic-shaders-") as tmp:
        database = Path(tmp) / "shaders.sqlite"
        with closing(sqlite3.connect(str(database))) as db:
            db.execute("CREATE TABLE shaders (key TEXT PRIMARY KEY, stage TEXT NOT NULL, "
                       "control BLOB NOT NULL, code BLOB NOT NULL)")
            seen = set()
            errors = 0
            for index, path in enumerate(files, 1):
                check_cancel(cancel_file)
                environment = UnityPy.load(str(path))
                for obj in environment.objects:
                    check_cancel(cancel_file)
                    if obj.type.name == "Shader":
                        programs = shader_programs(obj.read())
                    elif obj.type.name == "ComputeShader":
                        programs = ((code, None) for code in compute_programs(obj.read()))
                    else:
                        continue
                    for code, error in programs:
                        if code is None:
                            errors += 1
                            print("Shader entry could not be decoded in %s: %s" %
                                  (path.name, error or "invalid entry"), flush=True)
                            continue
                        for key, stage, control, program in shader_records(code):
                            if key not in seen:
                                seen.add(key)
                                db.execute("INSERT INTO shaders VALUES (?, ?, ?, ?)",
                                           (key, stage, control, program))
                db.commit()
                print("Scanning shader assets: %d/%d" % (index, len(files)), flush=True)
            if not seen:
                raise ValueError("No supported Switch shader records were found in the game assets.")
            cache = nxs_cache.Cache(str(cache_dir))
            builder = nxshader.Builder(Corpus(db), cache, translator, tmp, validate=False,
                                       require_int_analysis=True)
            os.makedirs(cache_dir / "vk", exist_ok=True)
            cached = nxs_live.cached_shader_keys(cache, builder.chain)
            cache.set_chain(builder.chain)
            keys = sorted(seen - cached)
            jobs = min(jobs, max(1, (len(keys) + 47) // 48))
            completed = len(seen) - len(keys)
            print("Precompiling shaders: %d/%d" % (completed, len(seen)), flush=True)
            if keys:
                print("Shader preparation: up to %d parallel workers" % jobs, flush=True)
            for part, (result, notes) in translate_batches(builder, keys, tmp, database, cache_dir,
                                                            jobs, cancel_file):
                for note, count in notes.items():
                    errors += count
                    print("%s: %d" % (note, count), flush=True)
                for key in part:
                    item = result.get(key)
                    if not item or item.get("status") != "ok":
                        errors += 1
                        print("Shader %s could not be translated: %s" %
                              (key, item.get("error", item.get("status")) if item else "no result"), flush=True)
                completed += len(part)
                print("Precompiling shaders: %d/%d" % (completed, len(seen)), flush=True)
            check_cancel(cancel_file)
            if errors:
                raise RuntimeError("Shader preparation was incomplete (%d errors). Remaining shaders will be "
                                   "translated during gameplay." % errors)
            print("Prepared %d Vulkan shader stages. GPU pipelines may still compile during gameplay." % len(seen),
                  flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, help="Installed game directory")
    parser.add_argument("--cancel-file", help=argparse.SUPPRESS)
    parser.add_argument("--jobs", type=int, help="CPU core threads to use (maximum 4)")
    args = parser.parse_args(argv)
    try:
        precompile(args.game, args.cancel_file, args.jobs)
    except PreparationCancelled:
        print("Shader preparation cancelled. Existing shader cache entries were preserved.", flush=True)
        return 130
    except (ImportError, OSError, ValueError, RuntimeError, sqlite3.Error, struct.error) as exc:
        print("Shader preparation failed: " + str(exc), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
