
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from app.memory.database import get_pool
from app.memory.embeddings import generate_incident_embedding


def save_incident_memory(
    incident_id: str,
    title: str,
    description: str,
    severity: str,
    category: str = "",
    error_message: str = "",
    root_cause: str = "",
    resolution: str = "",
    metadata: dict | None = None,
) -> dict:
    """Generate an embedding and persist an incident in PostgreSQL."""

    required_fields = {
        "incident_id": incident_id,
        "title": title,
        "description": description,
        "severity": severity,
    }

    for field, value in required_fields.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} cannot be empty")

    embedding = generate_incident_embedding(
        title=title,
        description=description,
        error_message=error_message,
        root_cause=root_cause,
    )

    sql = """
        INSERT INTO incident_memories (
            incident_id,
            title,
            description,
            severity,
            category,
            error_message,
            root_cause,
            resolution,
            embedding,
            metadata
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        ON CONFLICT (incident_id)
        DO UPDATE SET
            title = EXCLUDED.title,
            description = EXCLUDED.description,
            severity = EXCLUDED.severity,
            category = EXCLUDED.category,
            error_message = EXCLUDED.error_message,
            root_cause = EXCLUDED.root_cause,
            resolution = EXCLUDED.resolution,
            embedding = EXCLUDED.embedding,
            metadata = EXCLUDED.metadata
        RETURNING id, incident_id
    """

    pool = get_pool()

    with pool.connection() as connection:
        register_vector(connection)

        row = connection.execute(
            sql,
            (
                incident_id,
                title,
                description,
                severity,
                category or None,
                error_message or None,
                root_cause or None,
                resolution or None,
                Vector(embedding),
                Jsonb(metadata or {}),
            ),
        ).fetchone()

    return {
        "status": "saved",
        "database_id": row[0],
        "incident_id": row[1],
        "embedding_dimensions": len(embedding),
    }
