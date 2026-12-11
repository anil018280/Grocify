from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents import router as agents_router
from app.api.routes import auth, blackboard, cart, health, meal_plan, nutrition, pantry, profile, recommendations
from app.core.config import settings
from app.mcp import router as mcp_router


app = FastAPI(title=settings.project_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix=settings.api_v1_prefix)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(pantry.router, prefix=settings.api_v1_prefix)
app.include_router(cart.router, prefix=settings.api_v1_prefix)
app.include_router(nutrition.router, prefix=settings.api_v1_prefix)
app.include_router(profile.router, prefix=settings.api_v1_prefix)
app.include_router(blackboard.router, prefix=settings.api_v1_prefix)
app.include_router(recommendations.router, prefix=settings.api_v1_prefix)
app.include_router(meal_plan.router, prefix=settings.api_v1_prefix)
app.include_router(agents_router)
app.include_router(mcp_router)
