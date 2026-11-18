"""
Repository root wrapper for backend reindexing script.
"""
import os
import sys

# Ensure backend is on sys.path
backend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "backend")
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import asyncio
from app.scripts.reindex import reindex_all if hasattr(sys.modules.get('app'), 'scripts') else None

if __name__ == "__main__":
    # Change cwd to backend directory for env file discovery
    os.chdir(backend_dir)
    from scripts.reindex import reindex_all
    asyncio.run(reindex_all())
