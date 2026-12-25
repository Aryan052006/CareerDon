"""Reviewed 50-item IPIP key; no external access, historical responses or ML."""
import hashlib,json
from dataclasses import dataclass
from pathlib import Path
from .onet_parser import FileManifest,manifest,SourceValidationError

INSTRUMENT="ipip_50"
VERSION="50-item-source-2026-12-16"  # local version, not publisher revision
SCORING="ipip-50-sum-v1"
PARSER="ipip-50-bank-v1"
HTML_NAME="Big-Five Factor Markers.html"
BANK_NAME="ipip_50_bank.json"
HTML_HASH="70b0410ac655f926ea2d0bd8bd1fc6ca9032aaaa7cb3fdd2a60365f59f442090"
BANK_HASH="4217a5ae3aca92bb38d9e81abda0a037bbc1dc7aa59870247fcf816e6f03f8fc"
ORDER=("EXT","AGR","CSN","EST","OPN")
DIMENSIONS=dict(zip(ORDER,("Extraversion","Agreeableness","Conscientiousness","Emotional Stability","Intellect/Imagination")))
DIRECT=dict(zip(ORDER,(5,6,6,2,7)))
OPTIONS=("Very Inaccurate","Moderately Inaccurate","Neither Inaccurate nor Accurate","Moderately Accurate","Very Accurate")
COLUMNS=("item_number","local_item_id","dimension","prompt","method")


@dataclass(frozen=True)
class IpipItem:
    number:int
    local_id:str
    dimension:str
    prompt:str
    method:str


@dataclass(frozen=True)
class IpipBank:
    html:FileManifest
    bank:FileManifest
    items:tuple[IpipItem,...]


def item_key(number):
    """Local interleaved order defined in the packaged bank; IDs not archive columns."""
    if type(number) is not int or not 1<=number<=50:raise ValueError("Unknown IPIP item number.")
    dimension=ORDER[(number-1)%5];ordinal=(number-1)//5+1
    local_code={"EST":"ES","OPN":"INT"}.get(dimension,dimension)
    return dimension,f"CD-{local_code}-{ordinal:02d}","direct" if ordinal<=DIRECT[dimension] else "reverse"


def read_bank(source_html,bank_file):
    try:source=Path(source_html).read_bytes();raw=Path(bank_file).read_bytes()
    except OSError as exc:raise SourceValidationError("Cannot read original IPIP HTML or bundled 50-item bank.") from exc
    hm=manifest(HTML_NAME,source);bm=manifest(BANK_NAME,raw,row_count=50,columns=COLUMNS)
    if hm.sha256!=HTML_HASH:raise SourceValidationError("Original IPIP HTML SHA-256 differs from the reviewed source.")
    if bm.sha256!=BANK_HASH:raise SourceValidationError("IPIP bank SHA-256 differs; do not edit the bank.")
    try:d=json.loads(raw.decode("utf-8"))
    except (ValueError,UnicodeError) as exc:raise SourceValidationError("Invalid IPIP bank JSON.") from exc
    ident=dict(instrument_key=INSTRUMENT,version_tag=VERSION,language="en",scoring_version=SCORING,source_html_sha256=HTML_HASH)
    if any(d.get(k)!=v for k,v in ident.items()) or not isinstance(d.get("items"),list) or len(d["items"])!=50:
        raise SourceValidationError("IPIP bank version/count mismatch.")
    items=[]
    for n,r in enumerate(d["items"],1):
        dim,local,method=item_key(n)
        if type(r.get("item_number")) is not int or r["item_number"]!=n or r.get("dimension")!=dim or r.get("local_item_id")!=local or r.get("method")!=method or not isinstance(r.get("prompt"),str) or not r["prompt"].strip():
            raise SourceValidationError(f"IPIP bank key mismatch at item {n}.")
        items.append(IpipItem(n,local,dim,r["prompt"],method))
    if len({r.prompt for r in items})!=50:raise SourceValidationError("Duplicate IPIP item wording.")
    return IpipBank(hm,bm,tuple(items))


def validate_pairs(pairs):
    result={}
    for number,value in pairs:
        item_key(number)
        if number in result:raise ValueError("Duplicate IPIP response item.")
        if value is not None and (type(value) is not int or not 1<=value<=5):raise ValueError("IPIP response must be integer 1–5 or null; zero is invalid.")
        result[number]=value
    return result


def score_ipip(pairs):
    values=validate_pairs(pairs)
    counts={d:0 for d in ORDER};sums={d:0 for d in ORDER}
    for n,v in values.items():
        if v is None:continue
        dim,_,method=item_key(n)
        counts[dim]+=1;sums[dim]+=v if method=="direct" else 6-v
    scores={d:sums[d] if counts[d]==10 else None for d in ORDER}
    complete=sum(counts.values())==50
    return dict(scoring_version=SCORING,order=list(ORDER),raw_scores=scores,
                display_scores={d:(scores[d]-10)*2.5 if scores[d] is not None else None for d in ORDER},
                answered_counts=counts,answered_count=sum(counts.values()),complete=complete,
                status="complete" if complete else "needs_completion",
                context_only=True,ready_for_matching=False,
                interpretation="Independent personality dimensions; EST is Emotional Stability, OPN is Intellect/Imagination. No total, diagnosis, percentile or career-fit score.")


def response_hash(pairs):
    values=validate_pairs(pairs)
    return hashlib.sha256(json.dumps([SCORING,VERSION,[values.get(n) for n in range(1,51)]],separators=(",",":")).encode()).hexdigest()


def demo_pairs(mode="complete"):
    if mode=="neutral":return [(n,3) for n in range(1,51)]
    if mode=="all_five":return [(n,5) for n in range(1,51)]
    target=((4,)*4+(3,)*6,(4,)*10,(5,)*2+(4,)*8,(3,)*10,(4,)*8+(3,)*2)
    pairs=[]
    for n in range(1,51):
        _,_,method=item_key(n)
        desired=target[(n-1)%5][(n-1)//5]
        pairs.append((n,desired if method=="direct" else 6-desired))
    return pairs[:-1] if mode=="incomplete" else pairs
