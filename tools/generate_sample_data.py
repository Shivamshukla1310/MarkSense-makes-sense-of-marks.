"""
Regenerates the bundled sample CSVs in data/.

The committed CSVs were produced by this script, so the dataset is
reproducible: same seed, same 42 students, same marks. Run it only if you
want a fresh cohort.

    python tools/generate_sample_data.py
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

SEED = 2026
DATA = Path(__file__).resolve().parent.parent / "data"

SUBJECTS = [
    ("CS301", "Data Structures and Algorithms", 4, 0.62),
    ("CS302", "Database Management Systems", 4, 0.71),
    ("CS303", "Operating Systems", 4, 0.66),
    ("CS304", "Computer Networks", 3, 0.58),
    ("CS305", "Software Engineering", 3, 0.78),
    ("MA301", "Discrete Mathematics", 4, 0.54),
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Rohit", "Ishita", "Kabir", "Meera", "Vivaan", "Diya",
    "Arjun", "Saanvi", "Aditya", "Riya", "Kunal", "Tanvi", "Nikhil", "Pooja",
    "Harsh", "Neha", "Rahul", "Sneha", "Yash", "Kritika", "Manav", "Aditi",
    "Siddharth", "Prerna", "Devansh", "Anjali", "Rishabh", "Shreya",
    "Karthik", "Nandini", "Ayush", "Bhavya", "Lakshay", "Tanya",
    "Om", "Ira", "Parth", "Simran", "Varun", "Zoya",
]
LAST_NAMES = [
    "Sharma", "Verma", "Gupta", "Iyer", "Nair", "Reddy", "Singh", "Joshi",
    "Mehta", "Patel", "Bansal", "Chauhan", "Deshmukh", "Rathore", "Kulkarni",
    "Agarwal", "Bhatt", "Kapoor", "Saxena", "Chopra", "Menon", "Pillai",
]

BRANCHES = ["CSE", "IT", "AIML"]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def main() -> None:
    rng = random.Random(SEED)
    DATA.mkdir(parents=True, exist_ok=True)

    with (DATA / "subjects.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "name", "credits", "max_internal", "max_external"])
        for code, name, credits, _ in SUBJECTS:
            writer.writerow([code, name, credits, 40, 60])

    rows = []
    used_names: set[str] = set()

    for index in range(1, 43):
        while True:
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            if name not in used_names:
                used_names.add(name)
                break

        roll_no = f"23CS{index:03d}"
        branch = BRANCHES[index % len(BRANCHES)]
        # Latent ability drives every subject, so a student is consistently
        # strong or weak rather than random per paper.
        ability = clamp(rng.gauss(0.62, 0.21), 0.12, 0.99)
        attendance = clamp(rng.gauss(55 + 40 * ability, 9), 42, 99)

        for code, _name, _credits, ease in SUBJECTS:
            base = 0.55 * ability + 0.45 * ease
            internal_ratio = clamp(rng.gauss(base + 0.03, 0.07), 0.15, 1.0)
            external_ratio = clamp(rng.gauss(base - 0.01, 0.075), 0.03, 1.0)
            rows.append(
                {
                    "roll_no": roll_no,
                    "name": name,
                    "branch": branch,
                    "semester": 5,
                    "attendance": round(attendance),
                    "subject_code": code,
                    "internal": round(internal_ratio * 40),
                    "external": round(external_ratio * 60),
                }
            )

    fields = ["roll_no", "name", "branch", "semester", "attendance",
              "subject_code", "internal", "external"]
    with (DATA / "marks.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(SUBJECTS)} subjects and {len(rows)} mark rows to {DATA}")


if __name__ == "__main__":
    main()
