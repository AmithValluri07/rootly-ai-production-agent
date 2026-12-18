
from pgvector import Vector
from pgvector.psycopg import register_vector

from app.memory.database import get_pool
from app.memory.embeddings import generate_embedding


def search_similar_incidents(
    query: str,
    limit: int = 5,
) -> list[dict]:
    """
    Retrieve similar incidents using:
    1. Vector similarity
    2. PostgreSQL full-text search
    3. Reciprocal Rank Fusion to combine both rankings
    """

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query cannot be empty")

    if not 1 <= limit <= 20:
        raise ValueError("Limit must be between 1 and 20")

    embedding = generate_embedding(query)
    vector = Vector(embedding)

    vector_sql = """
        SELECT
            id,
            incident_id,
            title,
            description,
            severity,
            category,
            error_message,
            root_cause,
            resolution,
            1 - (embedding <=> %s::vector) AS similarity
        FROM incident_memories
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> %s::vector
        LIMIT %s
    """

    text_sql = """
        SELECT
            id,
            incident_id,
            title,
            description,
            severity,
            category,
            error_message,
            root_cause,
            resolution,
            ts_rank_cd(
                to_tsvector(
                    'english',
                    COALESCE(title, '') || ' ' ||
                    COALESCE(description, '') || ' ' ||
                    COALESCE(error_message, '') || ' ' ||
                    COALESCE(root_cause, '') || ' ' ||
                    COALESCE(resolution, '')
                ),
                plainto_tsquery('english', %s)
            ) AS text_score
        FROM incident_memories
        WHERE to_tsvector(
            'english',
            COALESCE(title, '') || ' ' ||
            COALESCE(description, '') || ' ' ||
            COALESCE(error_message, '') || ' ' ||
            COALESCE(root_cause, '') || ' ' ||
            COALESCE(resolution, '')
        ) @@ plainto_tsquery('english', %s)
        ORDER BY text_score DESC
        LIMIT %s
    """

    ranked_results = {}

    pool = get_pool()

    with pool.connection() as connection:
        register_vector(connection)

        vector_rows = connection.execute(
            vector_sql,
            (vector, vector, limit),
        ).fetchall()

        text_rows = connection.execute(
            text_sql,
            (query, query, limit),
        ).fetchall()

    def add_results(rows, source):
        for rank, row in enumerate(rows, start=1):
            incident_id = row[1]

            if incident_id not in ranked_results:
                ranked_results[incident_id] = {
                    "incident_id": incident_id,
                    "title": row[2],
                    "description": row[3],
                    "severity": row[4],
                    "category": row[5],
                    "error_message": row[6],
                    "root_cause": row[7],
                    "resolution": row[8],
                    "vector_similarity": None,
                    "text_score": None,
                    "hybrid_score": 0.0,
                }

            result = ranked_results[incident_id]

            if source == "vector":
                result["vector_similarity"] = float(row[9])
                result["hybrid_score"] += 0.7 / (60 + rank)

            else:
                result["text_score"] = float(row[9])
                result["hybrid_score"] += 0.3 / (60 + rank)

    add_results(vector_rows, "vector")
    add_results(text_rows, "text")

    results = sorted(
        ranked_results.values(),
        key=lambda item: item["hybrid_score"],
        reverse=True,
    )

    return results[:limit]
