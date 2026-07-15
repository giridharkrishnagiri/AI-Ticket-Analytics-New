from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.inventory import router as inventory_router
from app.api.mappings import router as mappings_router
from app.api.normalization import router as normalization_router
from app.api.projects import router as projects_router
from app.api.uploads import router as uploads_router

api_routers = (
    health_router,
    inventory_router,
    mappings_router,
    normalization_router,
    projects_router,
    uploads_router,
)

api_router = APIRouter()
for router in api_routers:
    api_router.routes.extend(router.routes)
