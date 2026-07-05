import argparse
import os
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MAX_RETRIES = 2
SUMMARY_PATH = Path("processed.md")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run the existing server PDF processing pipeline and export combined HTML beside each PDF."
    )
    parser.add_argument("input_path", help="Path to a PDF file or a folder containing PDF files in any subfolder")
    parser.add_argument("--dpi", type=int, default=300, help="Rasterization DPI for pdf2image")
    parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="How many PDFs to process in parallel when a folder is provided",
    )
    parser.add_argument(
        "--save-to-db",
        action="store_true",
        help="Also save the processed PDF and extracted results to the database while generating HTML",
    )
    parser.add_argument(
        "--summary-path",
        default=str(SUMMARY_PATH),
        help="Where to write the markdown processing summary",
    )
    parser.add_argument(
        "--no-summary-write",
        action="store_true",
        help="Print the summary metrics but do not write a markdown summary file",
    )
    return parser.parse_args()


def collect_pdf_paths(input_path: Path) -> list[Path]:
    if input_path.is_file():
        if input_path.suffix.lower() != ".pdf":
            raise ValueError(f"Input file is not a PDF: {input_path}")
        return [input_path]

    if input_path.is_dir():
        pdf_paths = sorted(path for path in input_path.rglob("*.pdf") if path.is_file())
        if not pdf_paths:
            raise FileNotFoundError(f"No PDF files found in folder or subfolders: {input_path}")
        return pdf_paths

    raise FileNotFoundError(f"Input path not found: {input_path}")


def build_summary_markdown(
    input_path: Path,
    dpi: int,
    save_to_db: bool,
    pdf_paths: list[Path],
    results: list[dict],
    failures: list[dict],
) -> str:
    total_pages = sum(result["page_count"] for result in results)
    lines = [
        "# Processed PDFs",
        "",
        f"- Timestamp: {datetime.now().isoformat(timespec='seconds')}",
        f"- Input path: `{input_path}`",
        f"- DPI: {dpi}",
        f"- Save to DB: {save_to_db}",
        f"- PDFs discovered: {len(pdf_paths)}",
        f"- PDFs processed successfully: {len(results)}",
        f"- PDFs failed: {len(failures)}",
        f"- Pages processed: {total_pages}",
        "",
    ]

    if results:
        lines.append("## Successful PDFs")
        lines.append("")
        for result in results:
            document_suffix = (
                f" | document_id={result['document_id']}" if result["document_id"] is not None else ""
            )
            lines.append(
                f"- `{result['pdf_path']}` -> `{result['output_html_path']}` | pages={result['page_count']}{document_suffix}"
            )
        lines.append("")

    if failures:
        lines.append("## Failed PDFs")
        lines.append("")
        for failure in failures:
            lines.append(f"- `{failure['pdf_path']}` -> {failure['error']}")
        lines.append("")

    return "\n".join(lines)


def print_and_write_summary(
    input_path: Path,
    dpi: int,
    save_to_db: bool,
    pdf_paths: list[Path],
    results: list[dict],
    failures: list[dict],
    summary_path: Path,
    write_summary: bool,
):
    total_pages = sum(result["page_count"] for result in results)
    print("SUMMARY")
    print(f"PDFs discovered: {len(pdf_paths)}")
    print(f"PDFs processed successfully: {len(results)}")
    print(f"PDFs failed: {len(failures)}")
    print(f"Pages processed: {total_pages}")

    if write_summary:
        summary_markdown = build_summary_markdown(input_path, dpi, save_to_db, pdf_paths, results, failures)
        summary_path.write_text(summary_markdown, encoding="utf-8")
        print(summary_path.resolve())


def process_single_pdf(pdf_path: Path, dpi: int, save_to_db: bool):
    from backend.document_views import create_document_from_local_pdf, process_pdf

    output_html_path = pdf_path.with_name(f"{pdf_path.stem}_processed.html")
    processing_context = {
        "export_html_path": str(output_html_path),
        "document_title": f"{pdf_path.stem} processed output",
        "export_only": not save_to_db,
    }

    document_id = None
    source_path_for_processing = str(pdf_path)
    if save_to_db:
        document, stored_pdf_path = create_document_from_local_pdf(str(pdf_path))
        document_id = document.id
        source_path_for_processing = stored_pdf_path

    processing_result = process_pdf(
        source_path_for_processing,
        document_id=document_id,
        dpi=dpi,
        processing_context=processing_context,
    )
    page_count = processing_result["page_count"] if processing_result else 0
    return output_html_path, document_id, page_count


def process_single_pdf_with_retries(pdf_path: Path, dpi: int, save_to_db: bool):
    last_exception = None
    total_attempts = MAX_RETRIES + 1

    for attempt in range(1, total_attempts + 1):
        try:
            return process_single_pdf(pdf_path, dpi, save_to_db)
        except Exception as exc:
            last_exception = exc
            if attempt < total_attempts:
                print(f"RETRY {attempt}/{MAX_RETRIES}: {pdf_path} -> {exc}")

    raise RuntimeError(f"Failed after {total_attempts} attempts: {last_exception}") from last_exception


def main():
    args = parse_args()
    input_path = Path(args.input_path).resolve()
    summary_path = Path(args.summary_path).resolve()
    pdf_paths = collect_pdf_paths(input_path)
    parallel = max(1, args.parallel)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

    import django

    django.setup()
    results = []
    failures = []

    if len(pdf_paths) == 1:
        try:
            output_html_path, document_id, page_count = process_single_pdf_with_retries(
                pdf_paths[0], args.dpi, args.save_to_db
            )
            result = {
                "pdf_path": pdf_paths[0],
                "output_html_path": output_html_path,
                "document_id": document_id,
                "page_count": page_count,
            }
            results.append(result)
            if document_id is not None:
                print(f"{output_html_path} | pages={page_count} | document_id={document_id}")
            else:
                print(f"{output_html_path} | pages={page_count}")
        except Exception as exc:
            failures.append({"pdf_path": pdf_paths[0], "error": str(exc)})
            print(f"FAILED: {pdf_paths[0]} -> {exc}")
        print_and_write_summary(
            input_path,
            args.dpi,
            args.save_to_db,
            pdf_paths,
            results,
            failures,
            summary_path,
            not args.no_summary_write,
        )
        return

    with ThreadPoolExecutor(max_workers=min(parallel, len(pdf_paths))) as executor:
        future_map = {
            executor.submit(process_single_pdf_with_retries, pdf_path, args.dpi, args.save_to_db): pdf_path
            for pdf_path in pdf_paths
        }
        for future in as_completed(future_map):
            pdf_path = future_map[future]
            try:
                output_html_path, document_id, page_count = future.result()
                results.append(
                    {
                        "pdf_path": pdf_path,
                        "output_html_path": output_html_path,
                        "document_id": document_id,
                        "page_count": page_count,
                    }
                )
                if document_id is not None:
                    print(f"{output_html_path} | pages={page_count} | document_id={document_id}")
                else:
                    print(f"{output_html_path} | pages={page_count}")
            except Exception as exc:
                failures.append({"pdf_path": pdf_path, "error": str(exc)})
                print(f"FAILED: {pdf_path} -> {exc}")

    results.sort(key=lambda item: str(item["pdf_path"]))
    failures.sort(key=lambda item: str(item["pdf_path"]))
    print_and_write_summary(
        input_path,
        args.dpi,
        args.save_to_db,
        pdf_paths,
        results,
        failures,
        summary_path,
        not args.no_summary_write,
    )


if __name__ == "__main__":
    main()
