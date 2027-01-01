"""Safe comic/image archive extraction (.cbz/.zip, .cbr/.rar, .cb7/.7z, .cbt/.tar*)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from dataset_core.models import ArchiveExtractResult
from dataset_core.paths import (
    DatasetPrepError,
    ensure_output_dir,
    is_hidden_name,
    is_image_ext,
    require_existing_file,
    sanitize_stem,
    sha256_file,
    unique_dest_path,
    validate_archive_member_path,
)

_DEFAULT_MAX_FILES = 5000
_DEFAULT_MAX_SINGLE_BYTES = 200 * 1024 * 1024
_DEFAULT_MAX_TOTAL_BYTES = 4 * 1024 * 1024 * 1024


def _detect_format(path: Path) -> str:
    lower = path.name.lower()
    if lower.endswith((".cbz", ".zip")):
        return "zip"
    if lower.endswith((".cbr", ".rar")):
        return "rar"
    if lower.endswith((".cb7", ".7z")):
        return "7z"
    if lower.endswith(
        (".cbt", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")
    ):
        return "tar"
    raise DatasetPrepError(f"Unsupported archive format: {path.name}")


def _check_size_budget(
    count: int, total: int, max_files: int, max_total_bytes: int
) -> None:
    if count > max_files:
        raise DatasetPrepError(
            f"Archive contains too many image entries ({count} > {max_files})"
        )
    if total > max_total_bytes:
        raise DatasetPrepError(
            f"Archive exceeds uncompressed byte budget ({total} > {max_total_bytes})"
        )


def _list_7z_members(binary: str, archive: Path) -> list[tuple[PurePosixPath, int]]:
    proc = subprocess.run(
        [binary, "l", "-slt", "-ba", "--", str(archive)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        raise DatasetPrepError(
            f"7z listing failed for {archive.name}: {proc.stderr.strip() or proc.returncode}"
        )
    members: list[tuple[PurePosixPath, int]] = []
    current_path: str | None = None
    current_size = 0
    current_is_dir = False
    for line in proc.stdout.splitlines() + [""]:
        if not line.strip():
            if current_path and not current_is_dir:
                members.append(
                    (validate_archive_member_path(current_path), current_size)
                )
            current_path = None
            current_size = 0
            current_is_dir = False
            continue
        if line.startswith("Path = "):
            current_path = line[7:]
        elif line.startswith("Size = "):
            raw = line[7:].strip()
            current_size = int(raw) if raw.isdigit() else 0
        elif line.startswith("Folder = "):
            current_is_dir = line[9:].strip() == "+"
        elif line.startswith("Symbolic Link = ") and line[16:].strip():
            raise DatasetPrepError(f"Archive contains symlink member: {current_path}")
    return members


def _inspect_zip(
    archive: Path, max_files: int, max_single_bytes: int, max_total_bytes: int
) -> tuple[list[tuple[zipfile.ZipInfo, PurePosixPath]], int, int]:
    selected: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    skipped_non_image = 0
    total_bytes = 0
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_path = validate_archive_member_path(info.filename)
            # Refuse Unix symlinks embedded inside ZIP archives.
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise DatasetPrepError(
                    f"Archive contains symlink member: {info.filename!r}"
                )
            if is_hidden_name(member_path.name) or not is_image_ext(
                Path(member_path.name)
            ):
                skipped_non_image += 1
                continue
            if info.file_size > max_single_bytes:
                raise DatasetPrepError(
                    f"Archive member exceeds size cap: {info.filename!r} ({info.file_size} bytes)"
                )
            total_bytes += info.file_size
            selected.append((info, member_path))
            _check_size_budget(len(selected), total_bytes, max_files, max_total_bytes)
    return selected, skipped_non_image, total_bytes


def _inspect_tar(
    archive: Path, max_files: int, max_single_bytes: int, max_total_bytes: int
) -> tuple[list[tuple[tarfile.TarInfo, PurePosixPath]], int, int]:
    selected: list[tuple[tarfile.TarInfo, PurePosixPath]] = []
    skipped_non_image = 0
    total_bytes = 0
    with tarfile.open(archive, "r:*") as tf:
        for info in tf.getmembers():
            if info.isdir():
                continue
            member_path = validate_archive_member_path(info.name)
            if info.issym() or info.islnk():
                raise DatasetPrepError(f"Archive contains link member: {info.name!r}")
            if not info.isfile():
                skipped_non_image += 1
                continue
            if is_hidden_name(member_path.name) or not is_image_ext(
                Path(member_path.name)
            ):
                skipped_non_image += 1
                continue
            if info.size > max_single_bytes:
                raise DatasetPrepError(
                    f"Archive member exceeds size cap: {info.name!r} ({info.size} bytes)"
                )
            total_bytes += info.size
            selected.append((info, member_path))
            _check_size_budget(len(selected), total_bytes, max_files, max_total_bytes)
    return selected, skipped_non_image, total_bytes


def _move_or_copy_no_clobber(src: Path, dst: Path) -> None:
    if dst.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing file: {dst}")
    if src.stat().st_dev == dst.parent.stat().st_dev:
        os.replace(src, dst)
        return
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{dst.stem}.", suffix=dst.suffix, dir=dst.parent
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src, tmp_path)
        os.chmod(tmp_path, 0o644)
        os.link(tmp_path, dst)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def extract_comic_archive(
    archive_path: str | Path,
    output_dir: str | Path,
    *,
    dry_run: bool = True,
    flatten: bool = True,
    dedupe: bool = True,
    prefix: str | None = None,
    max_files: int = _DEFAULT_MAX_FILES,
    max_single_bytes: int = _DEFAULT_MAX_SINGLE_BYTES,
    max_total_bytes: int = _DEFAULT_MAX_TOTAL_BYTES,
) -> ArchiveExtractResult:
    """Safely extract images only from .cbz/.zip, .cbr/.rar, .cb7/.7z, or .cbt/.tar*."""
    archive = require_existing_file(archive_path, label="archive")
    out_dir = ensure_output_dir(output_dir, create=not dry_run)
    fmt = _detect_format(archive)
    archive_prefix = sanitize_stem(prefix or archive.stem)

    zip_items: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
    tar_items: list[tuple[tarfile.TarInfo, PurePosixPath]] = []

    if fmt == "zip":
        zip_items, skipped_non_image, total_bytes = _inspect_zip(
            archive, max_files, max_single_bytes, max_total_bytes
        )
        if dry_run:
            return ArchiveExtractResult(
                dry_run=True,
                archive=str(archive),
                output_dir=str(out_dir),
                format=fmt,
                extracted=0,
                skipped_non_image=skipped_non_image,
                skipped_duplicates=0,
                total_bytes=total_bytes,
                files=[str(m) for _, m in zip_items],
            )
    elif fmt == "tar":
        tar_items, skipped_non_image, total_bytes = _inspect_tar(
            archive, max_files, max_single_bytes, max_total_bytes
        )
        if dry_run:
            return ArchiveExtractResult(
                dry_run=True,
                archive=str(archive),
                output_dir=str(out_dir),
                format=fmt,
                extracted=0,
                skipped_non_image=skipped_non_image,
                skipped_duplicates=0,
                total_bytes=total_bytes,
                files=[str(m) for _, m in tar_items],
            )
    else:
        seven_z = shutil.which("7z")
        unrar = shutil.which("unrar") if fmt == "rar" else None
        if fmt == "7z" and not seven_z:
            raise DatasetPrepError("Required binary not found on PATH: 7z")
        if fmt == "rar" and not unrar and not seven_z:
            raise DatasetPrepError("Required binary not found on PATH: unrar or 7z")

        members: list[tuple[PurePosixPath, int]] = []
        skipped_non_image = 0
        total_bytes = 0
        if seven_z:
            raw_members = _list_7z_members(seven_z, archive)
            for member_path, size in raw_members:
                if is_hidden_name(member_path.name) or not is_image_ext(
                    Path(member_path.name)
                ):
                    skipped_non_image += 1
                    continue
                if size > max_single_bytes:
                    raise DatasetPrepError(
                        f"Archive member exceeds size cap: {member_path} ({size} bytes)"
                    )
                total_bytes += size
                members.append((member_path, size))
                _check_size_budget(
                    len(members), total_bytes, max_files, max_total_bytes
                )
        elif unrar:
            proc = subprocess.run(
                [unrar, "lb", "--", str(archive)],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            if proc.returncode != 0:
                raise DatasetPrepError(
                    f"unrar listing failed for {archive.name}: {proc.stderr.strip() or proc.returncode}"
                )
            for line in proc.stdout.splitlines():
                if not line.strip():
                    continue
                member_path = validate_archive_member_path(line)
                if is_hidden_name(member_path.name) or not is_image_ext(
                    Path(member_path.name)
                ):
                    skipped_non_image += 1
                    continue
                members.append((member_path, 0))
            _check_size_budget(len(members), total_bytes, max_files, max_total_bytes)

        if dry_run:
            return ArchiveExtractResult(
                dry_run=True,
                archive=str(archive),
                output_dir=str(out_dir),
                format=fmt,
                extracted=0,
                skipped_non_image=skipped_non_image,
                skipped_duplicates=0,
                total_bytes=total_bytes,
                files=[str(m) for m, _ in members],
            )

    known_hashes: set[str] = set()
    if dedupe and out_dir.exists():
        for existing in out_dir.iterdir():
            if (
                existing.is_file()
                and not existing.is_symlink()
                and is_image_ext(existing)
            ):
                known_hashes.add(sha256_file(existing))

    extracted_files: list[str] = []
    skipped_duplicates = 0
    reserved: set[Path] = set()

    with tempfile.TemporaryDirectory(prefix="podling_archive_") as tmp:
        stage_root = Path(tmp)
        staged_images: list[tuple[Path, PurePosixPath]] = []

        if fmt == "zip":
            with zipfile.ZipFile(archive, "r") as zf:
                for info, member_path in zip_items:
                    dest_stage = stage_root / Path(*member_path.parts)
                    dest_stage.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_stream, dest_stage.open("wb") as out:
                        shutil.copyfileobj(src_stream, out)
                    staged_images.append((dest_stage, member_path))
        elif fmt == "tar":
            with tarfile.open(archive, "r:*") as tf:
                for info, member_path in tar_items:
                    stream = tf.extractfile(info)
                    if stream is None:
                        continue
                    dest_stage = stage_root / Path(*member_path.parts)
                    dest_stage.parent.mkdir(parents=True, exist_ok=True)
                    with stream, dest_stage.open("wb") as out:
                        shutil.copyfileobj(stream, out)
                    staged_images.append((dest_stage, member_path))
        else:
            seven_z = shutil.which("7z")
            unrar = shutil.which("unrar") if fmt == "rar" else None
            if fmt == "rar" and unrar:
                cmd = [unrar, "x", "-y", "-o-", "--", str(archive), f"{stage_root}/"]
            else:
                assert seven_z is not None
                cmd = [seven_z, "x", "-y", f"-o{stage_root}", "--", str(archive)]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
            if proc.returncode != 0:
                raise DatasetPrepError(
                    f"Archive extraction failed for {archive.name}: {proc.stderr.strip() or proc.returncode}"
                )
            running_bytes = 0
            for candidate in sorted(stage_root.rglob("*")):
                if candidate.is_symlink():
                    raise DatasetPrepError(
                        f"Extracted archive contains symlink: {candidate.name}"
                    )
                if not candidate.is_file():
                    continue
                rel = PurePosixPath(*candidate.relative_to(stage_root).parts)
                if is_hidden_name(rel.name) or not is_image_ext(Path(rel.name)):
                    continue
                size = candidate.stat().st_size
                if size > max_single_bytes:
                    raise DatasetPrepError(
                        f"Extracted member exceeds size cap: {rel} ({size} bytes)"
                    )
                running_bytes += size
                staged_images.append((candidate, rel))
                _check_size_budget(
                    len(staged_images), running_bytes, max_files, max_total_bytes
                )
            total_bytes = running_bytes

        for staged, member_path in staged_images:
            if dedupe:
                digest = sha256_file(staged)
                if digest in known_hashes:
                    skipped_duplicates += 1
                    continue
                known_hashes.add(digest)

            if flatten:
                parent_slug = (
                    "__".join(sanitize_stem(p) for p in member_path.parts[:-1])
                    if len(member_path.parts) > 1
                    else ""
                )
                name_parts = [archive_prefix]
                if parent_slug:
                    name_parts.append(parent_slug)
                name_parts.append(member_path.name)
                dest = unique_dest_path(out_dir, "__".join(name_parts), reserved)
            else:
                target_parent = out_dir / Path(*member_path.parts[:-1])
                target_parent.mkdir(parents=True, exist_ok=True)
                dest = unique_dest_path(target_parent, member_path.name, reserved)

            _move_or_copy_no_clobber(staged, dest)
            extracted_files.append(str(dest))

    return ArchiveExtractResult(
        dry_run=False,
        archive=str(archive),
        output_dir=str(out_dir),
        format=fmt,
        extracted=len(extracted_files),
        skipped_non_image=skipped_non_image,
        skipped_duplicates=skipped_duplicates,
        total_bytes=total_bytes,
        files=extracted_files,
    )
