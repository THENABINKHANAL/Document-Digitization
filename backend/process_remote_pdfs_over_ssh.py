import argparse
import math
import os
import shlex
import shutil
import subprocess
import tempfile
import uuid
from collections import defaultdict
from pathlib import Path, PurePosixPath

SUMMARY_PATH = Path(__file__).resolve().parent / "processed.md"


def parse_args():
    default_identity_file = Path.home() / ".ssh" / "id_ed25519"
    parser = argparse.ArgumentParser(
        description=(
            "Fetch remote PDFs over SSH in small batches, process them locally with "
            "process_pdf_to_html.py, upload the generated HTML back to the remote "
            "folder, and clean local batch data before the next batch."
        )
    )
    parser.add_argument("ssh_target", help="SSH target, for example user@remote-host")
    parser.add_argument("remote_pdf_root", help="Remote root folder to scan recursively for PDFs")
    parser.add_argument(
        "--local-work-root",
        default=None,
        help="Local working directory for temporary PDF and HTML batches. Defaults to a temp dir.",
    )
    parser.add_argument("--dpi", type=int, default=300, help="DPI to pass to process_pdf_to_html.py")
    parser.add_argument(
        "--save-to-db",
        action="store_true",
        help="Pass --save-to-db through to process_pdf_to_html.py",
    )
    parser.add_argument(
        "--max-pdfs-per-batch",
        type=int,
        default=25,
        help=(
            "Maximum PDFs to keep locally in one batch. A remote subfolder is downloaded "
            "in one shot unless it exceeds this count, in which case it is split."
        ),
    )
    parser.add_argument(
        "--ssh-port",
        type=int,
        default=None,
        help="Optional SSH port for both ssh and scp",
    )
    parser.add_argument(
        "--python-executable",
        default="python",
        help="Python executable to use for the local process_pdf_to_html.py calls",
    )
    parser.add_argument(
        "--identity-file",
        default=str(default_identity_file) if default_identity_file.exists() else None,
        help="Optional SSH private key file to pass to ssh/scp",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the batches that would run without downloading, processing, or uploading files",
    )
    parser.add_argument(
        "--no-ssh-session-reuse",
        action="store_true",
        help="Disable SSH connection reuse and fall back to separate ssh/scp authentications",
    )
    return parser.parse_args()


def shell_quote_posix(value: str) -> str:
    return shlex.quote(value)


def scp_remote_arg(ssh_target: str, remote_path: PurePosixPath) -> str:
    return f"{ssh_target}:{remote_path.as_posix()}"


def run_command(command: list[str], cwd: Path | None = None, capture_output: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=cwd,
        check=True,
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
        capture_output=capture_output,
    )


def parse_metric_from_stdout(stdout: str, metric_name: str) -> int:
    prefix = f"{metric_name}:"
    for line in stdout.splitlines():
        if line.startswith(prefix):
            return int(line.split(":", 1)[1].strip())
    raise ValueError(f"Could not find metric '{metric_name}' in process output")


def build_summary_markdown(
    ssh_target: str,
    remote_pdf_root: str,
    dpi: int,
    save_to_db: bool,
    total_pdfs_found: int,
    total_pdfs_processed: int,
    total_pdfs_skipped: int,
    total_pdfs_failed: int,
    total_pages_in_all_pdfs: int,
    total_pages_in_skipped_pdfs: int,
    total_pages_processed: int,
    skipped_pdfs_with_unknown_page_count: int,
    completed_batches: list[dict],
    file_entries: list[dict],
) -> str:
    lines = [
        "# Processed PDFs",
        "",
        f"- SSH target: `{ssh_target}`",
        f"- Remote root: `{remote_pdf_root}`",
        f"- DPI: {dpi}",
        f"- Save to DB: {save_to_db}",
        f"- Remote PDFs found: {total_pdfs_found}",
        f"- PDFs processed and uploaded: {total_pdfs_processed}",
        f"- PDFs skipped because HTML already exists: {total_pdfs_skipped}",
        f"- PDFs failed during processing: {total_pdfs_failed}",
        f"- Total pages in all PDFs: {total_pages_in_all_pdfs}",
        f"- Total pages in skipped PDFs: {total_pages_in_skipped_pdfs}",
        f"- Pages processed: {total_pages_processed}",
        f"- Skipped PDFs with unknown page count: {skipped_pdfs_with_unknown_page_count}",
        f"- Batches completed: {len(completed_batches)}",
        "",
    ]

    if completed_batches:
        lines.append("## Batches")
        lines.append("")
        for batch in completed_batches:
            lines.append(
                f"- Batch {batch['batch_index']}: `{batch['remote_folder']}` | "
                f"pdfs={batch['pdf_count']} | pages={batch['page_count']}"
            )
        lines.append("")

    if file_entries:
        lines.append("## PDF Status")
        lines.append("")
        for entry in file_entries:
            page_text = (
                f" | pages={entry['page_count']}"
                if entry["page_count"] is not None
                else " | pages=unknown"
            )
            error_text = f" | error={entry['error']}" if entry.get("error") else ""
            lines.append(
                f"- `{entry['remote_pdf_path']}` | status={entry['status']}{page_text}{error_text}"
            )
        lines.append("")

    return "\n".join(lines)


