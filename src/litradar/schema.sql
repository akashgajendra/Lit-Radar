-- The whole database. Applied on first connect; safe to run again.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS papers (
    id           text PRIMARY KEY,          -- 'arxiv:2306.15006'
    title        text NOT NULL,
    abstract     text NOT NULL,
    authors      jsonb NOT NULL DEFAULT '[]',
    published_at timestamptz,
    url          text,
    pdf_url      text,
    score        real,                      -- similarity to your interests
    summary      jsonb                      -- written once by the local model
);

CREATE TABLE IF NOT EXISTS paper_pages (
    paper_id text NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    page     int  NOT NULL,
    text     text NOT NULL,
    PRIMARY KEY (paper_id, page)
);

CREATE TABLE IF NOT EXISTS chunks (
    id        bigserial PRIMARY KEY,
    paper_id  text NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    page      int,                          -- NULL = the abstract
    content   text NOT NULL,
    embedding vector(384) NOT NULL          -- bge-small
);
CREATE INDEX IF NOT EXISTS chunks_paper_idx ON chunks (paper_id);

-- Your choices on the Profile page: at most one row, none until first saved.
CREATE TABLE IF NOT EXISTS profile (
    id            boolean PRIMARY KEY DEFAULT true CHECK (id),
    interests     text NOT NULL,
    categories    text[] NOT NULL,
    daily_papers  int NOT NULL,
    lookback_days real NOT NULL
);

-- End of each completed fetch; the next one starts there.
CREATE TABLE IF NOT EXISTS ingests (window_to timestamptz NOT NULL);

CREATE TABLE IF NOT EXISTS llm_calls (
    id            bigserial PRIMARY KEY,
    at            timestamptz NOT NULL DEFAULT now(),
    purpose       text NOT NULL,
    model         text NOT NULL,
    input_tokens  int NOT NULL,
    output_tokens int NOT NULL,
    latency_ms    int,
    cost_usd      numeric                   -- NULL = price unknown
);
