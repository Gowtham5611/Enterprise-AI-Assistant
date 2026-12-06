"""Datasets API for CSV/XLSX upload and Text-to-SQL querying."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from app.core.errors import AppError
from app.db.models import User
from app.deps import get_current_user
from app.services.llm.provider import get_helper_llm_provider
from app.services.sql.text_to_sql import (
    answer_data_question,
    list_accessible_datasets,
    register_tabular_dataset,
)

router = APIRouter(prefix="/datasets", tags=["datasets"])


class DatasetQueryRequest(BaseModel):
    """Natural-language query against accessible tabular datasets."""

    question: str = Field(min_length=2, max_length=1000)


@router.get("")
async def list_datasets(current_user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    """List tabular datasets accessible to the current user."""
    return list_accessible_datasets(current_user)


@router.post("/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    visibility: str = Form("company"),
    department: str = Form(""),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Upload a CSV or XLSX file as a queryable SQL dataset."""
    filename = file.filename or "dataset.csv"
    if not filename.lower().endswith((".csv", ".xlsx", ".xls")):
        raise AppError("Only CSV and XLSX files are supported as datasets")
    data = await file.read()
    ds_id = str(uuid.uuid4())
    return register_tabular_dataset(
        data,
        dataset_id=ds_id,
        filename=filename,
        owner_id=str(current_user.id),
        department=department or current_user.department,
        visibility=visibility,
    )


@router.post("/query")
async def query_datasets(
    payload: DatasetQueryRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Run Text-to-SQL against accessible datasets."""
    datasets = list_accessible_datasets(current_user)
    if not datasets:
        raise AppError("No accessible datasets found")
    llm = get_helper_llm_provider()
    res = await answer_data_question(payload.question, datasets, llm)
    if res is None:
        raise AppError("Could not generate a valid read-only SQL query for this question")
    return res