def write_summary_markdown(
    ssh_target: str,
    remote_pdf_root: str,
    dpi: int,
    save_to_db: bool,
    total_pdfs_found: int,
    total_pdfs_processed: int,
    total_pdfs_skipped: int,
    total_pdfs_failed: int,
    total_pages_in_all_pdfs: int,
    total_pages_in_skipped_pdfs: int,
    total_pages_processed: int,
    skipped_pdfs_with_unknown_page_count: int,
    completed_batches: list[dict],
    file_entries: list[dict],
):
    summary_markdown = build_summary_markdown(
        ssh_target=ssh_target,
        remote_pdf_root=remote_pdf_root,
        dpi=dpi,
        save_to_db=save_to_db,
        total_pdfs_found=total_pdfs_found,
        total_pdfs_processed=total_pdfs_processed,
        total_pdfs_skipped=total_pdfs_skipped,
        total_pdfs_failed=total_pdfs_failed,
        total_pages_in_all_pdfs=total_pages_in_all_pdfs,
        total_pages_in_skipped_pdfs=total_pages_in_skipped_pdfs,
        total_pages_processed=total_pages_processed,
        skipped_pdfs_with_unknown_page_count=skipped_pdfs_with_unknown_page_count,
        completed_batches=completed_batches,
        file_entries=file_entries,
    )
    SUMMARY_PATH.write_text(summary_markdown, encoding="utf-8")


def build_ssh_base_command(
    ssh_port: int | None,
    control_path: Path | None = None,
    identity_file: Path | None = None,
) -> list[str]:
    command = ["ssh"]
    if ssh_port is not None:
        command.extend(["-p", str(ssh_port)])
    if identity_file is not None:
        command.extend(["-i", str(identity_file), "-o", "IdentitiesOnly=yes"])
    if control_path is not None:
        command.extend(
            [
                "-o",
                "ControlMaster=auto",
                "-o",
                "ControlPersist=10m",
                "-o",
                f"ControlPath={control_path}",
            ]
        )
    return command


def build_scp_base_command(
    ssh_port: int | None,
    control_path: Path | None = None,
    identity_file: Path | None = None,
) -> list[str]:
    command = ["scp"]
    if ssh_port is not None:
        command.extend(["-P", str(ssh_port)])
    if identity_file is not None:
        command.extend(["-i", str(identity_file), "-o", "IdentitiesOnly=yes"])
    if control_path is not None:
        command.extend(
            [
                "-o",
                "ControlMaster=auto",
                "-o",
                "ControlPersist=10m",
                "-o",
                f"ControlPath={control_path}",
            ]
        )
    return command


def establish_ssh_master_connection(
    ssh_target: str,
    ssh_port: int | None,
    control_path: Path,
    identity_file: Path | None,
):
    control_path.parent.mkdir(parents=True, exist_ok=True)
    command = build_ssh_base_command(ssh_port=ssh_port, control_path=control_path, identity_file=identity_file)
    command.extend(["-o", "ControlMaster=yes", "-N", "-f", ssh_target])
    run_command(command)


def close_ssh_master_connection(
    ssh_target: str,
    ssh_port: int | None,
    control_path: Path,
    identity_file: Path | None,
):
    command = build_ssh_base_command(ssh_port=ssh_port, control_path=control_path, identity_file=identity_file)
    command.extend(["-O", "exit", ssh_target])
    try:
        run_command(command)
    except subprocess.CalledProcessError:
        pass


