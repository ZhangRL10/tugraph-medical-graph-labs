"""Download the SIDER 4.1 input files, verify their checksums and profile PT pairs."""

import csv
import gzip
import hashlib
import tempfile
from collections import Counter
from pathlib import Path
from urllib.request import urlopen


BASE_URL = "https://sideeffects.embl.de/media/download/"
DATA = Path(__file__).resolve().parents[2] / "data" / "raw" / "sider-4.1"
FILES = {
    "meddra_all_se.tsv.gz": "119b2f5319a9398da83e5fe3419889010dbacf8d3eef590251b00c025e2b3f99",
    "drug_names.tsv": "6427a3e3202c71a81dff97092957aacf0700b9c01f34b07e452a1ec47c92b007",
}


def fetch_inputs():
    DATA.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = DATA / name
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Unexpected SHA-256 for local file {target}")
            continue
        with urlopen(BASE_URL + name, timeout=60) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"Unexpected SHA-256 for download {name}")
        with tempfile.TemporaryDirectory(dir=DATA) as staging:
            staged = Path(staging) / name
            staged.write_bytes(content)
            staged.replace(target)


def print_profile():
    with (DATA / "drug_names.tsv").open(encoding="utf-8", newline="") as source:
        names = dict(csv.reader(source, delimiter="\t"))
    term_types = Counter()
    pairs = set()
    with gzip.open(DATA / "meddra_all_se.tsv.gz", "rt", encoding="utf-8", newline="") as source:
        for drug, _stereo, _original, term_type, concept, _name in csv.reader(source, delimiter="\t"):
            term_types[term_type] += 1
            if term_type == "PT" and drug and concept:
                pairs.add((drug, concept))
    drugs = {drug for drug, _ in pairs}
    effects = {concept for _, concept in pairs}
    print(f"Raw rows: {sum(term_types.values()):,} | PT rows: {term_types['PT']:,}")
    print(f"Distinct PT pairs: {len(pairs):,} | Drugs: {len(drugs):,} | PT concepts: {len(effects):,}")
    print(f"Drugs matched to names: {len(drugs & names.keys()):,}")


if __name__ == "__main__":
    fetch_inputs()
    print_profile()
