"""SHA-256-verified human gene annotation catalog and automatic default retrieval."""

from __future__ import annotations

import gzip
import hashlib
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

DEFAULT_HUMAN_REFERENCE_ID = "ncbi_human_grch38_p13"

_KNOWN_REFERENCES = [
    {
        "reference_id": "ncbi_human_grch38_p13",
        "label": "Human GRCh38.p13 (NCBI GEO rnaseq_counts annotation)",
        "assembly": "GRCh38.p13",
        "annotation_version": "NCBI-GRCh38.p13 (Human.GRCh38.p13.annot.tsv.gz)",
        "filename": "Human.GRCh38.p13.annot.tsv.gz",
        "release": "NCBI-GRCh38.p13",
        "expected_sha256": "a0b6ff49b0851334c709edbd52ae9c80ae998d66d9a30185de364ffb4a59efea",
        "gene_id_column": "EnsemblGeneID",
        "symbol_column": "Symbol",
        "entrez_column": "GeneID",
        "source_url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/annot/Human.GRCh38.p13.annot.tsv.gz",
        "default": True,
    },
]


class ReferenceVerificationError(ValueError):
    """Raised when a pinned human reference fails retrieval, schema, or SHA-256 verification."""


def _default_search_dirs(
    extra_dirs: list[Path] | None = None,
    *,
    include_default_dirs: bool = True,
) -> list[Path]:
    dirs: list[Path] = []
    if extra_dirs:
        dirs.extend(Path(d) for d in extra_dirs)
    if include_default_dirs:
        env_dir = os.environ.get("BIONEXUS_REFERENCE_DIR")
        if env_dir:
            dirs.append(Path(env_dir))
        repo_root = Path(__file__).resolve().parents[4]
        dirs.append(repo_root / "data" / "real_validation" / "raw")
        dirs.append(repo_root / "references")
    seen: set[Path] = set()
    out: list[Path] = []
    for d in dirs:
        try:
            rd = d.resolve()
        except OSError:
            continue
        if rd not in seen and rd.is_dir():
            seen.add(rd)
            out.append(rd)
    return out


def _inspect_annotation_header(path: Path) -> list[str]:
    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace") as handle:
            first = handle.readline().rstrip("\r\n")
    else:
        with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
            first = handle.readline().rstrip("\r\n")
    sep = "," if path.name.lower().endswith(".csv") else "\t"
    return [c.strip() for c in first.split(sep)] if first else []


