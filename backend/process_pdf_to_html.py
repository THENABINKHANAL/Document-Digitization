import argparse
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MAX_RETRIES = 2


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run the existing server PDF processing pipeline and export combined HTML beside each PDF."
    )
    parser.add_argument("input_path", help="Path to a PDF file or a folder containing PDF files")
    parser.add_argument("--dpi", type=int, default=300, help="Rasterization DPI for pdf2image")
    parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="How many PDFs to process in parallel when a folder is provided",
    )
    return parser.parse_args()


def collect_pdf_paths(input_path: Path) -> list[Path]:
    if input_path.is_file():
        if input_path.suffix.lower() != ".pdf":
            raise ValueError(f"Input file is not a PDF: {input_path}")
        return [input_path]

    if input_path.is_dir():
        pdf_paths = sorted(path for path in input_path.iterdir() if path.is_file() and path.suffix.lower() == ".pdf")
        if not pdf_paths:
            raise FileNotFoundError(f"No PDF files found in folder: {input_path}")
        return pdf_paths

    raise FileNotFoundError(f"Input path not found: {input_path}")


def process_single_pdf(pdf_path: Path, dpi: int):
    from backend.document_views import process_pdf

    output_html_path = pdf_path.with_name(f"{pdf_path.stem}_processed.html")
    processing_context = {
        "export_html_path": str(output_html_path),
        "document_title": f"{pdf_path.stem} processed output",
    }

    process_pdf(str(pdf_path), document_id=None, dpi=dpi, processing_context=processing_context)
    return output_html_path


def process_single_pdf_with_retries(pdf_path: Path, dpi: int):
    last_exception = None
    total_attempts = MAX_RETRIES + 1

    for attempt in range(1, total_attempts + 1):
        try:
            return process_single_pdf(pdf_path, dpi)
        except Exception as exc:
            last_exception = exc
            if attempt < total_attempts:
                print(f"RETRY {attempt}/{MAX_RETRIES}: {pdf_path} -> {exc}")

    raise RuntimeError(f"Failed after {total_attempts} attempts: {last_exception}") from last_exception


def main():
    args = parse_args()
    input_path = Path(args.input_path).resolve()
    pdf_paths = collect_pdf_paths(input_path)
    parallel = max(1, args.parallel)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

    import django

    django.setup()

    if len(pdf_paths) == 1:
        print(process_single_pdf_with_retries(pdf_paths[0], args.dpi))
        return

    with ThreadPoolExecutor(max_workers=min(parallel, len(pdf_paths))) as executor:
        future_map = {
            executor.submit(process_single_pdf_with_retries, pdf_path, args.dpi): pdf_path
            for pdf_path in pdf_paths
        }
        for future in as_completed(future_map):
            pdf_path = future_map[future]
            try:
                print(future.result())
            except Exception as exc:
                print(f"FAILED: {pdf_path} -> {exc}")


if __name__ == "__main__":
    main()