def list_remote_pdfs(
    ssh_target: str,
    remote_pdf_root: str,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
) -> list[PurePosixPath]:
    quoted_root = shell_quote_posix(remote_pdf_root)
    remote_command = (
        f"find {quoted_root} -type f "
        "\\( -iname '*.pdf' -o -iname '*.PDF' \\) -print | sort"
    )
    completed = run_command(
        [*build_ssh_base_command(ssh_port, control_path, identity_file), ssh_target, remote_command],
        capture_output=True,
    )
    paths = [PurePosixPath(line.strip()) for line in completed.stdout.splitlines() if line.strip()]
    if not paths:
        raise FileNotFoundError(f"No remote PDFs found under: {remote_pdf_root}")
    return paths


def list_remote_processed_htmls(
    ssh_target: str,
    remote_folder: PurePosixPath,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
) -> set[str]:
    quoted_folder = shell_quote_posix(remote_folder.as_posix())
    remote_command = (
        f"find {quoted_folder} -maxdepth 1 -type f "
        "\\( -iname '*_processed.html' \\) -print | sort"
    )
    completed = run_command(
        [*build_ssh_base_command(ssh_port, control_path, identity_file), ssh_target, remote_command],
        capture_output=True,
    )
    return {PurePosixPath(line.strip()).name for line in completed.stdout.splitlines() if line.strip()}


def get_remote_pdf_page_count(
    ssh_target: str,
    remote_pdf_path: PurePosixPath,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
) -> int:
    quoted_path = shell_quote_posix(remote_pdf_path.as_posix())
    remote_commands = [
        f"pdfinfo {quoted_path} 2>/dev/null | awk '/^Pages:/ {{print $2; exit}}'",
        f"qpdf --show-npages {quoted_path} 2>/dev/null",
    ]
    for remote_command in remote_commands:
        try:
            completed = run_command(
                [*build_ssh_base_command(ssh_port, control_path, identity_file), ssh_target, remote_command],
                capture_output=True,
            )
        except subprocess.CalledProcessError:
            continue
        page_count_text = completed.stdout.strip()
        if page_count_text.isdigit():
            return int(page_count_text)
    return None


def group_remote_pdfs_by_folder(remote_paths: list[PurePosixPath]) -> list[tuple[PurePosixPath, list[PurePosixPath]]]:
    grouped: dict[PurePosixPath, list[PurePosixPath]] = defaultdict(list)
    for remote_path in remote_paths:
        grouped[remote_path.parent].append(remote_path)
    return sorted((folder, sorted(paths)) for folder, paths in grouped.items())


def chunk_paths(paths: list[PurePosixPath], max_batch_size: int) -> list[list[PurePosixPath]]:
    if max_batch_size < 1:
        raise ValueError("--max-pdfs-per-batch must be at least 1")
    return [paths[index : index + max_batch_size] for index in range(0, len(paths), max_batch_size)]


def ensure_empty_directory(path: Path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def download_remote_pdfs(
    ssh_target: str,
    remote_paths: list[PurePosixPath],
    local_pdf_dir: Path,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
):
    command = [*build_scp_base_command(ssh_port, control_path, identity_file)]
    command.extend(scp_remote_arg(ssh_target, remote_path) for remote_path in remote_paths)
    command.append(str(local_pdf_dir))
    try:
        run_command(command)
    except subprocess.CalledProcessError:
        for remote_path in remote_paths:
            single_command = [
                *build_scp_base_command(ssh_port, control_path, identity_file),
                scp_remote_arg(ssh_target, remote_path),
                str(local_pdf_dir),
            ]
            run_command(single_command)


def download_single_remote_pdf(
    ssh_target: str,
    remote_path: PurePosixPath,
    local_target_path: Path,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
):
    local_target_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        *build_scp_base_command(ssh_port, control_path, identity_file),
        scp_remote_arg(ssh_target, remote_path),
        str(local_target_path),
    ]
    run_command(command)


def count_local_pdf_pages(local_pdf_path: Path) -> int:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(local_pdf_path))
    try:
        return len(document)
    finally:
        document.close()


def get_skipped_pdf_page_count(
    ssh_target: str,
    remote_pdf_path: PurePosixPath,
    work_root: Path,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
) -> int | None:
    remote_page_count = get_remote_pdf_page_count(
        ssh_target=ssh_target,
        remote_pdf_path=remote_pdf_path,
        ssh_port=ssh_port,
        control_path=control_path,
        identity_file=identity_file,
    )
    if remote_page_count is not None:
        return remote_page_count

    local_count_root = work_root / "page_count_tmp"
    local_pdf_path = local_count_root / remote_pdf_path.name
    try:
        download_single_remote_pdf(
            ssh_target=ssh_target,
            remote_path=remote_pdf_path,
            local_target_path=local_pdf_path,
            ssh_port=ssh_port,
            control_path=control_path,
            identity_file=identity_file,
        )
        return count_local_pdf_pages(local_pdf_path)
    except Exception:
        return None
    finally:
        if local_count_root.exists():
            shutil.rmtree(local_count_root, ignore_errors=True)


