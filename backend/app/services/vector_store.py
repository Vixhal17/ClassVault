from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple
import uuid
from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qmodels

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()

COLLECTION_NAME = "classvault_chunks"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"

# Mapping of model-specific query and document prefixes
MODEL_PREFIX_MAPPING: Dict[str, Dict[str, str]] = {
    # BAAI English retrieval models require query instruction prefix
    "BAAI/bge-small-en-v1.5": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    "BAAI/bge-small-en": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    "BAAI/bge-base-en-v1.5": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    "BAAI/bge-base-en": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    "BAAI/bge-large-en-v1.5": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    "BAAI/bge-large-en": {
        "query": "Represent this sentence for searching relevant passages: ",
        "document": "",
    },
    # BGE-M3 is multi-lingual/multi-functional and does NOT use a query instruction prefix
    "BAAI/bge-m3": {
        "query": "",
        "document": "",
    },
    # Nomic models require search_query: and search_document: prefixes
    "nomic-ai/nomic-embed-text-v1.5": {
        "query": "search_query: ",
        "document": "search_document: ",
    },
    "nomic-ai/nomic-embed-text-v1": {
        "query": "search_query: ",
        "document": "search_document: ",
    },
}


def resolve_model_name(model_name: str) -> str:
    """Normalize model name aliases to canonical fastembed identifiers."""
    if not model_name:
        return "BAAI/bge-small-en-v1.5"
    if model_name == "all-MiniLM-L6-v2":
        return "sentence-transformers/all-MiniLM-L6-v2"
    return model_name


def get_model_prefixes(model_name: str) -> Dict[str, str]:
    """Retrieve retrieval query and document prefixes for a given embedding model."""
    canonical = resolve_model_name(model_name)

    # 1. Exact match on canonical model name
    if canonical in MODEL_PREFIX_MAPPING:
        return MODEL_PREFIX_MAPPING[canonical]

    # 2. Case-insensitive exact match
    lower_name = canonical.lower()
    for key, prefixes in MODEL_PREFIX_MAPPING.items():
        if key.lower() == lower_name:
            return prefixes

    # 3. Explicit exception for bge-m3 (ensure no query prefix)
    if "bge-m3" in lower_name:
        return {"query": "", "document": ""}

    # 4. English BGE models require query instruction prefix
    if "bge-" in lower_name and ("-en" in lower_name or "small" in lower_name or "base" in lower_name or "large" in lower_name):
        return {
            "query": "Represent this sentence for searching relevant passages: ",
            "document": "",
        }

    # 5. Nomic embedding family
    if "nomic" in lower_name:
        return {
            "query": "search_query: ",
            "document": "search_document: ",
        }

    return {"query": "", "document": ""}


def get_embedding_dimension(model_name: str) -> int:
    """
    Derive embedding vector dimension dynamically from the fastembed model definition.
    No hardcoded dimension fallbacks are retained; dimensions must be reported by fastembed.
    """
    canonical = resolve_model_name(model_name)
    try:
        from fastembed import TextEmbedding
        dim = TextEmbedding.get_embedding_size(canonical)
        if dim:
            return dim
    except Exception as e:
        raise ValueError(f"Could not determine embedding dimension for model '{model_name}' ({canonical}): {e}")

    raise ValueError(f"fastembed returned None for embedding dimension of model '{model_name}' ({canonical}).")


class DocumentChunk(BaseModel):
    chunk_index: int
    text: str
    page: int
    file_id: str
    file_name: str
    unit_id: str
    course_id: str


class SearchResult(BaseModel):
    chunk_id: str
    text: str
    score: float
    page: int
    file_id: str
    file_name: str
    unit_id: str
    course_id: str


class BaseVectorStore(ABC):
    @abstractmethod
    async def ensure_collection(self) -> None:
        """Ensure collection/index exists with appropriate schema."""
        pass

    @abstractmethod
    async def upsert_chunks(
        self,
        course_id: str,
        unit_id: str,
        file_id: str,
        file_name: str,
        chunks: List[DocumentChunk],
    ) -> int:
        """Embed and upsert document chunks."""
        pass

    @abstractmethod
    async def delete_file_chunks(self, file_id: str) -> None:
        """Delete all chunks belonging to a file."""
        pass

    @abstractmethod
    async def search(
        self,
        course_id: str,
        query: str,
        top_k: int = 8,
        unit_id: Optional[str] = None,
        mode: str = "hybrid",
    ) -> List[SearchResult]:
        """Search relevant chunks for a question. Mode can be 'hybrid', 'dense', or 'bm25'."""
        pass


