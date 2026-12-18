
from functools import lru_cache

from sentence_transformers import SentenceTransformer


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSIONS = 384


@lru_cache(maxsize=1)
def get_embedding_model():
    """Load the embedding model once and reuse it."""
    return SentenceTransformer(
        MODEL_NAME,
        device="cpu",
    )


def generate_embedding(text: str) -> list[float]:
    """Convert text into a normalized 384-dimensional vector."""
    if not isinstance(text, str):
        raise TypeError("Input must be a string")

    text = text.strip()

    if not text:
        raise ValueError("Input text cannot be empty")

    model = get_embedding_model()

    embedding = model.encode(
        text,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )

    if len(embedding) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSIONS} dimensions, "
            f"received {len(embedding)}"
        )

    return embedding.tolist()


def generate_incident_embedding(
    title: str,
    description: str,
    error_message: str = "",
    root_cause: str = "",
) -> list[float]:
    """Generate an embedding from combined incident information."""
    combined_text = "\n".join(
        part.strip()
        for part in [
            title,
            description,
            error_message,
            root_cause,
        ]
        if part and part.strip()
    )

    return generate_embedding(combined_text)
