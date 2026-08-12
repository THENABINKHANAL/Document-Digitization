import argparse
import random
import shlex
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path, PurePosixPath


def parse_args():
    default_identity_file = Path.home() / ".ssh" / "id_ed25519"
    parser = argparse.ArgumentParser(
        description=(
            "Copy up to N random *_processed.html files from each folder under a source "
            "tree into a destination folder."
        )
    )
    parser.add_argument("source_root", help="Root folder to search recursively")
    parser.add_argument("destination_root", help="Folder where sampled HTML files will be copied")
    parser.add_argument(
        "--max-per-folder",
        type=int,
        default=3,
        help="Maximum number of random processed HTML files to copy from each folder",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for reproducible sampling",
    )
    parser.add_argument(
        "--ssh-target",
        default=None,
        help="Optional SSH target for a remote source root, for example user@remote-host",
    )
    parser.add_argument(
        "--ssh-port",
        type=int,
        default=None,
        help="Optional SSH port for remote source access",
    )
    parser.add_argument(
        "--identity-file",
        default=str(default_identity_file) if default_identity_file.exists() else None,
        help="Optional SSH private key file to pass to ssh/scp for remote source access",
    )
    return parser.parse_args()


def run_command(command: list[str], capture_output: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        check=True,
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
        capture_output=capture_output,
    )


def shell_quote_posix(value: str) -> str:
    return shlex.quote(value)


def build_ssh_base_command(ssh_port: int | None, identity_file: Path | None) -> list[str]:
    command = ["ssh"]
    if ssh_port is not None:
        command.extend(["-p", str(ssh_port)])
    if identity_file is not None:
        command.extend(["-i", str(identity_file), "-o", "IdentitiesOnly=yes"])
    return command


def build_scp_base_command(ssh_port: int | None, identity_file: Path | None) -> list[str]:
    command = ["scp"]
    if ssh_port is not None:
        command.extend(["-P", str(ssh_port)])
    if identity_file is not None:
        command.extend(["-i", str(identity_file), "-o", "IdentitiesOnly=yes"])
    return command


def scp_remote_arg(ssh_target: str, remote_path: PurePosixPath) -> str:
    return f"{ssh_target}:{remote_path.as_posix()}"


def find_local_processed_htmls_by_folder(source_root: Path) -> dict[Path, list[Path]]:
    grouped: dict[Path, list[Path]] = {}
    for html_path in source_root.rglob("*_processed.html"):
        if not html_path.is_file():
            continue
        grouped.setdefault(html_path.parent, []).append(html_path)
    return grouped


def find_remote_processed_htmls_by_folder(
    ssh_target: str,
    remote_source_root: PurePosixPath,
    ssh_port: int | None,
    identity_file: Path | None,
) -> dict[PurePosixPath, list[PurePosixPath]]:
    quoted_root = shell_quote_posix(remote_source_root.as_posix())
    remote_command = (
        f"find {quoted_root} -type f "
        "\\( -iname '*_processed.html' \\) -print | sort"
    )
    completed = run_command(
        [*build_ssh_base_command(ssh_port, identity_file), ssh_target, remote_command],
        capture_output=True,
    )
    grouped: dict[PurePosixPath, list[PurePosixPath]] = defaultdict(list)
    for line in completed.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        html_path = PurePosixPath(line)
        grouped[html_path.parent].append(html_path)
    return grouped


def validate_max_per_folder(max_per_folder: int):
    if max_per_folder < 1:
        raise ValueError("--max-per-folder must be at least 1")


def copy_sampled_local_files(
    source_root: Path,
    destination_root: Path,
    max_per_folder: int,
    seed: int | None,
):
    validate_max_per_folder(max_per_folder)
    rng = random.Random(seed)
    grouped_files = find_local_processed_htmls_by_folder(source_root)
    destination_root.mkdir(parents=True, exist_ok=True)

    total_folders = 0
    total_files = 0

    for folder in sorted(grouped_files):
        files = sorted(grouped_files[folder])
        sample_size = min(max_per_folder, len(files))
        sampled_files = rng.sample(files, sample_size) if len(files) > sample_size else files

        if not sampled_files:
            continue

        total_folders += 1
        relative_folder = folder.relative_to(source_root)
        destination_folder = destination_root / relative_folder
        destination_folder.mkdir(parents=True, exist_ok=True)

        print(f"Folder: {folder} | selected={len(sampled_files)} of {len(files)}")
        for html_path in sorted(sampled_files):
            destination_path = destination_folder / html_path.name
            shutil.copy2(html_path, destination_path)
            total_files += 1
            print(f"  {html_path} -> {destination_path}")

    print("SUMMARY")
    print(f"Folders sampled: {total_folders}")
    print(f"HTML files copied: {total_files}")


def copy_sampled_remote_files(
    ssh_target: str,
    remote_source_root: PurePosixPath,
    destination_root: Path,
    max_per_folder: int,
    seed: int | None,
    ssh_port: int | None,
    identity_file: Path | None,
):
    validate_max_per_folder(max_per_folder)
    rng = random.Random(seed)
    grouped_files = find_remote_processed_htmls_by_folder(
        ssh_target=ssh_target,
        remote_source_root=remote_source_root,
        ssh_port=ssh_port,
        identity_file=identity_file,
    )
    destination_root.mkdir(parents=True, exist_ok=True)

    total_folders = 0
    total_files = 0

    for folder in sorted(grouped_files):
        files = sorted(grouped_files[folder])
        sample_size = min(max_per_folder, len(files))
        sampled_files = rng.sample(files, sample_size) if len(files) > sample_size else files

        if not sampled_files:
            continue

        total_folders += 1
        relative_folder = folder.relative_to(remote_source_root)
        destination_folder = destination_root / Path(*relative_folder.parts)
        destination_folder.mkdir(parents=True, exist_ok=True)

        print(f"Folder: {folder} | selected={len(sampled_files)} of {len(files)}")
        for html_path in sorted(sampled_files):
            destination_path = destination_folder / html_path.name
            command = [
                *build_scp_base_command(ssh_port, identity_file),
                scp_remote_arg(ssh_target, html_path),
                str(destination_path),
            ]
            run_command(command)
            total_files += 1
            print(f"  {html_path} -> {destination_path}")

    print("SUMMARY")
    print(f"Folders sampled: {total_folders}")
    print(f"HTML files copied: {total_files}")


def main():
    args = parse_args()
    destination_root = Path(args.destination_root).resolve()
    identity_file = Path(args.identity_file).expanduser().resolve() if args.identity_file else None

    if args.ssh_target:
        copy_sampled_remote_files(
            ssh_target=args.ssh_target,
            remote_source_root=PurePosixPath(args.source_root),
            destination_root=destination_root,
            max_per_folder=args.max_per_folder,
            seed=args.seed,
            ssh_port=args.ssh_port,
            identity_file=identity_file,
        )
        return

    source_root = Path(args.source_root).resolve()
    if not source_root.exists():
        raise FileNotFoundError(f"Source root not found: {source_root}")
    if not source_root.is_dir():
        raise NotADirectoryError(f"Source root is not a directory: {source_root}")

    copy_sampled_local_files(
        source_root=source_root,
        destination_root=destination_root,
        max_per_folder=args.max_per_folder,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