class EmbeddingService:
    """Manages dense and sparse embedding models using fastembed."""

    _instance = None
    _dense_model = None
    _sparse_model = None
    _model_name = None

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = resolve_model_name(model_name or settings.EMBEDDING_MODEL)
        self.prefixes = get_model_prefixes(self.model_name)
        self.embedding_dim = get_embedding_dimension(self.model_name)

    @classmethod
    def get_instance(cls, model_name: Optional[str] = None):
        target = resolve_model_name(model_name or settings.EMBEDDING_MODEL)
        if cls._instance is None or cls._instance.model_name != target:
            cls._instance = cls(target)
        return cls._instance

    def _get_dense_model(self):
        if self._dense_model is None or self._model_name != self.model_name:
            from fastembed import TextEmbedding

            providers = None
            try:
                import onnxruntime as ort

                available = ort.get_available_providers()
                if "CUDAExecutionProvider" in available:
                    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            except Exception:
                providers = None

            if providers:
                self._dense_model = TextEmbedding(model_name=self.model_name, providers=providers)
            else:
                self._dense_model = TextEmbedding(model_name=self.model_name)
            self._model_name = self.model_name
        return self._dense_model

    def _get_sparse_model(self):
        if self._sparse_model is None:
            from fastembed import SparseTextEmbedding

            self._sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
        return self._sparse_model

    def get_tokenizer(self):
        """Retrieve the native tokenizer for token counting without truncation."""
        model = self._get_dense_model()
        if hasattr(model, "model") and hasattr(model.model, "tokenizer"):
            tok = model.model.tokenizer
            tok.no_truncation()
            return tok
        # Initialize inner model if needed
        list(model.embed([""]))
        tok = model.model.tokenizer
        tok.no_truncation()
        return tok

    def count_tokens(self, text: str) -> int:
        """Count exact tokens using the active model's native tokenizer."""
        if not text:
            return 0
        tokenizer = self.get_tokenizer()
        return len(tokenizer.encode(text, add_special_tokens=False).ids)

    def embed_dense(self, texts: List[str]) -> List[List[float]]:
        """Embed document chunks, applying document prefix if required."""
        model = self._get_dense_model()
        doc_prefix = self.prefixes.get("document", "")
        if doc_prefix:
            prefixed = [f"{doc_prefix}{t}" for t in texts]
        else:
            prefixed = texts
        return [vec.tolist() for vec in model.embed(prefixed)]

    def embed_dense_query(self, query: str) -> List[float]:
        """Embed search query, applying model retrieval prefix instruction."""
        model = self._get_dense_model()
        query_prefix = self.prefixes.get("query", "")
        prefixed = f"{query_prefix}{query}" if query_prefix else query
        return list(model.embed([prefixed]))[0].tolist()

    def embed_sparse(self, texts: List[str]) -> List[Dict[str, Any]]:
        model = self._get_sparse_model()
        results = []
        for sparse in model.embed(texts):
            results.append({
                "indices": sparse.indices.tolist(),
                "values": sparse.values.tolist(),
            })
        return results


