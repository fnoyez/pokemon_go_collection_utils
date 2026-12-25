"""The Discord watch's settings, wanted list and alerts, as docs/discord_watch.md describes them."""


def upgrade(conn):
    statements = (
        """
        CREATE TABLE discord_watch_config (
          config_id   INTEGER PRIMARY KEY CHECK (config_id = 1),
          is_enabled  INTEGER NOT NULL CHECK (is_enabled IN (0, 1)),
          client_id   TEXT
        )
        """,
        """
        INSERT INTO discord_watch_config (config_id, is_enabled)
        VALUES (1, 0)
        """,
        """
        CREATE TABLE watched_channel (
          channel_id  TEXT PRIMARY KEY,
          name        TEXT
        )
        """,
        """
        CREATE TABLE wanted_spawn (
          entry_id    TEXT NOT NULL REFERENCES pokemon_entry(entry_id),
          iv_target   TEXT NOT NULL
            CHECK (
              iv_target IN ('hundo', 'little_cup', 'great_league', 'ultra_league')
            ),
          is_active   INTEGER NOT NULL CHECK (is_active IN (0, 1)),
          min_level   INTEGER CHECK (min_level BETWEEN 1 AND 50),
          gender      TEXT CHECK (gender IN ('♂', '♀')),
          PRIMARY KEY (entry_id, iv_target)
        )
        """,
        """
        CREATE TABLE wanted_spawn_alert (
          message_id             TEXT PRIMARY KEY,
          name                   TEXT NOT NULL,
          reason                 TEXT NOT NULL,
          raw_iv                 TEXT NOT NULL,
          cp                     INTEGER NOT NULL,
          level                  INTEGER NOT NULL,
          gender                 TEXT,
          location               TEXT NOT NULL,
          despawn_time           TEXT,
          coordinates_url        TEXT,
          donor_coordinates_url  TEXT,
          alert_time             TEXT NOT NULL
        )
        """,
        """
        CREATE INDEX idx_wanted_spawn_alert_alert_time
        ON wanted_spawn_alert(alert_time)
        """,
    )
    for statement in statements:
        conn.execute(statement)
