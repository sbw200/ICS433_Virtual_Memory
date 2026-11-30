"""Reading and writing trace CSV files. The whole file is checked before anything runs."""
import csv
import re
from pathlib import Path
from .model import Reference


def read_trace(path):
    references = []
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            if next(reader, None) != ["pid", "page", "op"]:
                raise ValueError("CSV header must be exactly pid,page,op")
            for row in reader:
                line = reader.line_num
                if len(row) != 3:
                    raise ValueError(f"CSV row {line}: expected 3 fields; blank rows are invalid")
                if not re.fullmatch(r"[0-9]+", row[0]) or not re.fullmatch(r"[0-9]+", row[1]):
                    raise ValueError(f"CSV row {line}: PID/page must contain decimal digits only")
                try:
                    references.append(Reference(int(row[0]), int(row[1]), row[2]))
                except ValueError as error:
                    raise ValueError(f"CSV row {line}: {error}") from error
        except csv.Error as error:
            raise ValueError(f"CSV row {reader.line_num}: {error}") from error
    return references


def write_trace(path, refs):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["pid", "page", "op"])
        writer.writerows((r.pid, r.page, r.op) for r in refs)
