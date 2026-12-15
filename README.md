# TruthLens: Fake News and Clickbait Detection System

Semester project, Department of Information Technology,
Khwaja Fareed University of Engineering & Information Technology (KFUEIT), Rahim Yar Khan.

| Name | Roll No. |
|---|---|
| Maryam Majeed | INFT231102017 |
| Namra Amer | INFT231102080 |
| Malaika Javed | INFT231102081 |

**Supervisor:** Mr. Huzaifa Maqbool  |  **Session:** 2023 - 2027

The full report is in `docs/TruthLens_Report.pdf`. Demo news samples are in `docs/TruthLens_Demo_News_Samples.docx`.

## What it does
A user pastes a headline and an article. TruthLens scores it with a fake-news model (TF-IDF + logistic regression),
scores the headline with a separate clickbait model, searches the Google Fact Check Tools API, finds related coverage
through GDELT, and explains the prediction by showing the words that drove it. Users and analysis history are stored
in Supabase PostgreSQL (or a local SQLite file in offline mode). An admin dashboard shows usage statistics.

**Test-set results:** fake news 98.79% accuracy / 98.68% F1; clickbait 98.05% accuracy / 98.04% F1.

## Technologies
Python 3, Flask, scikit-learn, Bootstrap 5, Supabase PostgreSQL, Google Fact Check Tools API, GDELT API, pytest.

## Setup
```
python -m venv venv
venv\Scripts\activate          (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
```

### 1. Train the models (needs the Kaggle datasets in `data/`)
* ISOT "Fake and Real News Dataset": `data/Fake.csv`, `data/True.csv`
* "Clickbait Dataset": `data/clickbait_data.csv`
```
python -m ml.train_fake_news --data-dir data --no-tune --cv 3
python -m ml.train_clickbait --csv data/clickbait_data.csv
```
This creates the files in `models/` (they are not included in the zip). If you already have a `models/` folder
from training, copy it into this project.

### 2a. Run with internet (Supabase)
1. Create a Supabase project and run `schema.sql` in the SQL Editor.
2. Copy `.env.example` to `.env` and fill in `SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`,
   `FACT_CHECK_API_KEY` and `ADMIN_EMAIL`.
3. Run `python app.py` (or `start.bat`) and open http://127.0.0.1:5000

### 2b. Run offline (no internet, local database)
Double-click `start_offline.bat`. Register with the email set as `ADMIN_EMAIL` to become the administrator.
Google Fact Check and GDELT need internet; offline they show a short message.

## Tests
```
python -m pytest -q
```
The tests run without internet and without the trained models.

## Notes
* Never share or upload your `.env` file.
* TruthLens is a decision-support tool: the score reflects writing patterns and is not proof that a story is true or false.
