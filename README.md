# SkillForge – Personal Skill Growth Tracker (Terminal Edition)

A functional command-line implementation of the supplied SkillForge project documentation. It uses Python 3 and JSON files for persistent storage. No third-party packages, database server, web server, or internet connection are required.

## Requirements
- Python 3.9 or newer
- Windows, macOS, or Linux terminal

## Run
Open a terminal in this folder and execute:

```bash
python3 main.py
```

On Windows, use:

```powershell
py main.py
```

Register an account, then log in. The first registered account receives the `admin` role; subsequent accounts receive the `learner` role. All records are scoped to the logged-in account.

## Implemented modules
1. Account registration/login/logout, username/email uniqueness, scrypt password hashing, profile editing and password change.
2. User-owned domain → category → skill → micro-competency taxonomy.
3. Skill catalog, descriptions, target proficiency, dependency skill IDs and learning-resource URLs.
4. Four proficiency tiers: Beginner (0–25%), Intermediate (26–60%), Advanced (61–85%), Expert (86–100%).
5. Milestone creation/edit/deletion, due dates, acceptance criteria, weight allocation, completion verification and artifact URL.
6. Activity logging with ISO timestamps, millisecond duration boundaries, reflection notes, source/artifact URLs and four intensity categories.
7. Mastery scoring, weighted practice hours, milestone weights and temporal decay.
8. Dashboard, rolling 7-day study hours, learning streak, active days, weekly target comparison and milestone status.
9. Skill-level mastery matrix, weighted milestone burn-up and approximate time-to-target forecast.
10. Deadline alerts, overdue warnings, inactivity/streak warnings and weekly-target notifications.
11. Transcript, JSON backup, CSV activity report and text portfolio export.
12. JSON persistence, atomic file replacement, account-scoped record access and audit events.

## JSON storage
- `data/skillforge.json` — complete application database.
- `exports/` — generated backups and reports.

The JSON database is created automatically on first launch. It is not committed with user records; the ZIP starts with an empty database template. Back up this file regularly.

## Mastery formula
The application follows the formula in the supplied report:

`S_t = min(100, (15.0 * log2(H_eff + 1) + 0.50 * sum(W_i)) * exp(-0.015 * Δt))`

Where:
- `H_eff` is the sum of practice duration in hours multiplied by activity intensity.
- `W_i` is the weight of each completed milestone.
- `Δt` is days since the latest deliberate-practice session.
- Activity weights: hands-on project 1.5, debugging 1.3, code kata 1.1, theory reading 0.8.

Milestone weights are entered on a 0–100 scale, as a competency weight contribution. Scores are capped at 100. This follows the document's stated formula and coefficients; the document does not define a separate normalization rule for milestone weights.

## Suggested demonstration flow
1. Register and log in.
2. Add a domain (e.g., Software Development).
3. Add a category (e.g., Programming).
4. Add a skill (e.g., Python).
5. Add a micro-competency (e.g., Functions and Modules).
6. Add a learning resource URL.
7. Create milestones with target dates and weights.
8. Log hands-on, debugging, code-kata or theory sessions.
9. Complete a milestone and add a verification artifact URL.
10. Open dashboard and analytics; export a portfolio report.

## Notes about scope
The uploaded report lists NLP syllabus parsing, automatic IDE/commit tracking, enterprise cohorts and Bayesian Knowledge Tracing as future roadmap items. They are not represented as completed features in this terminal implementation. The report describes a web/Java/MySQL architecture, but this deliverable intentionally uses a local terminal interface and JSON persistence as requested.

## Data safety
- Passwords are stored as salted scrypt hashes, never as clear text.
- User-owned records are filtered by account ID in application operations.
- JSON writes use a temporary file followed by atomic replacement.
- This is a local single-machine application, not a hardened multi-user server. Anyone with operating-system access to the JSON file can read or modify non-password records.
# personal-skill-growth
