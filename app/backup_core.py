import os
import json
import zipfile
import subprocess
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Dict

APP_NAME = "FastBackup"
DEFAULT_EXCLUDES = [
    "*/AppData/Local/Temp/*",
    "*/Cache/*",
    "*/.cache/*",
    "*/node_modules/*",
    "*/__pycache__/*",
    "*/.git/*",
    "*/$Recycle.Bin/*",
    "*/System Volume Information/*",
]

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[int, int, str], None]]  # current, total, message


@dataclass
class BackupProfile:
    name: str = "My Backup"
    sources: List[str] = field(default_factory=list)
    destination_dir: str = ""
    archive_format: str = "7z"  # 7z or zip
    compression_level: str = "fast"  # store, fast, normal, ultra
    excludes: List[str] = field(default_factory=lambda: DEFAULT_EXCLUDES.copy())
    incremental: bool = True
    use_seven_zip: bool = True
    seven_zip_path: str = ""


def get_config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def profiles_path() -> Path:
    return get_config_dir() / "profiles.json"


def load_profiles() -> Dict[str, BackupProfile]:
    p = profiles_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        out = {}
        for k, v in data.items():
            out[k] = BackupProfile(**{**BackupProfile().__dict__, **v})
        return out
    except Exception:
        return {}


def save_profiles(profiles: Dict[str, BackupProfile]) -> None:
    data = {k: asdict(v) for k, v in profiles.items()}
    profiles_path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def shutil_which(name: str) -> str:
    from shutil import which
    return which(name) or ""


