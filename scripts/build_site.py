from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import shutil
import subprocess
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.normalize_frequency import build_manifest
from scripts.build_reports_pdf import generate_reports_pdfs
from scripts.validate_frequency import validate_data_root

CUSTOM_DOMAIN = "gridfreq.com"
REQUIRED_DOMAIN_FILES = ("CNAME", "robots.txt", "sitemap.xml", "site.webmanifest")
OPTIONAL_DOMAIN_FILES = ("404.html", "LICENSE")
REPORTS_PACKAGE = Path("docs/raporlar_tr_en/gridfreq_reports_package_12")


def copy_tree(src: Path, dst: Path, *, compact_frequency_summaries: bool = False) -> None:
    if not src.exists():
        return
    for path in src.rglob("*"):
        if path.is_file():
            target = dst / path.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            if compact_frequency_summaries and path.name.endswith((".minute.json", ".hourly.json")):
                # Keep the entire published schema and numeric values while omitting
                # formatting whitespace from thousands of archived daily summaries.
                payload = json.loads(path.read_text(encoding="utf-8"))
                target.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                                  encoding="utf-8", newline="\n")
            else:
                shutil.copy2(path, target)


def validate_cname(path: Path = Path("CNAME")) -> None:
    text = path.read_text(encoding="utf-8")
    normalized = text.replace("\r\n", "\n")
    if normalized not in (CUSTOM_DOMAIN, f"{CUSTOM_DOMAIN}\n"):
        raise ValueError("CNAME must contain exactly gridfreq.com")


def copy_domain_files(dist_root: Path, require_domain_files: bool = True) -> None:
    missing = [name for name in REQUIRED_DOMAIN_FILES if not Path(name).is_file()]
    if missing and require_domain_files:
        raise FileNotFoundError(f"Missing required GitHub Pages domain file(s): {', '.join(missing)}")
    if Path("CNAME").is_file():
        validate_cname(Path("CNAME"))
    for name in (*REQUIRED_DOMAIN_FILES, *OPTIONAL_DOMAIN_FILES):
        source = Path(name)
        if source.is_file():
            shutil.copy2(source, dist_root / name)


def copy_reports_package(dist_root: Path) -> None:
    """Copy only the public runtime assets used by the reports reader."""
    if not REPORTS_PACKAGE.is_dir():
        return
    target_root = dist_root / REPORTS_PACKAGE
    target_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPORTS_PACKAGE / "manifest.json", target_root / "manifest.json")
    for article_dir in (REPORTS_PACKAGE / "agent").glob("*"):
        if not article_dir.is_dir():
            continue
        target_article = target_root / "agent" / article_dir.name
        target_article.mkdir(parents=True, exist_ok=True)
        for name in ("article.md", "metadata.json"):
            source = article_dir / name
            if source.is_file():
                shutil.copy2(source, target_article / name)
        copy_tree(article_dir / "images", target_article / "images")
    copy_tree(REPORTS_PACKAGE / "pdf", target_root / "pdf")


def git_commit_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def write_index_with_build_metadata(source: Path, target: Path) -> None:
    text = source.read_text(encoding="utf-8")
    build_time = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    text = text.replace('name="gridfreq-build-commit" content="dev"', f'name="gridfreq-build-commit" content="{git_commit_sha()}"')
    text = text.replace('name="gridfreq-build-time" content="dev"', f'name="gridfreq-build-time" content="{build_time}"')
    target.write_text(text, encoding="utf-8", newline="\n")


def build_site(data_root: Path = Path("data"), dist_root: Path = Path("dist"), require_domain_files: bool = True) -> dict:
    resolved_dist = dist_root.resolve()
    resolved_cwd = Path.cwd().resolve()
    if resolved_dist == resolved_cwd or resolved_cwd not in resolved_dist.parents:
        raise ValueError(f"Refusing to build outside workspace: {resolved_dist}")
    if dist_root.exists():
        shutil.rmtree(dist_root)
    dist_root.mkdir(parents=True)
    write_index_with_build_metadata(Path("frekans_rapor_v1.html"), dist_root / "index.html")
    if Path("index.html").exists():
        shutil.copy2("index.html", dist_root / "source-index.html")
    copy_domain_files(dist_root, require_domain_files=bool(require_domain_files))
    copy_tree(Path("assets"), dist_root / "assets")
    copy_reports_package(dist_root)
    # Generate only in the staging tree. A preview must never rewrite tracked
    # PDFs, publication manifests or indexes in the source checkout.
    if REPORTS_PACKAGE.is_dir():
        generate_reports_pdfs(dist_root / REPORTS_PACKAGE)
    published_data = dist_root / "data"
    copy_tree(data_root, published_data, compact_frequency_summaries=True)
    build_manifest(published_data)
    validation = validate_data_root(published_data)
    total_bytes = sum(path.stat().st_size for path in dist_root.rglob("*") if path.is_file())
    return {"dist": str(dist_root), "bytes": total_bytes, "dataIssues": validation["issues"]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build GitHub Pages static dist output.")
    parser.add_argument("--data-root", default="data")
    parser.add_argument("--dist", default="dist")
    parser.add_argument("--allow-missing-domain-files", action="store_true")
    args = parser.parse_args()
    result = build_site(Path(args.data_root), Path(args.dist), require_domain_files=not args.allow_missing_domain_files)
    print(result)
    return 1 if result["dataIssues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
