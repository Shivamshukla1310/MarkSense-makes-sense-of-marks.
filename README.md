# MarkSense — Student Result Analytics & Risk Detection

A mini project in **Python + Flask + SQLite** that takes raw exam marks and turns them into
something a teacher can act on: rank lists, grade distributions, subject difficulty, a
least-squares prediction model, and an early-warning score that flags students who need
mentoring — with the reasons spelled out.

Every statistic, the grading scheme, the box plots and the regression model are written from
scratch using only the Python standard library. There is no NumPy, no pandas, no scikit-learn
and no charting library, so you can open any file and explain exactly what the maths is doing.

**Two ways to use it:** a web dashboard and a full command-line tool.

---

## Contents

1. [Features](#features)
2. [Tech stack](#tech-stack)
3. [Screenshots](#screenshots)
4. [How to run it](#how-to-run-it) ← start here
5. [Project structure](#project-structure)
6. [Command-line reference](#command-line-reference)
7. [REST API](#rest-api)
8. [How the analytics work](#how-the-analytics-work)
9. [Using your own data](#using-your-own-data)
10. [Running the tests](#running-the-tests)
11. [Troubleshooting](#troubleshooting)
12. [Demo script and viva questions](#demo-script-and-viva-questions)

---

## Features

**Data layer**
- Normalised SQLite schema (`students`, `subjects`, `marks`) with foreign keys and indexes
- Bulk CSV import that is safe to re-run: a repeat import updates rows instead of duplicating them
- Validation with useful errors — a bad subject code reports the exact CSV line number

**Analytics**
- Percentage, letter grade and credit-weighted CGPA on a 10-point scale
- Mean, median, standard deviation, percentile rank and class rank
- Subject-wise difficulty index, pass rate and five-number spread (box plot)
- Least-squares linear regression fitting final-exam score against internal assessment, with R²
- Rule-based risk score out of 100 that always reports **why** a student was flagged

**Web dashboard (Flask)**
- Cohort overview, grade histogram, score distribution and regression scatter plot
- Searchable and filterable student table with a per-student score strip
- Individual report card with marks sheet, model check and risk breakdown
- Charts are hand-rendered as inline SVG, so the dashboard works with the internet switched off
- Small JSON API for the same data
- Responsive down to phone width, keyboard-focus styles, reduced-motion respected

**Command-line tool**
- Seven subcommands with box-drawn tables and coloured output
- Export computed results back to CSV

**Quality**
- 55 unit tests covering the maths, the database, the report builders and every route

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.10+ | standard library covers almost everything needed |
| Web framework | Flask 3 | small enough to read end to end |
| Database | SQLite (`sqlite3`) | ships with Python, no server to install |
| Templating | Jinja2 (bundled with Flask) | server-side rendering, no build step |
| Charts | hand-written inline SVG + CSS | no CDN, works offline, nothing to explain away |
| Tests | `unittest` | standard library |

**One** third-party dependency: Flask.

---

## Screenshots

**Dashboard** — cohort summary, grade distribution, the regression scatter, flagged students
and the merit list.

![Dashboard](docs/screenshots/dashboard.png)

**All students** — search, risk filter, and a score strip that shows all six subjects at a glance
(failed papers are struck through in red).

![Students](docs/screenshots/students.png)

**Report card** — marks sheet split into internal and exam portions, the model's expectation
versus reality, and the risk reasons.

![Report card](docs/screenshots/student-report.png)

**Subjects** — per-subject statistics and score spread.

![Subjects](docs/screenshots/subjects.png)

---

## How to run it

You need **Python 3.10 or newer**. Check with `python --version` (or `python3 --version`).

### Step 1 — open a terminal in the project folder

```bash
cd marksense
```

### Step 2 — create a virtual environment and activate it

**Windows (PowerShell or Command Prompt):**
```bat
python -m venv .venv
.venv\Scripts\activate
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt should now start with `(.venv)`.

### Step 3 — install the one dependency

```bash
pip install -r requirements.txt
```

### Step 4 — build the database from the sample CSVs

```bash
python cli.py setup
```

Expected output:

```
Loaded 6 subjects, 42 students, 252 mark entries.
Database ready at .../marksense/data/marksense.db
Next: python app.py   (then open http://127.0.0.1:5000)
```

### Step 5 — start the web dashboard

```bash
python app.py
```

Now open **http://127.0.0.1:5000** in your browser. Press `Ctrl+C` in the terminal to stop
the server.

### Step 6 (optional) — try the command line

```bash
python cli.py summary
python cli.py top --limit 10
python cli.py risk
python cli.py student 23CS007
python cli.py predict --internal 72
```

> On Windows, if `python` is not recognised, use `py` instead — for example `py cli.py setup`.
> On some Linux and macOS setups you may need `python3` instead of `python`.

That's the whole setup: four commands and you have a working dashboard.

---

## Project structure

```
marksense/
├── app.py                      Flask app: routes, JSON API, error pages
├── cli.py                      command-line interface (7 subcommands)
├── requirements.txt            Flask
├── README.md
│
├── marksense/                  the package that does the real work
│   ├── __init__.py
│   ├── analytics.py            statistics, grading, regression, risk scoring
│   ├── database.py             SQLite schema, CSV import, queries
│   ├── reports.py              turns rows into report objects (service layer)
│   └── charts.py               chart geometry: bins, quartiles, SVG coordinates
│
├── templates/                  Jinja2 templates
│   ├── base.html               layout, header, navigation
│   ├── _macros.html            reusable fragments (pen annotation, score strip, chips)
│   ├── dashboard.html
│   ├── students.html
│   ├── student.html
│   ├── subjects.html
│   └── error.html
│
├── static/css/style.css        the single stylesheet
│
├── data/
│   ├── subjects.csv            6 subjects
│   ├── marks.csv               42 students × 6 subjects = 252 mark entries
│   └── marksense.db            created by `python cli.py setup`
│
├── tools/
│   └── generate_sample_data.py regenerates the sample CSVs (seeded, reproducible)
│
├── tests/
│   ├── test_analytics.py       the maths
│   └── test_app.py             database, reports, charts, routes
│
└── docs/screenshots/           images used in this README
```

**The design idea worth mentioning in a demo:** `app.py` and `cli.py` are both thin. They
call the same functions in `marksense/reports.py`, which is why the web page and the terminal
can never disagree with each other, and why the logic is testable without starting a server.

---

## Command-line reference

Run `python cli.py --help` or `python cli.py <command> --help` for details.

| Command | What it does |
|---|---|
| `setup` | Creates the schema and imports the CSVs. `--reset` clears existing rows first. |
| `summary` | Cohort statistics, grade distribution bars, branch averages, fitted model. |
| `top --limit N` | Merit list of the top N students. |
| `risk` | Every flagged student with their risk score and the reasons behind it. |
| `subjects` | Subject-wise mean, spread, pass rate, failures and difficulty index. |
| `student <ROLL>` | Full report card, e.g. `python cli.py student 23CS007`. |
| `predict --internal N` | What the model expects in the final exam for an internal score of N%. |
| `export [FILE]` | Writes computed results to CSV (default `data/results.csv`). |

Add `--db path/to/other.db` to any command to work against a different database file.

Sample output of `python cli.py risk`:

```
Students needing mentoring (7)

  23CS007  Nandini Rathore  [HIGH 87.5/100]
    38.17% overall · attendance 56% · rank 41
    - Overall 38.2% is below the 40% pass mark
    - 4 failed subjects carried as backlog
    - Attendance 56% is under the 75% requirement
    - Exam scores dropped 12.1 points below internals
```

---

## REST API

The dashboard's data is also available as JSON, which makes it easy to demo with the browser
or `curl`.

| Endpoint | Returns |
|---|---|
| `GET /api/summary` | Cohort statistics, grade distribution, subject table, model coefficients |
| `GET /api/students` | Every student with rank, percentage, grade, CGPA and risk |
| `GET /api/student/<roll_no>` | One full student record including the prediction; `404` if unknown |

```bash
curl http://127.0.0.1:5000/api/student/23CS007
```

---

## How the analytics work

### Grading (10-point scale)

| Percentage | Grade | Points |
|---|---|---|
| 90 and above | O | 10 |
| 80–89 | A+ | 9 |
| 70–79 | A | 8 |
| 60–69 | B+ | 7 |
| 50–59 | B | 6 |
| 40–49 | C | 5 |
| below 40 | F | 0 |

Each subject is out of 100 (40 internal + 60 final exam). The pass mark is 40%.

**CGPA** is credit-weighted, not a plain average:

```
CGPA = Σ (credits × grade point) / Σ credits
```

### Linear regression, from scratch

The model answers one question: *given a student's internal assessment score, what final-exam
score should we expect?* It is ordinary least squares on a single feature, in
`analytics.fit_linear_model`:

```
slope     = Σ (xᵢ - x̄)(yᵢ - ȳ) / Σ (xᵢ - x̄)²
intercept = ȳ - slope · x̄
R²        = 1 - SS_residual / SS_total
```

On the bundled dataset it fits `external ≈ 0.68 × internal + 16.5` with **R² ≈ 0.48**, so
internals explain roughly half the variation in exam scores — a real signal, but not the whole
story. Saying that out loud is better than claiming the model is accurate: **R² is reported
everywhere it is used**, and a low value is called out in the interface.

### Risk score

A weighted rule engine, not a black box, because a mentor has to be able to read why a name
appeared on the list before acting on it. Four signals, each capped:

| Signal | Maximum points |
|---|---|
| Overall percentage below the pass mark | 40 |
| Failed subjects carried as backlogs (scaled by share of subjects) | 25 |
| Attendance below the 75% eligibility rule | 20 |
| Exam score falling more than 5 points below internals | 15 |

Total is capped at 100 and bucketed: **0–29 low**, **30–59 moderate**, **60+ high**. Every
contributing rule appends a sentence, and those sentences are what the interface shows.

### Difficulty index

The class mean for a subject expressed as a fraction between 0 and 1 (the facility value used
in assessment theory). `0` means nobody coped, `1` means everybody aced it. A low index on a
paper that was taught well is a signal worth investigating.

---

## Using your own data

Replace the two CSVs in `data/` and run `python cli.py setup --reset`.

**`data/subjects.csv`** — `max_internal` and `max_external` are optional and default to 40 and 60:

```csv
code,name,credits,max_internal,max_external
CS301,Data Structures and Algorithms,4,40,60
MA301,Discrete Mathematics,4,40,60
```

**`data/marks.csv`** — one row per student per subject (long format). `attendance` is optional
and defaults to 100:

```csv
roll_no,name,branch,semester,attendance,subject_code,internal,external
23CS001,Diya Bansal,IT,5,74,CS301,25,28
23CS001,Diya Bansal,IT,5,74,MA301,27,40
```

Student rows are created the first time a roll number appears, so the name and branch are
repeated on every line — that is normal for this format. Import order matters: subjects must
exist before marks reference them, and `setup` handles that for you.

To point at CSVs elsewhere:

```bash
python cli.py setup --reset --subjects path/to/subjects.csv --marks path/to/marks.csv
```

To regenerate a fresh synthetic cohort instead:

```bash
python tools/generate_sample_data.py
python cli.py setup --reset
```

---

## Running the tests

```bash
python -m unittest discover -s tests -t .
```

Expected:

```
Ran 55 tests in 0.5s

OK
```

For verbose output add `-v`. The tests build throwaway databases in a temporary folder, so
they never touch `data/marksense.db`.

What is covered:

- `test_analytics.py` — statistics against hand-calculated values, grade boundaries, a
  perfect-fit regression that must recover `y = 2x + 1`, degenerate inputs that must raise,
  and the risk bands staying correctly ordered.
- `test_app.py` — CSV import and re-import, rejection of bad data, ranking, CGPA weighting,
  chart geometry staying inside the plot area, every page route, the JSON API, the 404 path,
  and the "no data yet" page.

---

## Troubleshooting

**`No database at ... Run: python cli.py setup`**
The database has not been built yet. Run `python cli.py setup` from the project folder.

**The dashboard shows "No results loaded yet"**
Same cause — the database exists but is empty. Run `python cli.py setup`, then refresh.

**`ModuleNotFoundError: No module named 'flask'`**
The virtual environment is not active, or dependencies are not installed. Re-activate it and
run `pip install -r requirements.txt`.

**`ModuleNotFoundError: No module named 'marksense'`**
Commands must be run from the project root (the folder holding `app.py`), not from inside a
subfolder.

**`Address already in use` on port 5000**
Something else is on that port. Use another one:
```bash
PORT=5001 python app.py        # macOS / Linux
set PORT=5001 && python app.py # Windows
```
On macOS, AirPlay Receiver sometimes holds port 5000; either switch ports or turn it off in
System Settings.

**The fonts look different from the screenshots**
Type is loaded from Google Fonts, so without internet the layout falls back to system fonts.
Everything else, charts included, still works offline.

**`python` is not recognised (Windows)**
Use `py` instead: `py cli.py setup`, `py app.py`.

---

## Demo script and viva questions

### A five-minute demo order

1. `python cli.py setup` — show the CSVs turning into a database.
2. `python app.py`, open the dashboard — cohort verdict, grade distribution, scatter plot.
3. Click a flagged student — show that every red flag comes with reasons.
4. Back to the terminal: `python cli.py student 23CS007` — same numbers, different interface,
   one code path.
5. `python -m unittest discover -s tests -t .` — 55 tests pass.

### Questions you are likely to be asked

**Why SQLite instead of MySQL?**
The project is single-user and self-contained. SQLite ships with Python, needs no server and
no credentials, so it runs anywhere. The SQL is standard, so moving to MySQL or PostgreSQL
would mainly mean changing the connection layer in `database.py`.

**Why is the schema split into three tables?**
Storing one column per subject would break the moment the syllabus changes. Long format —
one row per student per subject — means adding a subject is a data change, not a schema
change. The composite `UNIQUE (student_id, subject_code)` is what makes re-import idempotent.

**Is the risk score machine learning?**
No, and deliberately so. It is a weighted rule engine. A classifier would need labelled
outcomes the college does not have, and a mentor acting on a flag needs the reason, not just a
probability. The regression model beside it *is* fitted from data.

**How accurate is the prediction model?**
R² is about 0.48 on this dataset, so roughly half the variation in exam scores is explained by
internal marks. It is a trend line, not a forecast for an individual, and the interface says so.

**What would you add next?**
Authentication with separate faculty and student views, semester-over-semester tracking, PDF
report cards, and multiple linear regression using attendance and previous-semester CGPA as
extra features.

**Where is the interesting code?**
`marksense/analytics.py` (about 200 lines) holds every formula: the statistics, the regression
and the risk engine. `marksense/charts.py` converts values into SVG coordinates, which is why
the dashboard needs no charting library.

---

## Notes

The bundled dataset is synthetic, generated by `tools/generate_sample_data.py` with a fixed
random seed, so results are reproducible and no real student data is involved. Each student is
given a latent ability that drives all six subjects, which is why the data behaves like a real
cohort: strong students are consistently strong, and the regression finds a genuine trend
instead of noise.

Built with Python, Flask and SQLite.
