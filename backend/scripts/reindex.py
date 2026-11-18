import asyncio
import sys
from sqlalchemy import select
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models.file import File, FileStatus
from app.services.storage import get_storage
from app.services.pdf_parser import extract_and_chunk_pdf
from app.services.vector_store import get_vector_store, COLLECTION_NAME
import redis.asyncio as aioredis


async def reindex_all():
    settings = get_settings()
    print("=" * 70)
    print("ClassVault Vector Re-indexing Utility")
    print(f"Target Embedding Model: {settings.EMBEDDING_MODEL}")
    print(f"Chunk Size (tokens):    {settings.CHUNK_SIZE}")
    print(f"Chunk Overlap (tokens): {settings.CHUNK_OVERLAP}")
    print("=" * 70)

    vstore = get_vector_store()
    storage = get_storage()
    r = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

    # 1. Drop existing Qdrant collection
    print(f"\nDropping existing Qdrant collection '{COLLECTION_NAME}'...")
    try:
        await vstore.client.delete_collection(COLLECTION_NAME)
        print("Collection dropped successfully.")
    except Exception as e:
        print(f"Note on drop collection: {e}")

    # Reset initialization flag so ensure_collection creates clean new schema
    vstore._initialized = False

    # 2. Re-create collection with current model and dimension
    print(f"Creating fresh collection with model '{vstore.model_name}' (dimension {vstore.embedding_dim})...")
    await vstore.ensure_collection()
    print("Fresh collection initialized.")

    # 3. Retrieve all active non-deleted files
    async with AsyncSessionLocal() as session:
        stmt = select(File).where(File.deleted_at.is_(None))
        result = await session.execute(stmt)
        files = result.scalars().all()
        print(f"\nFound {len(files)} active files to re-index.")

        reindexed_count = 0
        total_chunks = 0
        course_ids = set()

        for f in files:
            print(f"Processing file {f.id} ({f.original_name})...", end=" ")
            try:
                pdf_bytes = await storage.get_pdf_bytes(f.storage_key)
                page_count, chunks = extract_and_chunk_pdf(
                    pdf_bytes=pdf_bytes,
                    course_id=str(f.course_id),
                    unit_id=str(f.unit_id),
                    file_id=str(f.id),
                    file_name=f.original_name,
                )
                upserted = await vstore.upsert_chunks(
                    course_id=str(f.course_id),
                    unit_id=str(f.unit_id),
                    file_id=str(f.id),
                    file_name=f.original_name,
                    chunks=chunks,
                )
                f.status = FileStatus.READY
                f.page_count = page_count
                f.error_msg = None
                await session.commit()

                total_chunks += upserted
                reindexed_count += 1
                course_ids.add(str(f.course_id))
                print(f"OK ({upserted} chunks, {page_count} pages)")
            except Exception as e:
                print(f"FAILED: {e}")
                f.status = FileStatus.FAILED
                f.error_msg = f"Reindex error: {e}"
                await session.commit()

        # Invalidate course versions in Redis
        for cid in course_ids:
            try:
                await r.incr(f"course_version:{cid}")
            except Exception:
                pass

    await r.aclose()
    print("\n" + "=" * 70)
    print(f"Re-indexing complete: {reindexed_count}/{len(files)} files re-indexed ({total_chunks} total chunks).")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(reindex_all())
