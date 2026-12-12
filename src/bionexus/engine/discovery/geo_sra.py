"""Automated GEO & SRA evidence discovery with immutable provenance and fail-closed gates.

Safety & scientific guarantees:
- Enforces FORBIDDEN_ACCESSIONS (A1-A6, U1-U3) — raises DiscoveryError before any IO.
- Never bypasses CAPTCHAs or anti-bot gates; classifies HTML challenge responses as
  ``unavailable_source_blocked``.
- Separates ``sra_run_coverage`` (GSM -> SRX -> SRR) from ``quantified_matrix_coverage``
  and marks matrix omissions without verified NCBI per-run logs as
  ``unverified_upstream_exclusion``.
- Never infers mate read length from paired ``avgLength`` alone; parses SRA Experiment XML
  ``READ_SPEC`` cleanly when available.
- Never attributes author ``!Sample_data_processing`` to an NCBI-reprocessed matrix.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

FORBIDDEN_ACCESSIONS = frozenset({
    "GSE13355", "GSE30999", "GSE54456", "GSE41663", "GSE63979", "GSE67785",
    "GSE52471", "GSE121212", "GSE205748",
})

_CAPTCHA_MARKERS = (
    "recaptcha",
    "g-recaptcha",
    "verify you are human",
    "cf-browser-verification",
    "just a moment",
    "captcha",
    "bot detection",
)

_PRJNA_RE = re.compile(r"\b(PRJNA\d+)\b", re.IGNORECASE)
_SRX_RE = re.compile(r"\b(SRX\d+)\b", re.IGNORECASE)
_GSE_NUM_RE = re.compile(r"^GSE(\d+)$", re.IGNORECASE)


class DiscoveryError(ValueError):
    """Raised on denylisted accession or fatal discovery contract violation."""


Fetcher = Callable[[str], tuple[bytes, str]]


def check_accession_allowed(accession: str | None) -> None:
    """Refuse any restricted V1 accession (A1-A6, U1-U3)."""
    if not accession:
        return
    acc = accession.strip().upper()
    if acc in FORBIDDEN_ACCESSIONS:
        raise DiscoveryError(f"refused discovery for restricted accession: {acc}")


def default_http_fetcher(url: str, timeout: int = 45) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "BioNexus-Discovery/1.0 (+https://ftp.ncbi.nlm.nih.gov/)",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        return resp.read(), ctype


def _is_captcha_or_html_block(data: bytes, content_type: str = "", expected_binary: bool = False) -> bool:
    if expected_binary and data[:2] != b"\x1f\x8b":
        # Non-gzip response when expecting .gz — inspect header text for HTML/captcha
        head = data[:4096].decode("utf-8", errors="ignore").lower()
        return any(tok in head for tok in _CAPTCHA_MARKERS) or "<html" in head
    head = data[:8192].decode("utf-8", errors="ignore").lower()
    if "html" in content_type.lower() or "<html" in head:
        if any(tok in head for tok in _CAPTCHA_MARKERS):
            return True
    return any(tok in head for tok in _CAPTCHA_MARKERS)


def _geo_series_matrix_url(gse: str) -> str:
    m = _GSE_NUM_RE.match(gse.strip())
    if not m:
        raise DiscoveryError(f"invalid GSE accession: {gse!r}")
    digits = m.group(1)
    prefix = f"GSE{digits[:-3]}nnn" if len(digits) > 3 else "GSEnnn"
    return f"https://ftp.ncbi.nlm.nih.gov/geo/series/{prefix}/{gse.upper()}/matrix/{gse.upper()}_series_matrix.txt.gz"


def _sra_runinfo_url(acc: str) -> str:
    return f"https://trace.ncbi.nlm.nih.gov/Traces/sra-db-be/runinfo?acc={acc.upper()}"


def _sra_efetch_xml_url(srx_ids: list[str]) -> str:
    return f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=sra&id={','.join(srx_ids)}&retmode=xml"


def _retrieve_or_cache(
    *,
    url: str,
    cache_path: Path | None,
    local_candidates: list[Path] | None,
    allow_network: bool,
    fetcher: Fetcher,
    expected_gzip: bool = False,
) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for cand in [*(local_candidates or []), *([cache_path] if cache_path else [])]:
        if cand is not None and cand.is_file():
            raw = cand.read_bytes()
            if _is_captcha_or_html_block(raw, expected_binary=expected_gzip):
                return {
                    "status": "unavailable_source_blocked",
                    "url": url,
                    "local_path": None,
                    "sha256": None,
                    "bytes": 0,
                    "retrieved_utc": now_utc,
                    "reason": "cached payload was a CAPTCHA/HTML anti-bot gate",
                }
            return {
                "status": "ok",
                "source": "local_cache",
                "url": url,
                "local_path": str(cand),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "retrieved_utc": now_utc,
                "data": raw,
            }

    if not allow_network:
        return {
            "status": "unavailable",
            "url": url,
            "local_path": None,
            "sha256": None,
            "bytes": 0,
            "retrieved_utc": now_utc,
            "reason": "network disabled and file not present in local cache",
        }

    try:
        raw, ctype = fetcher(url)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        return {
            "status": "unavailable",
            "url": url,
            "local_path": None,
            "sha256": None,
            "bytes": 0,
            "retrieved_utc": now_utc,
            "reason": f"network/HTTP retrieval failed: {exc}",
        }

    if _is_captcha_or_html_block(raw, content_type=ctype, expected_binary=expected_gzip):
        return {
            "status": "unavailable_source_blocked",
            "url": url,
            "local_path": None,
            "sha256": None,
            "bytes": 0,
            "retrieved_utc": now_utc,
            "reason": "source returned CAPTCHA or anti-bot HTML challenge (never bypassed)",
        }

    if expected_gzip and raw[:2] != b"\x1f\x8b":
        return {
            "status": "unavailable",
            "url": url,
            "local_path": None,
            "sha256": None,
            "bytes": 0,
            "retrieved_utc": now_utc,
            "reason": "expected gzip payload from GEO FTP mirror, received non-gzip bytes",
        }

    digest = hashlib.sha256(raw).hexdigest()
    written_path: str | None = None
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if not cache_path.exists():
            cache_path.write_bytes(raw)
        written_path = str(cache_path)

    return {
        "status": "ok",
        "source": "network_fetched",
        "url": url,
        "local_path": written_path,
        "sha256": digest,
        "bytes": len(raw),
        "retrieved_utc": now_utc,
        "data": raw,
    }


def parse_series_matrix_bytes(raw_gz: bytes) -> dict[str, Any]:
    """Parse GEO series_matrix.txt.gz preserving GSM->SRX links and author-pipeline boundaries."""
    text = gzip.decompress(raw_gz).decode("utf-8", errors="replace")
    series_title = ""
    series_relations: list[str] = []
    bioprojects: set[str] = set()
    gsms: list[str] = []
    titles: list[str] = []
    sources: list[str] = []
    instruments: list[str] = []
    lib_selections: list[str] = []
    lib_strategies: list[str] = []
    lib_sources: list[str] = []
    organisms: list[str] = []
    relations: list[list[str]] = []
    chars: list[list[str]] = []
    data_processing: list[list[str]] = []
    extract_protocols: list[list[str]] = []

    def _row_cells(line: str) -> list[str]:
        return [c.strip('"') for c in next(csv.reader([line], delimiter="\t"))[1:]]

    for ln in text.splitlines():
        if ln.startswith("!Series_title\t"):
            series_title = ln.split("\t", 1)[1].strip('"')
        elif ln.startswith("!Series_relation\t"):
            rel = ln.split("\t", 1)[1].strip('"')
            series_relations.append(rel)
            for m in _PRJNA_RE.findall(rel):
                bioprojects.add(m.upper())
        elif ln.startswith("!Sample_geo_accession\t"):
            gsms = _row_cells(ln)
        elif ln.startswith("!Sample_title\t"):
            titles = _row_cells(ln)
        elif ln.startswith("!Sample_source_name_ch1\t"):
            sources = _row_cells(ln)
        elif ln.startswith("!Sample_organism_ch1\t"):
            organisms = _row_cells(ln)
        elif ln.startswith("!Sample_instrument_model\t"):
            instruments = _row_cells(ln)
        elif ln.startswith("!Sample_library_selection\t"):
            lib_selections = _row_cells(ln)
        elif ln.startswith("!Sample_library_strategy\t"):
            lib_strategies = _row_cells(ln)
        elif ln.startswith("!Sample_library_source\t"):
            lib_sources = _row_cells(ln)
        elif ln.startswith("!Sample_relation\t"):
            relations.append(_row_cells(ln))
        elif ln.startswith("!Sample_characteristics_ch1\t"):
            chars.append(_row_cells(ln))
        elif ln.startswith("!Sample_data_processing\t"):
            data_processing.append(_row_cells(ln))
        elif ln.startswith("!Sample_extract_protocol_ch1\t"):
            extract_protocols.append(_row_cells(ln))

    samples: list[dict[str, Any]] = []
    gsm_to_srx: dict[str, str] = {}
    for idx, gsm in enumerate(gsms):
        srx_match: str | None = None
        for rel_row in relations:
            cell = rel_row[idx] if idx < len(rel_row) else ""
            m = _SRX_RE.search(cell)
            if m:
                srx_match = m.group(1).upper()
                break
        if srx_match:
            gsm_to_srx[gsm] = srx_match
        char_map: dict[str, str] = {}
        for c_row in chars:
            cell = c_row[idx] if idx < len(c_row) else ""
            if ":" in cell:
                k, v = cell.split(":", 1)
                char_map[k.strip().lower().replace(" ", "_")] = v.strip()
        proc_notes = [p_row[idx] for p_row in data_processing if idx < len(p_row) and p_row[idx]]
        ext_notes = [e_row[idx] for e_row in extract_protocols if idx < len(e_row) and e_row[idx]]
        samples.append({
            "gsm": gsm,
            "sample_title": titles[idx] if idx < len(titles) else "",
            "source_name": sources[idx] if idx < len(sources) else "",
            "organism": organisms[idx] if idx < len(organisms) else "",
            "instrument_model": instruments[idx] if idx < len(instruments) else "",
            "library_selection": lib_selections[idx] if idx < len(lib_selections) else "",
            "library_strategy": lib_strategies[idx] if idx < len(lib_strategies) else "",
            "library_source": lib_sources[idx] if idx < len(lib_sources) else "",
            "srx": srx_match,
            "characteristics": char_map,
            "author_extract_protocol": ext_notes,
            "author_data_processing_record": proc_notes,
        })

    return {
        "series_title": series_title,
        "bioprojects": sorted(bioprojects),
        "series_relations": series_relations,
        "n_geo_samples": len(samples),
        "gsm_to_srx": gsm_to_srx,
        "samples": samples,
    }


def parse_sra_runinfo_bytes(raw_csv: bytes) -> dict[str, Any]:
    """Parse NCBI SRA RunInfo CSV into structured GSM/SRX/SRR records."""
    text = raw_csv.decode("utf-8", errors="replace").strip()
    if not text:
        return {"rows": [], "by_srx": {}, "by_gsm": {}, "summary": {}}
    reader = csv.DictReader(io.StringIO(text))
    rows = [dict(r) for r in reader if (r.get("Run") or "").strip()]
    by_srx: dict[str, list[dict[str, str]]] = {}
    by_gsm: dict[str, list[dict[str, str]]] = {}
    models: set[str] = set()
    layouts: set[str] = set()
    selections: set[str] = set()
    strategies: set[str] = set()
    avg_lengths: set[int] = set()

    for r in rows:
        srx = (r.get("Experiment") or "").strip().upper()
        gsm = (r.get("SampleName") or "").strip().upper()
        if srx:
            by_srx.setdefault(srx, []).append(r)
        if gsm:
            by_gsm.setdefault(gsm, []).append(r)
        if r.get("Model"):
            models.add(r["Model"].strip())
        if r.get("LibraryLayout"):
            layouts.add(r["LibraryLayout"].strip().upper())
        if r.get("LibrarySelection"):
            selections.add(r["LibrarySelection"].strip())
        if r.get("LibraryStrategy"):
            strategies.add(r["LibraryStrategy"].strip())
        try:
            avg_lengths.add(int(float(r.get("avgLength") or 0)))
        except ValueError:
            pass

    return {
        "rows": rows,
        "n_runs": len(rows),
        "n_experiments": len(by_srx),
        "by_srx": by_srx,
        "by_gsm": by_gsm,
        "summary": {
            "models": sorted(models),
            "library_layouts": sorted(layouts),
            "library_selections": sorted(selections),
            "library_strategies": sorted(strategies),
            "avg_lengths_bases_per_spot": sorted(x for x in avg_lengths if x > 0),
        },
    }


def parse_sra_experiment_xml(raw_xml: bytes, runinfo_by_srx: dict[str, list[dict[str, str]]] | None = None) -> dict[str, Any]:
    """Parse NCBI SRA efetch XML READ_SPEC blocks cleanly.

    Never invents mate lengths when READ_SPEC is missing or ambiguous.
    """
    text = raw_xml.decode("utf-8", errors="replace").strip()
    if not text or not text.lstrip().startswith("<"):
        return {"experiments": {}, "summary": {"read_spec_verified": False, "mate_structures": []}}
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return {"experiments": {}, "summary": {"read_spec_verified": False, "mate_structures": []}}

    experiments: dict[str, dict[str, Any]] = {}
    mate_structures: set[str] = set()

    for pkg in root.findall(".//EXPERIMENT_PACKAGE"):
        exp = pkg.find("EXPERIMENT")
        if exp is None:
            continue
        srx = (exp.attrib.get("accession") or "").strip().upper()
        if not srx:
            continue
        layout_el = exp.find(".//LIBRARY_LAYOUT")
        layout = "UNKNOWN"
        nominal_length: int | None = None
        if layout_el is not None:
            if layout_el.find("PAIRED") is not None:
                layout = "PAIRED"
                nl = layout_el.find("PAIRED").attrib.get("NOMINAL_LENGTH")
                if nl and nl.isdigit():
                    nominal_length = int(nl)
            elif layout_el.find("SINGLE") is not None:
                layout = "SINGLE"

        read_specs: list[dict[str, Any]] = []
        for rs in exp.findall(".//SPOT_DECODE_SPEC/READ_SPEC"):
            r_idx = (rs.findtext("READ_INDEX") or "").strip()
            r_class = (rs.findtext("READ_CLASS") or "").strip()
            r_type = (rs.findtext("READ_TYPE") or "").strip()
            base_coord_txt = (rs.findtext("BASE_COORD") or "").strip()
            base_coord = int(base_coord_txt) if base_coord_txt.isdigit() else None
            read_specs.append({
                "read_index": r_idx,
                "read_class": r_class,
                "read_type": r_type,
                "base_coord": base_coord,
            })

        # Derive verified mate structure only when avgLength and biological READ_SPEC boundaries align
        avg_len: int | None = None
        if runinfo_by_srx and srx in runinfo_by_srx and runinfo_by_srx[srx]:
            try:
                avg_len = int(float(runinfo_by_srx[srx][0].get("avgLength") or 0))
            except ValueError:
                avg_len = None

        bio_reads = [
            r for r in read_specs
            if ("biological" in r["read_class"].lower() or "application" in r["read_class"].lower())
            and r["base_coord"] is not None
        ]
        bio_reads_sorted = sorted(bio_reads, key=lambda r: int(r["base_coord"]))
        verified_structure: str | None = None
        mate_lengths_bp: list[int] = []
        if bio_reads_sorted and avg_len and avg_len > 0:
            coords = [int(r["base_coord"]) for r in bio_reads_sorted]
            if all(coords[i] < coords[i + 1] for i in range(len(coords) - 1)) and coords[0] == 1:
                ends = [*[c - 1 for c in coords[1:]], avg_len]
                lens = [e - s + 1 for s, e in zip(coords, ends)]
                if all(x > 0 for x in lens) and sum(lens) == avg_len:
                    mate_lengths_bp = lens
                    if len(lens) == 2 and lens[0] == lens[1]:
                        verified_structure = f"2 x {lens[0]} bp ({layout})"
                    else:
                        verified_structure = f"{' + '.join(str(x) for x in lens)} bp ({layout})"

        # Fallback: inspect NCBI SRA <RUN><Statistics nreads=...><Read average=.../></Statistics>
        run_stats_reads: list[int] = []
        if not verified_structure:
            stat_el = pkg.find(".//RUN_SET/RUN/Statistics")
            if stat_el is not None:
                read_els = sorted(
                    stat_el.findall("Read"),
                    key=lambda el: int(el.attrib.get("index", "0")) if (el.attrib.get("index") or "").isdigit() else 0,
                )
                parsed_avgs = []
                for rel in read_els:
                    avg_attr = (rel.attrib.get("average") or "").strip()
                    try:
                        val = int(round(float(avg_attr)))
                    except ValueError:
                        val = 0
                    if val > 0:
                        parsed_avgs.append(val)
                nreads_attr = stat_el.attrib.get("nreads")
                if parsed_avgs and (not nreads_attr or not nreads_attr.isdigit() or len(parsed_avgs) == int(nreads_attr)):
                    run_stats_reads = parsed_avgs
                    mate_lengths_bp = parsed_avgs
                    if len(parsed_avgs) == 2 and parsed_avgs[0] == parsed_avgs[1]:
                        verified_structure = f"2 x {parsed_avgs[0]} bp ({layout}; SRA Run Statistics)"
                    elif len(parsed_avgs) == 1:
                        verified_structure = f"1 x {parsed_avgs[0]} bp ({layout}; SRA Run Statistics)"
                    else:
                        verified_structure = f"{' + '.join(str(x) for x in parsed_avgs)} bp ({layout}; SRA Run Statistics)"

        if verified_structure:
            mate_structures.add(verified_structure)

        experiments[srx] = {
            "srx": srx,
            "layout": layout,
            "nominal_length": nominal_length,
            "avg_length_bases_per_spot": avg_len,
            "read_specs": read_specs,
            "run_statistics_reads_bp": run_stats_reads,
            "mate_lengths_bp": mate_lengths_bp,
            "verified_read_structure": verified_structure,
        }

    any_verified = bool(mate_structures)
    return {
        "experiments": experiments,
        "summary": {
            "read_spec_verified": any_verified,
            "n_experiments_parsed": len(experiments),
            "mate_structures": sorted(mate_structures),
        },
    }


def _ncbi_rnaseq_counts_download_url(gse: str, filename: str) -> str:
    return f"https://www.ncbi.nlm.nih.gov/geo/download/?type=rnaseq_counts&acc={gse.upper()}&format=file&file={filename}"


def verify_ncbi_rnaseq_counts_scale(
    *,
    gse: str | None,
    matrix_sha256: str | None,
    ncbi_filename_kind: str | None = None,
    genome_build: str | None = None,
    cache_dir: Path | None = None,
    local_search_dirs: list[Path] | None = None,
    allow_network: bool = True,
    fetcher: Fetcher = default_http_fetcher,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Verify uploaded matrix scale cryptographically against official NCBI GEO rnaseq_counts.

    Never guesses representation from filenames or numeric heuristics: representation becomes
    ``source_verified`` ONLY when an authoritative NCBI GEO rnaseq_counts artifact matches
    ``matrix_sha256`` byte-for-byte.
    """
    if not gse or not matrix_sha256:
        return {
            "verified": False,
            "representation": "unknown",
            "verification_layer": "unavailable",
            "reason": "GSE accession or matrix SHA-256 unavailable for authoritative scale lookup",
        }, []

    gse_u = gse.strip().upper()
    kind_to_rep = {
        "norm_counts_TPM": "TPM",
        "raw_counts": "counts",
        "norm_counts_FPKM": "FPKM",
    }
    ordered_kinds = list(kind_to_rep.keys())
    if ncbi_filename_kind in kind_to_rep:
        ordered_kinds = [ncbi_filename_kind, *[k for k in ordered_kinds if k != ncbi_filename_kind]]

    builds: list[str] = []
    for b in (genome_build, "GRCh38.p13"):
        if b and b not in builds:
            builds.append(b)

    search_dirs = [Path(d) for d in (local_search_dirs or []) if Path(d).is_dir()]
    checked: list[dict[str, Any]] = []
    target_sha = matrix_sha256.strip().lower()
    matches: dict[str, dict[str, Any]] = {}

    # Check local authoritative files first; only hit network when filename hints a canonical NCBI file
    # and local dirs do not already carry that file.
    for kind in ordered_kinds:
        for build in builds:
            fname = f"{gse_u}_{kind}_{build}_NCBI.tsv.gz"
            local_cands = [d / fname for d in search_dirs if (d / fname).is_file()]
            cache_cand = (cache_dir / fname) if (cache_dir and (cache_dir / fname).is_file()) else None
            can_fetch_net = allow_network and (ncbi_filename_kind == kind)
            if not local_cands and cache_cand is None and not can_fetch_net:
                continue
            res = _retrieve_or_cache(
                url=_ncbi_rnaseq_counts_download_url(gse_u, fname),
                cache_path=(cache_dir / fname) if cache_dir else None,
                local_candidates=[d / fname for d in search_dirs],
                allow_network=can_fetch_net,
                fetcher=fetcher,
                expected_gzip=True,
            )
            rec = {k: v for k, v in res.items() if k != "data"}
            checked.append(rec)
            if res.get("status") == "ok" and (res.get("sha256") or "").lower() == target_sha:
                rep = kind_to_rep[kind]
                matches.setdefault(rep, {
                    "verified": True,
                    "representation": rep,
                    "verification_layer": "source_verified",
                    "source_url": rec["url"],
                    "sha256": target_sha,
                    "filename": fname,
                    "source": rec.get("source"),
                })

    if len(matches) == 1:
        return next(iter(matches.values())), checked
    if matches:
        return {
            "verified": False,
            "representation": "unknown",
            "verification_layer": "unavailable",
            "conflicting_representations": sorted(matches),
            "reason": "The uploaded matrix matched authoritative files labeled with different representations: "
                      + ", ".join(sorted(matches)),
        }, checked
    return {
        "verified": False,
        "representation": "unknown",
        "verification_layer": "unavailable",
        "reason": "no authoritative NCBI GEO rnaseq_counts file matched uploaded matrix SHA-256",
    }, checked