def _default_ref_fetcher(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "BioNexus-ReferenceVerify/1.0", "Accept": "*/*"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _verify_candidate(cand: Path, spec: dict[str, Any]) -> tuple[bool, str, str, list[str]]:
    raw = cand.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    expected = spec.get("expected_sha256")
    if expected and actual_sha != expected:
        return False, actual_sha, f"SHA-256 mismatch (expected {expected}, got {actual_sha})", []
    try:
        cols = _inspect_annotation_header(cand)
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        return False, actual_sha, f"unreadable annotation file: {exc}", []
    if spec["gene_id_column"] not in cols or spec["symbol_column"] not in cols:
        return False, actual_sha, "annotation header lacks required gene_id/symbol columns", cols
    return True, actual_sha, "verified_sha256", cols


def list_pinned_references(
    extra_dirs: list[Path] | None = None,
    *,
    include_default_dirs: bool = True,
) -> list[dict[str, Any]]:
    """Return locally discovered pinned references with strict SHA-256 verification status."""
    search_dirs = _default_search_dirs(extra_dirs, include_default_dirs=include_default_dirs)
    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for base in search_dirs:
        for spec in _KNOWN_REFERENCES:
            if spec["reference_id"] in seen_ids:
                continue
            cand = base / spec["filename"]
            if not cand.is_file():
                continue
            ok, digest, msg, cols = _verify_candidate(cand, spec)
            found.append({
                **spec,
                "path": str(cand),
                "sha256": digest,
                "bytes": cand.stat().st_size,
                "columns": cols,
                "status": "verified_sha256" if ok else "verification_failed",
                "verification_message": msg,
                "source_mode": "local_verified",
            })
            seen_ids.add(spec["reference_id"])
    return found


def resolve_pinned_reference(
    reference_id: str,
    extra_dirs: list[Path] | None = None,
    *,
    include_default_dirs: bool = True,
) -> dict[str, Any]:
    """Resolve one locally verified pinned reference by ID; fail safely on mismatch or absence."""
    for ref in list_pinned_references(extra_dirs=extra_dirs, include_default_dirs=include_default_dirs):
        if ref["reference_id"] == reference_id:
            if ref["status"] != "verified_sha256":
                raise ReferenceVerificationError(
                    f"refusing unverified reference {reference_id}: {ref.get('verification_message')}"
                )
            return ref
    raise KeyError(f"pinned reference not locally available: {reference_id!r}")


def ensure_default_human_reference(
    *,
    reference_id: str = DEFAULT_HUMAN_REFERENCE_ID,
    cache_dir: Path | None = None,
    extra_dirs: list[Path] | None = None,
    include_default_dirs: bool = True,
    allow_network: bool = True,
    fetcher: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Return a SHA-256-verified default human annotation automatically (local or authoritative fetch).

    Never returns or caches unverified bytes. Raises ReferenceVerificationError on SHA-256 mismatch,
    schema mismatch, or retrieval failure.
    """
    spec = next((r for r in _KNOWN_REFERENCES if r["reference_id"] == reference_id), None)
    if spec is None:
        raise ReferenceVerificationError(f"unknown pinned reference id: {reference_id!r}")

    search_dirs: list[Path] = []
    if extra_dirs:
        search_dirs.extend(Path(d) for d in extra_dirs)
    if cache_dir:
        search_dirs.append(Path(cache_dir))

    # 1. Check existing local files first (strictly reject any SHA-256 mismatch!)
    for d in _default_search_dirs(search_dirs, include_default_dirs=include_default_dirs):
        cand = d / spec["filename"]
        if cand.is_file():
            ok, digest, msg, cols = _verify_candidate(cand, spec)
            if not ok:
                raise ReferenceVerificationError(f"local default reference failed verification: {msg}")
            return {
                **spec,
                "path": str(cand),
                "sha256": digest,
                "bytes": cand.stat().st_size,
                "columns": cols,
                "status": "verified_sha256",
                "verification_status": "verified_sha256",
                "source_mode": "local_verified",
            }

    # 2. Not locally present: retrieve from authoritative source and verify SHA-256 BEFORE persisting
    if not allow_network:
        raise ReferenceVerificationError(
            f"default human reference {spec['filename']} not present locally and automatic retrieval is disabled"
        )
    if cache_dir is None:
        raise ReferenceVerificationError("cache_dir is required to persist retrieved default human reference")

    fetch_fn = fetcher or _default_ref_fetcher
    try:
        data = fetch_fn(spec["source_url"])
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        raise ReferenceVerificationError(
            f"failed retrieving authoritative reference {spec['source_url']}: {exc}"
        ) from None

    if not isinstance(data, (bytes, bytearray)) or data[:2] != b"\x1f\x8b":
        raise ReferenceVerificationError("retrieved default reference is not a valid gzip archive")

    actual_sha = hashlib.sha256(bytes(data)).hexdigest()
    expected = spec["expected_sha256"]
    if actual_sha != expected:
        raise ReferenceVerificationError(
            f"retrieved default reference failed SHA-256 verification (expected {expected}, got {actual_sha})"
        )

    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / spec["filename"]
    tmp_dest = cache_dir / f".tmp_{spec['filename']}"
    tmp_dest.write_bytes(bytes(data))
    ok, _, msg, cols = _verify_candidate(tmp_dest, spec)
    if not ok:
        tmp_dest.unlink(missing_ok=True)
        raise ReferenceVerificationError(f"retrieved default reference failed schema check: {msg}")
    tmp_dest.replace(dest)

    return {
        **spec,
        "path": str(dest),
        "sha256": actual_sha,
        "bytes": dest.stat().st_size,
        "columns": cols,
        "status": "verified_sha256",
        "verification_status": "verified_sha256",
        "source_mode": "retrieved_and_verified",
    }
