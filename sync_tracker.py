"""Adds roles the watcher found to tracker.xlsx -> Applications, as "To apply".

Run:  python3 sync_tracker.py                  (reads found_jobs.csv from your GitHub repo)
      python3 sync_tracker.py --csv FILE       (reads a local CSV instead)
      python3 sync_tracker.py --tracker FILE   (writes to another tracker file, for testing)

Roles already in the tracker (same job link, or same company and role) are skipped.
If the tracker is open in Excel, it waits for the next run so nothing is overwritten.
"""
import csv
import datetime as dt
import io
import os
import subprocess
import sys

import openpyxl
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
TRACKER = os.path.join(HERE, "..", "tracker.xlsx")
REPO = os.environ.get("JOB_WATCHER_REPO", "")  # owner/name, found from gh when empty
FIRST_ROW = 4  # rows 1-2 are headers, row 3 is the example


def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def read_rows():
    path = arg("--csv")
    if path:
        return list(csv.DictReader(open(path, newline="")))
    repo = REPO
    if not repo:
        login = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, check=True).stdout.strip()
        repo = f"{login}/job-watcher"
    r = subprocess.run(["gh", "api", f"repos/{repo}/contents/state/found_jobs.csv",
                        "-H", "Accept: application/vnd.github.raw"], capture_output=True, text=True)
    if r.returncode != 0:
        if "Not Found" in r.stderr or "404" in r.stderr:
            print("No found_jobs.csv in the repo yet. Nothing to add.")
            return []
        raise SystemExit("Could not read the repo: " + r.stderr.strip()[:200])
    return list(csv.DictReader(io.StringIO(r.stdout)))


def norm(s):
    return " ".join(str(s or "").lower().split())


def merge(rows, tracker=TRACKER, min_score=None):
    """Adds new rows to the tracker. Returns the list of rows added, or None if Excel has it open."""
    lock = os.path.join(os.path.dirname(tracker), "~$" + os.path.basename(tracker))
    if os.path.exists(lock):
        return None
    if min_score is None:
        cfg = yaml.safe_load(open(os.path.join(HERE, "config.yaml")))
        min_score = cfg.get("alert_min_score", 50)
    rows = [r for r in rows if int(float(r.get("score") or 0)) >= min_score]

    wb = openpyxl.load_workbook(tracker)
    ws = wb["Applications"]
    links, pairs, first_empty = set(), {}, None
    for i in range(FIRST_ROW, ws.max_row + 1):
        a, b, c = ws.cell(i, 1).value, ws.cell(i, 2).value, ws.cell(i, 3).value
        if not a and not b and not c:
            first_empty = first_empty or i
            continue
        links.add(norm(c))
        pairs.setdefault((norm(a), norm(b)), i)

    added, changed = [], False
    for r in sorted(rows, key=lambda r: r["found_at"]):
        if norm(r["url"]) in links:
            continue
        same = pairs.get((norm(r["company"]), norm(r["title"])))
        if same:
            # same role in another city: add the city to the existing row instead of a new row
            cell = ws.cell(same, 4)
            loc = (r["location"] or "").strip()
            if loc and norm(loc) not in norm(cell.value):
                cell.value = ((cell.value or "") + " · also " + loc)[:200]
                changed = True
            continue
        row = first_empty or FIRST_ROW
        while row <= ws.max_row and (ws.cell(row, 1).value or ws.cell(row, 2).value or ws.cell(row, 3).value):
            row += 1
        if row > 300:
            print("The Applications sheet is full (row 300). Add more rows in Excel first.")
            break
        ws.cell(row, 1).value = r["company"]
        ws.cell(row, 2).value = r["title"]
        ws.cell(row, 3).value = r["url"]
        ws.cell(row, 4).value = r["location"][:80]
        ws.cell(row, 5).value = dt.datetime.strptime(r["found_at"][:10], "%Y-%m-%d")
        ws.cell(row, 9).value = "To apply"
        ws.cell(row, 12).value = r.get("pay") or "not shown"
        note = f"Watcher score {r['score']}/100. {r.get('why', '')}"
        if r.get("gaps"):
            note += f". Check: {r['gaps']}"
        ws.cell(row, 13).value = note[:400]
        if ws.cell(row, 11).value in (None, ""):
            ws.cell(row, 11).value = f'=IF(J{row}="","",J{row}+7)'
        links.add(norm(r["url"]))
        pairs.setdefault((norm(r["company"]), norm(r["title"])), row)
        first_empty = row + 1
        added.append(r)

    if added or changed:
        wb.save(tracker)
    return added


def main():
    tracker = arg("--tracker") or TRACKER
    added = merge(read_rows(), tracker)
    if added is None:
        print("tracker.xlsx is open in Excel. Skipping this time.")
        return
    print(f"Added {len(added)} new roles to the tracker.")


if __name__ == "__main__":
    main()
