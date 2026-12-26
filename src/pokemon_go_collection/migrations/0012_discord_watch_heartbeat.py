"""The message the Discord watch's heartbeat edits, None until it is posted."""


def upgrade(conn):
    conn.execute(
        """
        ALTER TABLE discord_watch_config
        ADD COLUMN heartbeat_message_id TEXT
        """
    )