class QdrantVectorStore(BaseVectorStore):
    def __init__(self, url: Optional[str] = None):
        self.url = url or settings.QDRANT_URL
        self.client = AsyncQdrantClient(self.url, check_compatibility=False)
        self.embedder = EmbeddingService.get_instance()
        self._initialized = False

    @property
    def model_name(self) -> str:
        return self.embedder.model_name

    @property
    def embedding_dim(self) -> int:
        return self.embedder.embedding_dim

    async def ensure_collection(self) -> None:
        if self._initialized:
            return

        collections = await self.client.get_collections()
        existing_names = [c.name for c in collections.collections]

        if COLLECTION_NAME in existing_names:
            col_info = await self.client.get_collection(COLLECTION_NAME)
            vectors_config = col_info.config.params.vectors
            if isinstance(vectors_config, dict) and DENSE_VECTOR_NAME in vectors_config:
                existing_dim = vectors_config[DENSE_VECTOR_NAME].size
            elif hasattr(vectors_config, "size"):
                existing_dim = vectors_config.size
            else:
                existing_dim = None

            if existing_dim is not None and existing_dim != self.embedding_dim:
                raise RuntimeError(
                    f"Configured embedding dimension {self.embedding_dim} for model '{self.model_name}' "
                    f"does not match existing Qdrant collection dimension {existing_dim}. "
                    f"Run the re-index script to rebuild vectors: python scripts/reindex.py"
                )

            # Check collection metadata or sample point for model name compatibility
            col_meta = getattr(col_info.config, "metadata", None) or {}
            existing_model = col_meta.get("embedding_model")

            if not existing_model:
                # Inspect payload of an existing point
                scroll_res = await self.client.scroll(
                    collection_name=COLLECTION_NAME,
                    limit=1,
                    with_payload=True,
                )
                points, _ = scroll_res
                if points:
                    payload = points[0].payload or {}
                    existing_model = payload.get("embedding_model") or "sentence-transformers/all-MiniLM-L6-v2"

            if existing_model and existing_model != self.model_name:
                raise RuntimeError(
                    f"Configured embedding model '{self.model_name}' does not match existing collection model "
                    f"'{existing_model}'. Run the re-index script to rebuild vectors: python scripts/reindex.py"
                )
        else:
            logger.info(
                f"Creating Qdrant collection '{COLLECTION_NAME}' for model '{self.model_name}' "
                f"with {self.embedding_dim}-dim dense and sparse vectors..."
            )
            await self.client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config={
                    DENSE_VECTOR_NAME: qmodels.VectorParams(
                        size=self.embedding_dim,
                        distance=qmodels.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    SPARSE_VECTOR_NAME: qmodels.SparseVectorParams()
                },
                metadata={
                    "embedding_model": self.model_name,
                    "embedding_dim": self.embedding_dim,
                },
            )

            # Create payload indices for fast filtering by course_id, unit_id, and file_id
            await self.client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="course_id",
                field_schema=qmodels.PayloadSchemaType.KEYWORD,
            )
            await self.client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="file_id",
                field_schema=qmodels.PayloadSchemaType.KEYWORD,
            )
            await self.client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="unit_id",
                field_schema=qmodels.PayloadSchemaType.KEYWORD,
            )

        self._initialized = True

    async def upsert_chunks(
        self,
        course_id: str,
        unit_id: str,
        file_id: str,
        file_name: str,
        chunks: List[DocumentChunk],
    ) -> int:
        if not chunks:
            return 0

        await self.ensure_collection()

        texts = [chunk.text for chunk in chunks]
        dense_embeddings = self.embedder.embed_dense(texts)
        sparse_embeddings = self.embedder.embed_sparse(texts)

        points = []
        for i, chunk in enumerate(chunks):
            # Deterministic UUID per chunk
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{file_id}_{chunk.chunk_index}"))
            sparse_dict = sparse_embeddings[i]

            points.append(
                qmodels.PointStruct(
                    id=point_id,
                    vector={
                        DENSE_VECTOR_NAME: dense_embeddings[i],
                        SPARSE_VECTOR_NAME: qmodels.SparseVector(
                            indices=sparse_dict["indices"],
                            values=sparse_dict["values"],
                        ),
                    },
                    payload={
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                        "page": chunk.page,
                        "file_id": file_id,
                        "file_name": file_name,
                        "unit_id": unit_id,
                        "course_id": course_id,
                        "embedding_model": self.model_name,
                        "embedding_dim": self.embedding_dim,
                    },
                )
            )

        # Batch upsert
        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            await self.client.upsert(
                collection_name=COLLECTION_NAME,
                points=batch,
                wait=True,
            )

        return len(points)

    async def delete_file_chunks(self, file_id: str) -> None:
        await self.ensure_collection()
        await self.client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=qmodels.FilterSelector(
                filter=qmodels.Filter(
                    must=[
                        qmodels.FieldCondition(
                            key="file_id",
                            match=qmodels.MatchValue(value=str(file_id)),
                        )
                    ]
                )
            ),
            wait=True,
        )

    async def count_file_chunks(self, file_id: str) -> int:
        await self.ensure_collection()
        res = await self.client.count(
            collection_name=COLLECTION_NAME,
            count_filter=qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="file_id",
                        match=qmodels.MatchValue(value=str(file_id)),
                    )
                ]
            ),
            exact=True,
        )
        return res.count

    async def search(
        self,
        course_id: str,
        query: str,
        top_k: int = 8,
        unit_id: Optional[str] = None,
        mode: str = "hybrid",
    ) -> List[SearchResult]:
        await self.ensure_collection()

        # Build filter conditions
        must_conditions = [
            qmodels.FieldCondition(
                key="course_id",
                match=qmodels.MatchValue(value=str(course_id)),
            )
        ]
        if unit_id:
            must_conditions.append(
                qmodels.FieldCondition(
                    key="unit_id",
                    match=qmodels.MatchValue(value=str(unit_id)),
                )
            )
        query_filter = qmodels.Filter(must=must_conditions)

        # Embed query with model-specific prefix
        dense_query = self.embedder.embed_dense_query(query)
        sparse_query = self.embedder.embed_sparse([query])[0]

        if mode == "dense":
            resp = await self.client.query_points(
                collection_name=COLLECTION_NAME,
                query=dense_query,
                using=DENSE_VECTOR_NAME,
                query_filter=query_filter,
                limit=top_k,
            )
            points = resp.points
        elif mode in ("bm25", "sparse"):
            resp = await self.client.query_points(
                collection_name=COLLECTION_NAME,
                query=qmodels.SparseVector(
                    indices=sparse_query["indices"],
                    values=sparse_query["values"],
                ),
                using=SPARSE_VECTOR_NAME,
                query_filter=query_filter,
                limit=top_k,
            )
            points = resp.points
        elif settings.RAG_HYBRID_ENABLED:
            # Hybrid search via prefetch + reciprocal rank fusion (RRF)
            try:
                response = await self.client.query_points(
                    collection_name=COLLECTION_NAME,
                    prefetch=[
                        qmodels.Prefetch(
                            query=dense_query,
                            using=DENSE_VECTOR_NAME,
                            filter=query_filter,
                            limit=top_k * 2,
                        ),
                        qmodels.Prefetch(
                            query=qmodels.SparseVector(
                                indices=sparse_query["indices"],
                                values=sparse_query["values"],
                            ),
                            using=SPARSE_VECTOR_NAME,
                            filter=query_filter,
                            limit=top_k * 2,
                        ),
                    ],
                    query=qmodels.FusionQuery(fusion=qmodels.Fusion.RRF),
                    limit=top_k,
                )
                points = response.points
            except Exception as e:
                logger.warning(f"Hybrid query_points fallback to dense search: {e}")
                resp = await self.client.query_points(
                    collection_name=COLLECTION_NAME,
                    query=dense_query,
                    using=DENSE_VECTOR_NAME,
                    query_filter=query_filter,
                    limit=top_k,
                )
                points = resp.points
        else:
            resp = await self.client.query_points(
                collection_name=COLLECTION_NAME,
                query=dense_query,
                using=DENSE_VECTOR_NAME,
                query_filter=query_filter,
                limit=top_k,
            )
            points = resp.points

        results = []
        for pt in points:
            payload = pt.payload or {}
            results.append(
                SearchResult(
                    chunk_id=str(pt.id),
                    text=payload.get("text", ""),
                    score=float(pt.score) if hasattr(pt, "score") and pt.score is not None else 0.0,
                    page=payload.get("page", 1),
                    file_id=payload.get("file_id", ""),
                    file_name=payload.get("file_name", ""),
                    unit_id=payload.get("unit_id", ""),
                    course_id=payload.get("course_id", ""),
                )
            )
        return results