def process_local_pdf(
    python_executable: str,
    backend_dir: Path,
    local_pdf_path: Path,
    dpi: int,
    save_to_db: bool,
):
    command = [
        python_executable,
        "process_pdf_to_html.py",
        str(local_pdf_path),
        "--dpi",
        str(dpi),
        "--no-summary-write",
    ]
    if save_to_db:
        command.append("--save-to-db")
    completed = subprocess.run(
        command,
        cwd=backend_dir,
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
        capture_output=True,
    )
    if completed.stdout:
        print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n")
    if completed.stderr:
        print(completed.stderr, end="" if completed.stderr.endswith("\n") else "\n")
    if completed.returncode == 0:
        return {"success": True, "page_count": parse_metric_from_stdout(completed.stdout, "Pages processed"), "error": None}

    error_parts = [part.strip() for part in [completed.stdout, completed.stderr] if part and part.strip()]
    return {
        "success": False,
        "page_count": 0,
        "error": " | ".join(error_parts) if error_parts else f"process exited with code {completed.returncode}",
    }


def upload_htmls(
    ssh_target: str,
    local_html_paths: list[Path],
    remote_folder: PurePosixPath,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
):
    if not local_html_paths:
        return
    command = [*build_scp_base_command(ssh_port, control_path, identity_file)]
    command.extend(str(path) for path in local_html_paths)
    command.append(scp_remote_arg(ssh_target, remote_folder))
    run_command(command)


def process_batch(
    ssh_target: str,
    remote_folder: PurePosixPath,
    remote_paths: list[PurePosixPath],
    local_batch_root: Path,
    backend_dir: Path,
    python_executable: str,
    dpi: int,
    save_to_db: bool,
    ssh_port: int | None,
    control_path: Path | None,
    identity_file: Path | None,
    batch_index: int,
    on_pdf_complete,
    on_pdf_failed,
):
    local_pdf_dir = local_batch_root / "pdfs"
    local_html_dir = local_batch_root / "html"
    ensure_empty_directory(local_pdf_dir)
    ensure_empty_directory(local_html_dir)

    try:
        download_remote_pdfs(ssh_target, remote_paths, local_pdf_dir, ssh_port, control_path, identity_file)

        pdf_count = 0
        total_pages_processed = 0
        for remote_path in remote_paths:
            local_pdf_path = local_pdf_dir / remote_path.name
            processing_result = process_local_pdf(python_executable, backend_dir, local_pdf_path, dpi, save_to_db)
            if not processing_result["success"]:
                on_pdf_failed(
                    {
                        "batch_index": batch_index,
                        "remote_folder": str(remote_folder),
                        "remote_pdf_path": str(remote_path),
                        "status": "failed_processing",
                        "page_count": None,
                        "error": processing_result["error"],
                    }
                )
                continue

            page_count = processing_result["page_count"]
            total_pages_processed += page_count
            pdf_count += 1

            generated_html_path = local_pdf_path.with_name(f"{local_pdf_path.stem}_processed.html")
            if not generated_html_path.exists():
                on_pdf_failed(
                    {
                        "batch_index": batch_index,
                        "remote_folder": str(remote_folder),
                        "remote_pdf_path": str(remote_path),
                        "status": "failed_missing_html",
                        "page_count": None,
                        "error": f"Expected processed HTML was not created: {generated_html_path}",
                    }
                )
                continue

            staged_html_path = local_html_dir / generated_html_path.name
            shutil.move(str(generated_html_path), staged_html_path)
            upload_htmls(ssh_target, [staged_html_path], remote_folder, ssh_port, control_path, identity_file)
            on_pdf_complete(
                {
                    "batch_index": batch_index,
                    "remote_folder": str(remote_folder),
                    "remote_pdf_path": str(remote_path),
                    "status": "processed",
                    "page_count": page_count,
                }
            )

        return {"pdf_count": pdf_count, "page_count": total_pages_processed}
    finally:
        if local_batch_root.exists():
            shutil.rmtree(local_batch_root, ignore_errors=True)


