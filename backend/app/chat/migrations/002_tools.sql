-- 同一轮次可显式重试。保留每次请求的工具摘要，不存参数及工具输出。
CREATE TABLE tool_calls (
    turn_id TEXT NOT NULL REFERENCES turns(id),
    request_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    elapsed_ms REAL NOT NULL
);

CREATE INDEX tools_by_request ON tool_calls(request_id);
CREATE INDEX tools_by_turn ON tool_calls(turn_id);
