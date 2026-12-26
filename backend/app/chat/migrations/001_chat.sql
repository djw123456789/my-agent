-- 仅接受本应用创建的版本化数据库。
PRAGMA application_id = 1296123719;

CREATE TABLE conversations (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    has_custom_title INTEGER NOT NULL,
    activity INTEGER NOT NULL UNIQUE
);

CREATE TABLE turns (
    id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    client_message_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    user_text TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','completed','failed','interrupted')),
    created_at TEXT NOT NULL,
    error_code TEXT,
    finished_at TEXT,
    UNIQUE (conversation_id, client_message_id)
);

CREATE UNIQUE INDEX single_running_turn ON turns(conversation_id) WHERE status = 'running';

CREATE TABLE messages (
    id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    turn_id TEXT NOT NULL REFERENCES turns(id),
    seq INTEGER NOT NULL CHECK (seq > 0),
    role TEXT NOT NULL CHECK (role IN ('user','assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (conversation_id, seq),
    UNIQUE (turn_id, role)
);