def main():
    args = parse_args()
    backend_dir = Path(__file__).resolve().parent
    identity_file = Path(args.identity_file).expanduser().resolve() if args.identity_file else None

    if args.local_work_root:
        work_root = Path(args.local_work_root).resolve()
        work_root.mkdir(parents=True, exist_ok=True)
    else:
        work_root = Path(tempfile.mkdtemp(prefix="remote_pdf_batches_", dir=backend_dir))

    control_path = None
    if not args.no_ssh_session_reuse and os.name != "nt":
        control_path = work_root / f"ssh_mux_{uuid.uuid4().hex}"

    total_processed = 0
    total_skipped = 0
    total_failed = 0
    total_pages_in_all_pdfs = 0
    total_pages_in_skipped_pdfs = 0
    total_pages_processed = 0
    skipped_pdfs_with_unknown_page_count = 0
    batch_index = 0
    batch_summaries: dict[int, dict] = {}
    file_entries: list[dict] = []
    remote_paths: list[PurePosixPath] = []

    try:
        if not args.no_ssh_session_reuse and os.name == "nt":
            print("SSH session reuse is disabled on Windows for this script.")
            print("Using a direct identity file is supported and preferred here.")

        if control_path is not None:
            print("Opening shared SSH session. You may be prompted for the password once.")
            try:
                establish_ssh_master_connection(args.ssh_target, args.ssh_port, control_path, identity_file)
            except subprocess.CalledProcessError:
                print("Shared SSH session setup failed. Falling back to normal ssh/scp calls.")
                print("Use SSH keys with ssh-agent for reliable passwordless reuse across calls.")
                control_path = None

        remote_paths = list_remote_pdfs(
            args.ssh_target,
            args.remote_pdf_root,
            args.ssh_port,
            control_path,
            identity_file,
        )
        grouped_folders = group_remote_pdfs_by_folder(remote_paths)
        total_batches = sum(math.ceil(len(paths) / args.max_pdfs_per_batch) for _, paths in grouped_folders)

        print(f"Remote PDFs found: {len(remote_paths)}")
        print(f"Remote subfolders found: {len(grouped_folders)}")
        print(f"Planned batches: {total_batches}")
        print(f"Max PDFs per batch: {args.max_pdfs_per_batch}")
        print(f"SSH session reuse: {control_path is not None}")
        print(f"SSH identity file: {identity_file if identity_file is not None else 'default ssh behavior'}")

        def persist_summary():
            write_summary_markdown(
                ssh_target=args.ssh_target,
                remote_pdf_root=args.remote_pdf_root,
                dpi=args.dpi,
                save_to_db=args.save_to_db,
                total_pdfs_found=len(remote_paths),
                total_pdfs_processed=total_processed,
                total_pdfs_skipped=total_skipped,
                total_pdfs_failed=total_failed,
                total_pages_in_all_pdfs=total_pages_in_all_pdfs,
                total_pages_in_skipped_pdfs=total_pages_in_skipped_pdfs,
                total_pages_processed=total_pages_processed,
                skipped_pdfs_with_unknown_page_count=skipped_pdfs_with_unknown_page_count,
                completed_batches=[batch_summaries[index] for index in sorted(batch_summaries)],
                file_entries=file_entries,
            )

        def handle_processed_pdf(entry: dict):
            nonlocal total_processed, total_pages_processed, total_pages_in_all_pdfs
            total_processed += 1
            total_pages_processed += entry["page_count"]
            total_pages_in_all_pdfs += entry["page_count"]
            file_entries.append(entry)
            batch_summary = batch_summaries.setdefault(
                entry["batch_index"],
                {
                    "batch_index": entry["batch_index"],
                    "remote_folder": entry["remote_folder"],
                    "pdf_count": 0,
                    "page_count": 0,
                },
            )
            batch_summary["pdf_count"] += 1
            batch_summary["page_count"] += entry["page_count"]
            persist_summary()

        def handle_failed_pdf(entry: dict):
            nonlocal total_failed
            total_failed += 1
            file_entries.append(entry)
            persist_summary()

        for remote_folder, folder_paths in grouped_folders:
            existing_html_names = list_remote_processed_htmls(
                args.ssh_target,
                remote_folder,
                args.ssh_port,
                control_path,
                identity_file,
            )
            pending_paths: list[PurePosixPath] = []
            for remote_path in folder_paths:
                expected_html_name = f"{remote_path.stem}_processed.html"
                if expected_html_name in existing_html_names:
                    skipped_page_count = get_skipped_pdf_page_count(
                        ssh_target=args.ssh_target,
                        remote_pdf_path=remote_path,
                        work_root=work_root,
                        ssh_port=args.ssh_port,
                        control_path=control_path,
                        identity_file=identity_file,
                    )
                    total_skipped += 1
                    if skipped_page_count is None:
                        skipped_pdfs_with_unknown_page_count += 1
                    else:
                        total_pages_in_skipped_pdfs += skipped_page_count
                        total_pages_in_all_pdfs += skipped_page_count
                    file_entries.append(
                        {
                            "batch_index": None,
                            "remote_folder": str(remote_folder),
                            "remote_pdf_path": str(remote_path),
                            "status": "skipped_existing_html",
                            "page_count": skipped_page_count,
                        }
                    )
                    if skipped_page_count is None:
                        print(f"SKIPPED: {remote_path} -> remote HTML already exists | pages=unknown")
                    else:
                        print(
                            f"SKIPPED: {remote_path} -> remote HTML already exists | pages={skipped_page_count}"
                        )
                    if not args.dry_run:
                        persist_summary()
                else:
                    pending_paths.append(remote_path)

            batches = chunk_paths(pending_paths, args.max_pdfs_per_batch) if pending_paths else []
            for paths_in_batch in batches:
                batch_index += 1
                print(
                    f"[Batch {batch_index}/{total_batches}] "
                    f"{remote_folder} -> {len(paths_in_batch)} PDF(s)"
                )

                if args.dry_run:
                    for remote_path in paths_in_batch:
                        print(f"  DRY RUN: {remote_path}")
                    continue

                local_batch_root = work_root / f"batch_{batch_index:04d}"
                batch_result = process_batch(
                    ssh_target=args.ssh_target,
                    remote_folder=remote_folder,
                    remote_paths=paths_in_batch,
                    local_batch_root=local_batch_root,
                    backend_dir=backend_dir,
                    python_executable=args.python_executable,
                    dpi=args.dpi,
                    save_to_db=args.save_to_db,
                    ssh_port=args.ssh_port,
                    control_path=control_path,
                    identity_file=identity_file,
                    batch_index=batch_index,
                    on_pdf_complete=handle_processed_pdf,
                    on_pdf_failed=handle_failed_pdf,
                )
                print(
                    f"  Uploaded {batch_result['pdf_count']} HTML file(s) back to {remote_folder} "
                    f"| pages={batch_result['page_count']}"
                )

        print("SUMMARY")
        print(f"Remote PDFs found: {len(remote_paths)}")
        print(f"Batches completed: {batch_index if not args.dry_run else total_batches}")
        print(f"PDFs processed and uploaded: {0 if args.dry_run else total_processed}")
        print(f"PDFs skipped because HTML already exists: {0 if args.dry_run else total_skipped}")
        print(f"PDFs failed during processing: {0 if args.dry_run else total_failed}")
        print(f"Total pages in all PDFs: {0 if args.dry_run else total_pages_in_all_pdfs}")
        print(f"Total pages in skipped PDFs: {0 if args.dry_run else total_pages_in_skipped_pdfs}")
        print(f"Pages processed: {0 if args.dry_run else total_pages_processed}")
        print(
            f"Skipped PDFs with unknown page count: "
            f"{0 if args.dry_run else skipped_pdfs_with_unknown_page_count}"
        )
    finally:
        if not args.dry_run and remote_paths:
            write_summary_markdown(
                ssh_target=args.ssh_target,
                remote_pdf_root=args.remote_pdf_root,
                dpi=args.dpi,
                save_to_db=args.save_to_db,
                total_pdfs_found=len(remote_paths),
                total_pdfs_processed=total_processed,
                total_pdfs_skipped=total_skipped,
                total_pdfs_failed=total_failed,
                total_pages_in_all_pdfs=total_pages_in_all_pdfs,
                total_pages_in_skipped_pdfs=total_pages_in_skipped_pdfs,
                total_pages_processed=total_pages_processed,
                skipped_pdfs_with_unknown_page_count=skipped_pdfs_with_unknown_page_count,
                completed_batches=[batch_summaries[index] for index in sorted(batch_summaries)],
                file_entries=file_entries,
            )
        if control_path is not None:
            close_ssh_master_connection(args.ssh_target, args.ssh_port, control_path, identity_file)
        if not args.local_work_root and work_root.exists():
            shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    main()
