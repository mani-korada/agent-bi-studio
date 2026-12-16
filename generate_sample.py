"""Produce fictional sales; never reads external datasets."""
import csv
from pathlib import Path
ROOT = Path(__file__).resolve().parent
products = ["Atlas Laptop", "Harbor Monitor", "Cedar Keyboard", "Field Mouse"]
with (ROOT/"sample-sales.csv").open("w",encoding="utf-8",newline="") as f:
    w=csv.writer(f); w.writerow(("date","product","revenue"))
    for month in range(1,13):
        for k,p in enumerate(products):
            for day in (4,12,20,27):
                base=(7150,4200,2050,1150)[k]
                adj=(month*92+(day-12)*(7+k)*3 + (month%4)*126)
                if month in (10,11,12):adj+=(-3040,-2140,180,390)[k]
                w.writerow((f"2025-{month:02d}-{day:02d}",p,f"{base+adj}.00"))
    w.writerow(("2025-12-05","",999))
    w.writerow(("bad-date","Atlas Laptop",999))