class FakeVectorStore(BaseVectorStore):
    """In-memory mock vector store for unit tests without Qdrant."""

    def __init__(self, model_name: Optional[str] = None):
        self.chunks: Dict[str, DocumentChunk] = {}
        self.embedder = EmbeddingService.get_instance(model_name)

    @property
    def model_name(self) -> str:
        return self.embedder.model_name

    @property
    def embedding_dim(self) -> int:
        return self.embedder.embedding_dim

    async def ensure_collection(self) -> None:
        pass

    async def upsert_chunks(
        self,
        course_id: str,
        unit_id: str,
        file_id: str,
        file_name: str,
        chunks: List[DocumentChunk],
    ) -> int:
        for chunk in chunks:
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{file_id}_{chunk.chunk_index}"))
            self.chunks[chunk_id] = chunk
        return len(chunks)

    async def delete_file_chunks(self, file_id: str) -> None:
        self.chunks = {k: v for k, v in self.chunks.items() if v.file_id != str(file_id)}

    async def search(
        self,
        course_id: str,
        query: str,
        top_k: int = 8,
        unit_id: Optional[str] = None,
        mode: str = "hybrid",
    ) -> List[SearchResult]:
        results = []
        for cid, chunk in self.chunks.items():
            if chunk.course_id != str(course_id):
                continue
            if unit_id and chunk.unit_id != str(unit_id):
                continue
            # Simple substring matching score for mock
            score = 1.0 if any(w.lower() in chunk.text.lower() for w in query.split()) else 0.1
            results.append(
                SearchResult(
                    chunk_id=cid,
                    text=chunk.text,
                    score=score,
                    page=chunk.page,
                    file_id=chunk.file_id,
                    file_name=chunk.file_name,
                    unit_id=chunk.unit_id,
                    course_id=chunk.course_id,
                )
            )
        results.sort(key=lambda x: x.score, reverse=True)
        return results[:top_k]


# Singleton instance
vector_store: BaseVectorStore = QdrantVectorStore()


def get_vector_store() -> BaseVectorStore:
    return vector_store
