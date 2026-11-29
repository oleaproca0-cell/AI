CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS at_data (
    id SERIAL PRIMARY KEY,
    page TEXT NOT NULL,
    title TEXT NOT NULL,
    context TEXT NOT NULL,
    page_vector VECTOR(768),
    title_vector VECTOR(768),
    context_vector VECTOR(768)
);