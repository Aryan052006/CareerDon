"""Reproduce code/page locators from the three original PDFs (Poppler pdftotext).
No titles, descriptions, qualifications or other text are copied into the index.
Run from a machine with pdftotext on PATH; normal Django import doesn't need it.
"""
import argparse
import csv
import hashlib
import re
import subprocess
from pathlib import Path

PDFS = {
    "I": ("4543dede4ac9a8e6d7c5ea82914382c00e39755c778472e69f3186da4546d839",384),
    "II-A": ("7e90fa42f4a55d35c3031a0d29ca998aa369040410b7dd555571313800173c51",587),
    "II-B": ("d9147732f98c48c5353658f22580e495895e20f4682368035c6a7cfd252ae7f4",581),
}
SECTIONS = (("concordance","I",33,238),("alphabetical_index","I",239,371),
            ("description_a","II-A",1,573),("description_b","II-B",1,567))
CODE = re.compile(r"(?<![\d.])([1-9][0-9]{3}\.[0-9]{4})(?![\d.])")
HEADERS = ("nco_code","concordance_pdf_page","index_pdf_page","description_volume","description_pdf_page")


def build(directory, destination):
    pages = {}
    for volume, (digest, n) in PDFS.items():
        source = directory / f"National_Classification_of_Occupations_Vol_{volume}-2015.pdf"
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Original PDF hash mismatch: {source.name}")
        raw = subprocess.check_output(["pdftotext","-layout","-enc","UTF-8",str(source),"-"]).decode("utf-8")
        chunks = raw.split("\f")
        if chunks[-1].strip() or len(chunks) != n+1:
            raise ValueError(f"Unexpected page count: {source.name}")
        pages[volume] = chunks[:-1]
    evidence = {}
    for section, volume, lo, hi in SECTIONS:
        for printed in range(lo,hi+1):
            pdf_page = printed+12
            page = pages[volume][pdf_page-1]
            footer = r"VOLUME\s+" + volume.replace("-"," ") + r"\s+" + str(printed) + r"\s*$"
            if not re.search(footer,page,flags=re.MULTILINE):
                raise ValueError(f"Unexpected footer {volume} PDF page {pdf_page}")
            for code in set(CODE.findall(page)):
                bucket = evidence.setdefault(code,{})
                if section in bucket:
                    raise ValueError(f"Multiple pages for {section}, {code}")
                bucket[section] = pdf_page
    rows=[]
    for code, d in sorted(evidence.items()):
        if "description_a" in d and "description_b" in d:
            raise ValueError(f"Code in both description volumes: {code}")
        vol = "II-A" if "description_a" in d else "II-B" if "description_b" in d else ""
        rows.append((code,d.get("concordance",""),d.get("alphabetical_index",""),vol,
                     d.get("description_a",d.get("description_b",""))))
    with destination.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n"); w.writerow(HEADERS); w.writerows(rows)
    print(len(rows),hashlib.sha256(destination.read_bytes()).hexdigest())


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--dataset-dir",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    build(args.dataset_dir,args.output)
