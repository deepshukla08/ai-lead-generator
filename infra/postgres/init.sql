-- Runs once, on first boot of an empty postgres volume.
-- Executed against $POSTGRES_DB by the official entrypoint.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