def discover_geo_sra_for_study(
    *,
    gse: str | None = None,
    bioproject: str | None = None,
    matrix_sample_ids: list[str] | None = None,
    matrix_sha256: str | None = None,
    ncbi_filename_kind: str | None = None,
    genome_build: str | None = None,
    cache_dir: Path | None = None,
    local_search_dirs: list[Path] | None = None,
    allow_network: bool = True,
    fetch_read_spec: bool = True,
    fetcher: Fetcher = default_http_fetcher,
) -> dict[str, Any]:
    """Retrieve and cross-match GEO series_matrix + SRA RunInfo (+ conditional READ_SPEC)."""
    check_accession_allowed(gse)
    check_accession_allowed(bioproject)

    sources_checked: list[dict[str, Any]] = []
    search_dirs = [Path(d) for d in (local_search_dirs or []) if Path(d).is_dir()]

    series_info: dict[str, Any] = {}
    if gse:
        gse_u = gse.strip().upper()
        sm_url = _geo_series_matrix_url(gse_u)
        sm_name = f"{gse_u}_series_matrix.txt.gz"
        sm_res = _retrieve_or_cache(
            url=sm_url,
            cache_path=(cache_dir / sm_name) if cache_dir else None,
            local_candidates=[d / sm_name for d in search_dirs],
            allow_network=allow_network,
            fetcher=fetcher,
            expected_gzip=True,
        )
        sources_checked.append({k: v for k, v in sm_res.items() if k != "data"})
        if sm_res["status"] == "ok":
            try:
                series_info = parse_series_matrix_bytes(sm_res["data"])
            except (OSError, EOFError, gzip.BadGzipFile) as exc:
                sources_checked[-1]["status"] = "unavailable"
                sources_checked[-1]["reason"] = f"corrupt gzip series_matrix: {exc}"

    resolved_prj = (bioproject.strip().upper() if bioproject else None) or (
        series_info["bioprojects"][0] if series_info.get("bioprojects") else None
    )

    runinfo_parsed: dict[str, Any] = {}
    if resolved_prj or (series_info.get("gsm_to_srx")):
        acc_for_sra = resolved_prj or sorted(set(series_info["gsm_to_srx"].values()))[0]
        ri_url = _sra_runinfo_url(acc_for_sra)
        prefix = f"{gse.upper()}_" if gse else ""
        ri_name = f"{prefix}{acc_for_sra}_sra_runinfo.csv"
        ri_res = _retrieve_or_cache(
            url=ri_url,
            cache_path=(cache_dir / ri_name) if cache_dir else None,
            local_candidates=[
                d / name
                for d in search_dirs
                for name in (ri_name, f"{acc_for_sra}_sra_runinfo.csv")
            ],
            allow_network=allow_network,
            fetcher=fetcher,
            expected_gzip=False,
        )
        sources_checked.append({k: v for k, v in ri_res.items() if k != "data"})
        if ri_res["status"] == "ok":
            runinfo_parsed = parse_sra_runinfo_bytes(ri_res["data"])

    # Conditional SRA Experiment XML READ_SPEC fetch
    read_spec_parsed: dict[str, Any] = {}
    if fetch_read_spec and runinfo_parsed.get("by_srx"):
        srx_ids = sorted(runinfo_parsed["by_srx"].keys())
        ef_url = _sra_efetch_xml_url(srx_ids)
        xml_acc = resolved_prj or (gse.upper() if gse else srx_ids[0])
        xml_name = f"{xml_acc}_sra_efetch.xml"
        xml_res = _retrieve_or_cache(
            url=ef_url,
            cache_path=(cache_dir / xml_name) if cache_dir else None,
            local_candidates=[d / xml_name for d in search_dirs],
            allow_network=allow_network,
            fetcher=fetcher,
            expected_gzip=False,
        )
        sources_checked.append({k: v for k, v in xml_res.items() if k != "data"})
        if xml_res["status"] == "ok":
            read_spec_parsed = parse_sra_experiment_xml(
                xml_res["data"], runinfo_by_srx=runinfo_parsed.get("by_srx")
            )

    # Strictly separate GSM -> SRX -> SRR coverage from quantified matrix coverage
    geo_gsms = [s["gsm"] for s in series_info.get("samples", [])]
    by_srx = runinfo_parsed.get("by_srx", {})
    by_gsm = runinfo_parsed.get("by_gsm", {})

    matched_sra: list[dict[str, Any]] = []
    missing_sra: list[str] = []
    for s in series_info.get("samples", []):
        gsm = s["gsm"]
        srx = s.get("srx")
        srrs: list[str] = []
        if srx and srx in by_srx:
            srrs = [r["Run"] for r in by_srx[srx]]
        elif gsm.upper() in by_gsm:
            srrs = [r["Run"] for r in by_gsm[gsm.upper()]]
            if not srx:
                srx = by_gsm[gsm.upper()][0].get("Experiment", "").upper() or None
        if srx and srrs:
            matched_sra.append({"gsm": gsm, "srx": srx, "srr": srrs})
        else:
            missing_sra.append(gsm)

    matrix_ids = [str(x).strip() for x in (matrix_sample_ids or []) if str(x).strip()]
    geo_set = set(geo_gsms) if geo_gsms else set(by_gsm.keys())
    matrix_set = set(matrix_ids)
    excluded_from_matrix = sorted(geo_set - matrix_set) if geo_set and matrix_set else []

    sra_run_cov = {
        "matched": len(matched_sra),
        "total_geo_samples": len(geo_gsms),
        "missing_gsm": missing_sra,
        "matches": matched_sra,
    }
    quantified_cov = {
        "matrix_samples": len(matrix_ids),
        "total_geo_samples": len(geo_set),
        "matched_matrix_gsm": len(matrix_set & geo_set) if geo_set else len(matrix_ids),
        "excluded_samples": [
            {
                "gsm": gsm,
                "srx": series_info.get("gsm_to_srx", {}).get(gsm),
                "srr": [r["Run"] for r in by_gsm.get(gsm, [])],
                "reason": "unverified_upstream_exclusion",
            }
            for gsm in excluded_from_matrix
        ],
    }

    verified_scale, scale_sources = verify_ncbi_rnaseq_counts_scale(
        gse=gse,
        matrix_sha256=matrix_sha256,
        ncbi_filename_kind=ncbi_filename_kind,
        genome_build=genome_build,
        cache_dir=cache_dir,
        local_search_dirs=local_search_dirs,
        allow_network=allow_network,
        fetcher=fetcher,
    )
    sources_checked.extend(scale_sources)

    return {
        "gse": gse.upper() if gse else None,
        "bioproject": resolved_prj,
        "sources_checked": sources_checked,
        "series_info": series_info,
        "sra_runinfo": {
            "n_runs": runinfo_parsed.get("n_runs", 0),
            "n_experiments": runinfo_parsed.get("n_experiments", 0),
            "summary": runinfo_parsed.get("summary", {}),
        },
        "read_spec": read_spec_parsed.get("summary", {"read_spec_verified": False, "mate_structures": []}),
        "read_spec_experiments": read_spec_parsed.get("experiments", {}),
        "sra_run_coverage": sra_run_cov,
        "quantified_matrix_coverage": quantified_cov,
        "verified_matrix_scale": verified_scale,
    }
