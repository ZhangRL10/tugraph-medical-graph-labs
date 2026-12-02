"""Freeze public registry fields for the temporal retrieval experiment."""

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
API = "https://clinicaltrials.gov/api/v2/studies"


def fetch(**params):
    with urlopen(API + "?" + urlencode(params), timeout=90) as response:
        return json.load(response)


def main():
    catalog = set()
    params = {"query.cond": "Type 2 Diabetes", "pageSize": 1000, "fields": "NCTId"}
    while True:
        page = fetch(**params)
        catalog.update(
            s["protocolSection"]["identificationModule"]["nctId"]
            for s in page["studies"]
        )
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    if len(catalog) < 10000:
        raise ValueError("Registry cohort is smaller than 10,000")
    records = []
    for year in (2020, 2021, 2022):
        filt = f"AREA[StudyType]INTERVENTIONAL AND AREA[PrimaryCompletionDate]RANGE[{year}-01-01,{year}-12-31]"
        page = fetch(
            **{"query.cond": "Type 2 Diabetes", "filter.advanced": filt, "pageSize": 20}
        )
        selected = 0
        for s in page["studies"]:
            p = s["protocolSection"]
            meta, status = p["identificationModule"], p["statusModule"]
            date = status["primaryCompletionDateStruct"]
            if date["type"] != "ACTUAL" or not date["date"].startswith(str(year)):
                continue
            interventions = sorted(
                {
                    i["name"]
                    for i in p.get("armsInterventionsModule", {}).get(
                        "interventions", []
                    )
                }
            )
            if not interventions or meta["nctId"] not in catalog:
                continue
            records.append(
                dict(
                    id=meta["nctId"],
                    title=meta["briefTitle"],
                    summary=p["descriptionModule"]["briefSummary"][:500],
                    conditions=p["conditionsModule"]["conditions"],
                    interventions=interventions,
                    primary=date,
                    start=status.get("startDateStruct", {}),
                )
            )
            selected += 1
            if selected == 8:
                break
        if selected != 8:
            raise ValueError(f"Too few eligible studies for {year}")
    catalog_text = "\n".join(sorted(catalog)) + "\n"
    raw = HERE.parents[1] / "data/raw/clinicaltrials"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "catalog.txt").write_bytes(catalog_text.encode())
    snapshot = dict(
        fetched=datetime.now(timezone.utc).date().isoformat(),
        catalog_size=len(catalog),
        catalog_sha256=hashlib.sha256(catalog_text.encode()).hexdigest(),
        studies=records,
    )
    (HERE / "snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(len(catalog), len(records))


if __name__ == "__main__":
    main()
