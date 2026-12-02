-- Data contract shared with the future builder agent.
-- The MCP server only ever reads rows of the single 'published' version.
CREATE TABLE timetable_version (
  id INTEGER PRIMARY KEY, semester TEXT NOT NULL, effective_from TEXT NOT NULL,
  source TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('draft','published','archived'))
);
CREATE UNIQUE INDEX one_published ON timetable_version(status) WHERE status = 'published';
CREATE TABLE section (
  version_id INTEGER NOT NULL, code TEXT NOT NULL, programme TEXT NOT NULL,
  cycle TEXT NOT NULL, class_advisor TEXT, PRIMARY KEY (version_id, code)
);
CREATE TABLE subject (
  version_id INTEGER NOT NULL, section TEXT NOT NULL, code TEXT NOT NULL,
  name TEXT, course_code TEXT, PRIMARY KEY (version_id, section, code)
);
CREATE TABLE faculty (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE teaching (
  version_id INTEGER NOT NULL, section TEXT NOT NULL, subject TEXT NOT NULL,
  batch TEXT NOT NULL DEFAULT '', faculty_id TEXT NOT NULL
);
CREATE TABLE class_slot (
  version_id INTEGER NOT NULL, section TEXT NOT NULL, day TEXT NOT NULL, day_order INTEGER NOT NULL,
  start_time TEXT NOT NULL, end_time TEXT NOT NULL, subject TEXT NOT NULL,
  room TEXT, room_b1 TEXT, room_b2 TEXT,
  PRIMARY KEY (version_id, section, day_order, start_time)
);
CREATE TABLE app_user (
  email TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('student','faculty','coordinator')),
  section TEXT, batch TEXT, faculty_id TEXT
);
CREATE TABLE data_note (version_id INTEGER NOT NULL, note TEXT NOT NULL);
