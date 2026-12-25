"""Version-locked 2016 Mini-IP definition; no Django or external requests."""
import hashlib,json
from dataclasses import dataclass
from pathlib import Path
from .onet_parser import SourceValidationError,manifest,FileManifest

INSTRUMENT="onet_mini_ip"
VERSION="2016-03-16"
SCORING="mini-ip-2016-sum-v1"
PARSER="mini-ip-2016-bank-v1"
PDF_NAME="Mini-IP.pdf"
BANK_NAME="mini_ip_2016.json"
PDF_HASH="b70455adbc1fb3c5f98018e199f2b24e8f4da239c263731902841578282bb7bd"
BANK_HASH="9187d812066e3c7583d211d48e09038e5879bf45de3519db2decd7ab8186c8aa"
ORDER="RIASEC"
DIMENSIONS=dict(zip(ORDER,("Realistic","Investigative","Artistic","Social","Enterprising","Conventional")))
OPTIONS=("Strongly dislike","Dislike","Unsure","Like","Strongly like")
# 2016 source PDF p. 13 (computerized scoring), Appendix A printed pp. 19–20.

@dataclass(frozen=True)
class MiniItem:
    number:int
    dimension:str
    prompt:str
    printed_page:int

@dataclass(frozen=True)
class MiniBank:
    pdf:FileManifest
    bank:FileManifest
    items:tuple[MiniItem,...]


def read_bank(pdf_file,bank_file):
    try:
        pdf=Path(pdf_file).read_bytes()
        raw=Path(bank_file).read_bytes()
    except OSError as exc:
        raise SourceValidationError("Cannot read supplied Mini-IP.pdf or bundled item bank.") from exc
    pm,bm=manifest(PDF_NAME,pdf),manifest(BANK_NAME,raw,row_count=30,columns=("item_number","dimension","prompt","printed_page"))
    if pm.sha256!=PDF_HASH: raise SourceValidationError("Original Mini-IP PDF SHA-256 differs from reviewed 2016 report.")
    if bm.sha256!=BANK_HASH: raise SourceValidationError("Bundled Mini-IP bank SHA-256 differs; no edited or substituted items.")
    try: data=json.loads(raw.decode("utf-8"))
    except (ValueError,UnicodeError) as exc: raise SourceValidationError("Invalid Mini-IP bank JSON.") from exc
    expected={"instrument_key":INSTRUMENT,"version_tag":VERSION,"language":"en","scoring_version":SCORING,"source_pdf_sha256":PDF_HASH}
    if any(data.get(k)!=v for k,v in expected.items()) or not isinstance(data.get("items"),list) or len(data["items"])!=30:
        raise SourceValidationError("Incorrect instrument version or item count.")
    items=[]
    for n,row in enumerate(data["items"],1):
        dim=ORDER[(n-1)%6]
        if type(row.get("item_number")) is not int or row["item_number"]!=n or row.get("dimension")!=dim or row.get("printed_page")!=(19 if dim in "RIA" else 20) or not isinstance(row.get("prompt"),str) or not row["prompt"].strip():
            raise SourceValidationError(f"Invalid Mini-IP item mapping at position {n}.")
        items.append(MiniItem(n,dim,row["prompt"],row["printed_page"]))
    return MiniBank(pm,bm,tuple(items))


def validate_pairs(pairs):
    """Validate resolved numeric values, never coerce booleans/strings/floats."""
    out={}
    for number,value in pairs:
        if type(number) is not int or not 1<=number<=30 or number in out: raise ValueError("Unknown or duplicate item number.")
        if value is not None and (type(value) is not int or not 0<=value<=4): raise ValueError("Response must be integer 0–4 or null.")
        out[number]=value
    return out


def score_riasec(pairs):
    responses=validate_pairs(pairs)
    counts={d:0 for d in ORDER}; sums={d:0 for d in ORDER}
    for n,v in responses.items():
        if v is not None:
            dim=ORDER[(n-1)%6]; counts[dim]+=1; sums[dim]+=v
    scores={d:sums[d] if counts[d]==5 else None for d in ORDER}
    complete=sum(counts.values())==30
    vector=[scores[d] for d in ORDER] if complete else None
    flat=len(set(vector))==1 if complete else None
    groups=[]
    if complete:
        for value in sorted(set(vector),reverse=True):
            groups.append({"score":value,"dimensions":[d for d in ORDER if scores[d]==value]})
    return dict(scoring_version=SCORING,order=list(ORDER),raw_scores=scores,
                display_scores={d:scores[d]*5 if scores[d] is not None else None for d in ORDER},
                answered_counts=counts,answered_count=sum(counts.values()),complete=complete,flat=flat,
                vector=vector,tie_groups=groups,ready_for_matching=complete and not flat,
                status="needs_completion" if not complete else "needs_interest_review" if flat else "complete")


def response_hash(pairs):
    values=validate_pairs(pairs)
    return hashlib.sha256(json.dumps([values.get(i) for i in range(1,31)],separators=(",",":")).encode()).hexdigest()


def demo_pairs(mode="complete"):
    """Fixed invented responses, not collected from a real student."""
    per_dim=((0,2,2,2,2),(2,4,4,4,4),(2,2,2,2,2),(0,1,1,2,2),(1,1,1,2,2),(4,3,3,3,3))
    if mode=="flat": return [(n,2) for n in range(1,31)]
    pairs=[(n,per_dim[(n-1)%6][(n-1)//6]) for n in range(1,31)]
    return pairs[:-1] if mode=="incomplete" else pairs
