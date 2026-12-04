CREATE TABLE IF NOT EXISTS bars (
  interval TEXT NOT NULL, ts TEXT NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
  low REAL NOT NULL, close REAL NOT NULL, source TEXT NOT NULL,
  PRIMARY KEY (interval, ts)
);
CREATE TABLE IF NOT EXISTS signals (
  interval TEXT NOT NULL, ts TEXT NOT NULL, version TEXT NOT NULL, payload TEXT NOT NULL,
  PRIMARY KEY (interval, ts, version)
);
