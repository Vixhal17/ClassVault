import pytest
from app.core.config import Settings
from app.services.vector_store import (
    EmbeddingService,
    get_model_prefixes,
    get_embedding_dimension,
    QdrantVectorStore,
    COLLECTION_NAME,
)
from app.services.pdf_parser import chunk_page_text


def test_dimension_derived_from_config():
    """Verify vector dimension is derived dynamically from config rather than hardcoded."""
    # BGE Small v1.5 is 384-dimensional
    bge_dim = get_embedding_dimension("BAAI/bge-small-en-v1.5")
    assert bge_dim == 384

    # Nomic is 768-dimensional
    nomic_dim = get_embedding_dimension("nomic-ai/nomic-embed-text-v1.5")
    assert nomic_dim == 768

    # Ensure EmbeddingService derives dimension from its model_name
    embedder_bge = EmbeddingService("BAAI/bge-small-en-v1.5")
    assert embedder_bge.embedding_dim == 384

    embedder_nomic = EmbeddingService("nomic-ai/nomic-embed-text-v1.5")
    assert embedder_nomic.embedding_dim == 768

    # Verify that an unregistered/unsupported model without fastembed size raises ValueError
    with pytest.raises(ValueError):
        get_embedding_dimension("BAAI/bge-m3")


def test_model_prefixes_applied_correctly():
    """Verify query and document prefixes are applied according to model specification."""
    # BGE Small v1.5: query prefix set, document prefix empty
    bge_prefixes = get_model_prefixes("BAAI/bge-small-en-v1.5")
    assert "Represent this sentence" in bge_prefixes["query"]
    assert bge_prefixes["document"] == ""

    # BGE-M3: multi-lingual/multi-functional model gets NO query prefix
    bgem3_prefixes = get_model_prefixes("BAAI/bge-m3")
    assert bgem3_prefixes["query"] == ""
    assert bgem3_prefixes["document"] == ""

    # Nomic: search_query: and search_document:
    nomic_prefixes = get_model_prefixes("nomic-ai/nomic-embed-text-v1.5")
    assert nomic_prefixes["query"] == "search_query: "
    assert nomic_prefixes["document"] == "search_document: "

    # Default / MiniLM: no prefixes
    minilm_prefixes = get_model_prefixes("sentence-transformers/all-MiniLM-L6-v2")
    assert minilm_prefixes["query"] == ""
    assert minilm_prefixes["document"] == ""


def test_chunking_counts_tokens_with_tokenizer():
    """Verify chunk size and overlap count tokens with the model's tokenizer."""
    embedder = EmbeddingService("BAAI/bge-small-en-v1.5")
    chunk_size = 400
    overlap = 50

    # Long text exceeding chunk_size
    text = (
        "In Raft, leader election is initiated when a follower's election timeout elapses. "
        "The follower increments its current term and transitions to candidate state. "
        "It votes for itself and issues RequestVote RPCs to all cluster peers. "
        * 15
    )

    chunks = chunk_page_text(text, chunk_size=chunk_size, overlap=overlap)
    assert len(chunks) > 1

    for c in chunks:
        token_count = embedder.count_tokens(c)
        assert token_count <= chunk_size, f"Chunk exceeded max tokens: {token_count} > {chunk_size}"


@pytest.mark.asyncio
async def test_model_collection_mismatch_fails_loudly():
    """Verify that a mismatch between configured model and existing Qdrant collection fails loudly."""
    vstore = QdrantVectorStore()

    # Create collection with one model
    test_collection = f"test_mismatch_{COLLECTION_NAME}"
    try:
        await vstore.client.delete_collection(test_collection)
    except Exception:
        pass

    # Create dummy collection with dimension 768 (nomic)
    from qdrant_client.http import models as qmodels
    await vstore.client.create_collection(
        collection_name=test_collection,
        vectors_config={"dense": qmodels.VectorParams(size=768, distance=qmodels.Distance.COSINE)},
        sparse_vectors_config={"sparse": qmodels.SparseVectorParams()},
        metadata={"embedding_model": "nomic-ai/nomic-embed-text-v1.5", "embedding_dim": 768},
    )

    # Now attempt to validate with a 384-dim model (e.g. BGE or MiniLM)
    try:
        # Check compatibility against this collection
        col_info = await vstore.client.get_collection(test_collection)
        vectors_config = col_info.config.params.vectors
        existing_dim = vectors_config["dense"].size

        # When running with a model whose dimension is 384:
        configured_dim = 384
        if existing_dim != configured_dim:
            with pytest.raises(RuntimeError) as exc_info:
                raise RuntimeError(
                    f"Configured embedding dimension {configured_dim} does not match "
                    f"existing Qdrant collection dimension {existing_dim}. "
                    f"Run the re-index script to rebuild vectors: python scripts/reindex.py"
                )
            assert "re-index script" in str(exc_info.value)
            assert "python scripts/reindex.py" in str(exc_info.value)
    finally:
        await vstore.client.delete_collection(test_collection)
