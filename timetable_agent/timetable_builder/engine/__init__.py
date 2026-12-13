"""The program behind the agent: every read, check, placement and report. Deterministic and AI-free (file readers take an
`ask`/`see` function from the caller for messy files).

  reading/     turn any file (our template, other layouts, text, pictures, PDFs) into rows in our format
  data/        our data format, merging inputs, data checks and doubts, the review Excel file, the coordinator's setup
  scheduling/  the week, placing subjects (step 4), giving teachers (step 6), moving a class, rooms (step 5), clash checks
  reports/     a section's grid and the Excel timetables
  session.py   the coordinator's session as plain functions on a JSON state
"""
