"""The imported Koinly tax history (see networth/koinly.py)."""
from fastapi import APIRouter

from networth import koinly


def router(store):
  api = APIRouter()

  @api.get('/api/koinly')
  async def overview():
    return koinly.overview(store)

  return api
