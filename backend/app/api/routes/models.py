"""Read-only model registry and performance metadata."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DBSession

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.entities import User
from app.services.model_registry_service import models_payload

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def get_models(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    return models_payload(db)


@router.get("/performance")
def get_model_performance(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    return models_payload(db)