def find_seven_zip() -> str:
    candidates = [
        os.environ.get("SEVEN_ZIP", ""),
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
        shutil_which("7z"),
        shutil_which("7z.exe"),
        shutil_which("7za"),
        shutil_which("7za.exe"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(Path(c))
    return ""


def _log(log: LogFn, msg: str) -> None:
    if log:
        log(msg)


def _progress(progress: ProgressFn, current: int, total: int, msg: str) -> None:
    if progress:
        progress(current, total, msg)


def normalize_sources(sources: List[str]) -> List[str]:
    out = []
    for s in sources:
        s = (s or "").strip().strip('"')
        if not s:
            continue
        p = Path(s)
        if p.exists():
            out.append(str(p))
    # de-duplicate while preserving order
    seen = set()
    uniq = []
    for s in out:
        k = os.path.normcase(os.path.normpath(s))
        if k not in seen:
            seen.add(k)
            uniq.append(s)
    return uniq


def timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def make_archive_path(dest_dir: str, name: str, fmt: str) -> Path:
    safe = "".join(c for c in name if c.isalnum() or c in ("-", "_", " ")).strip() or "Backup"
    safe = safe.replace(" ", "_")
    ext = ".7z" if fmt == "7z" else ".zip"
    return Path(dest_dir) / f"{safe}_{timestamp()}{ext}"


def seven_zip_level(level: str) -> str:
    return {
        "store": "0",
        "fast": "1",
        "normal": "5",
        "ultra": "9",
    }.get(level, "1")


def build_7z_excludes(excludes: List[str]) -> List[str]:
    args = []
    for ex in excludes:
        ex = (ex or "").strip()
        if not ex:
            continue
        ex = ex.replace("/", "\\")
        args.append(f"-xr!{ex}")
    return args


def parse_7z_percent(line: str) -> Optional[int]:
    # lines often like: " 34% 12 - file.txt" or " 34%"
    line = line.strip()
    if "%" in line:
        for token in line.replace("\r", " ").split():
            if token.endswith("%"):
                try:
                    v = int(token[:-1])
                    if 0 <= v <= 100:
                        return v
                except ValueError:
                    pass
    return None


def backup_with_7z(profile: BackupProfile, archive: Path, log: LogFn = None, progress: ProgressFn = None,
                   cancel_flag: Optional[Callable[[], bool]] = None) -> Path:
    exe = profile.seven_zip_path or find_seven_zip()
    if not exe or not Path(exe).exists():
        raise FileNotFoundError(
            "7-Zip (7z.exe) was not found. Install 7-Zip or switch format to ZIP (built-in)."
        )

    sources = normalize_sources(profile.sources)
    if not sources:
        raise ValueError("No valid source files/folders selected.")

    dest = Path(profile.destination_dir)
    dest.mkdir(parents=True, exist_ok=True)

    cmd = [
        exe,
        "a",
        str(archive),
        *sources,
        "-t" + ("7z" if profile.archive_format == "7z" else "zip"),
        "-mx=" + seven_zip_level(profile.compression_level),
        "-mmt=on",
        "-bsp1",
        "-bso1",
        "-y",
    ]
    cmd.extend(build_7z_excludes(profile.excludes))

    _log(log, f"Using 7-Zip: {exe}")
    _log(log, f"Archive: {archive}")
    _log(log, f"Sources: {len(sources)} item(s)")
    _log(log, "Starting backup...")

    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0  # SW_HIDE
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        startupinfo=startupinfo,
        creationflags=creationflags,
    )

    total_hint = 100
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            if cancel_flag and cancel_flag():
                proc.terminate()
                _log(log, "Backup cancelled by user.")
                raise RuntimeError("Backup cancelled.")
            line = line.rstrip()
            if not line:
                continue
            _log(log, line)
            pct = parse_7z_percent(line)
            if pct is not None:
                _progress(progress, pct, total_hint, f"Compressing... {pct}%")
        rc = proc.wait()
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    if rc != 0:
        raise RuntimeError(f"7-Zip exited with code {rc}. See log for details.")

    _progress(progress, 100, 100, "Backup complete.")
    _log(log, f"Done. Archive created: {archive}")
    return archive


def should_exclude(path: Path, root: Path, excludes: List[str]) -> bool:
    from fnmatch import fnmatch
    try:
        rel = path.relative_to(root).as_posix()
    except Exception:
        rel = path.name
    name = path.name.lower()
    rel_lower = rel.lower()
    for ex in excludes:
        exn = (ex or "").strip().lower().replace("\\", "/")
        if not exn:
            continue
        if fnmatch(rel_lower, exn) or fnmatch(name, exn) or fnmatch(rel_lower + ("/" if path.is_dir() else ""), exn):
            return True
        plain = exn.strip("*/")
        if plain and "/" not in plain and "*" not in plain:
            if plain in [p.lower() for p in path.parts]:
                return True
    return False


def iter_files(source: Path, excludes: List[str]):
    if source.is_file():
        yield source, source.name
        return
    root = source
    for dirpath, dirnames, filenames in os.walk(root):
        dpath = Path(dirpath)
        kept = []
        for d in dirnames:
            full = dpath / d
            if not should_exclude(full, root, excludes):
                kept.append(d)
        dirnames[:] = kept
        for fn in filenames:
            full = dpath / fn
            if should_exclude(full, root, excludes):
                continue
            arcname = str(Path(source.name) / full.relative_to(root))
            yield full, arcname


def backup_with_zip(profile: BackupProfile, archive: Path, log: LogFn = None, progress: ProgressFn = None,
                    cancel_flag: Optional[Callable[[], bool]] = None) -> Path:
    sources = normalize_sources(profile.sources)
    if not sources:
        raise ValueError("No valid source files/folders selected.")
    dest = Path(profile.destination_dir)
    dest.mkdir(parents=True, exist_ok=True)

    _log(log, "Scanning files...")
    files = []
    for s in sources:
        sp = Path(s)
        for full, arcname in iter_files(sp, profile.excludes):
            files.append((full, arcname))
    total = len(files)
    if total == 0:
        raise ValueError("No files found to back up (check sources/excludes).")

    level_map = {"store": 0, "fast": 1, "normal": 6, "ultra": 9}
    compresslevel = level_map.get(profile.compression_level, 1)
    compression = zipfile.ZIP_STORED if compresslevel == 0 else zipfile.ZIP_DEFLATED

    _log(log, f"Archive: {archive}")
    _log(log, f"Files to add: {total}")
    _log(log, f"Compression: {profile.compression_level} (built-in ZIP)")

    with zipfile.ZipFile(archive, "w", compression=compression, compresslevel=compresslevel, allowZip64=True) as zf:
        for i, (full, arcname) in enumerate(files, start=1):
            if cancel_flag and cancel_flag():
                _log(log, "Backup cancelled by user.")
                raise RuntimeError("Backup cancelled.")
            try:
                zf.write(full, arcname)
            except Exception as e:
                _log(log, f"WARNING: Skipped {full}: {e}")
            if i % 10 == 0 or i == total:
                pct = int(i * 100 / total)
                _progress(progress, i, total, f"Adding files... {i}/{total} ({pct}%)")
                if i % 200 == 0 or i == total:
                    _log(log, f"Added {i}/{total}: {arcname}")

    _progress(progress, total, total, "Backup complete.")
    _log(log, f"Done. Archive created: {archive}")
    return archive


def run_backup(profile: BackupProfile, log: LogFn = None, progress: ProgressFn = None,
               cancel_flag: Optional[Callable[[], bool]] = None) -> Path:
    sources = normalize_sources(profile.sources)
    if not sources:
        raise ValueError("No valid source files/folders selected.")
    if not profile.destination_dir:
        raise ValueError("Please choose a destination folder.")
    dest = Path(profile.destination_dir)
    if not dest.exists():
        dest.mkdir(parents=True, exist_ok=True)

    archive = make_archive_path(profile.destination_dir, profile.name, profile.archive_format)
    n = 1
    base = archive
    while archive.exists():
        archive = base.with_name(base.stem + f"_{n}" + base.suffix)
        n += 1

    fmt = profile.archive_format.lower()
    use_7z = profile.use_seven_zip or fmt == "7z"
    seven = profile.seven_zip_path or find_seven_zip()

    if fmt == "7z":
        profile.seven_zip_path = seven
        return backup_with_7z(profile, archive, log, progress, cancel_flag)

    # fmt == zip
    if use_7z and seven:
        profile.seven_zip_path = seven
        return backup_with_7z(profile, archive, log, progress, cancel_flag)

    _log(log, "7-Zip not found/disabled; using built-in ZIP (slower for large backups).")
    return backup_with_zip(profile, archive, log, progress, cancel_flag)
