"""Buyer quote submission and enriched listing endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.schemas.quotes import BuyQuoteCreate, BuyQuoteOut, EnrichedBuyQuoteOut
from app.services import quote_enrichment_service, trading_service

router = APIRouter(prefix="/sell-events", tags=["quotes"])


@router.post(
    "/{event_id}/quotes",
    response_model=BuyQuoteOut,
    status_code=status.HTTP_201_CREATED,
)
async def submit_quote(
    event_id: str,
    payload: BuyQuoteCreate,
    db: AsyncSession = Depends(get_async_db),
) -> BuyQuoteOut:
    """Submit a buyer quote against an open sell event."""
    quote = await trading_service.submit_quote(db, event_id, payload)
    return BuyQuoteOut.model_validate(quote)


@router.get("/{event_id}/quotes", response_model=list[EnrichedBuyQuoteOut])
async def list_quotes(
    event_id: str,
    db: AsyncSession = Depends(get_async_db),
) -> list[EnrichedBuyQuoteOut]:
    """List quotes with itemized logistics breakdown and 7-day APMC benchmarks."""
    return await quote_enrichment_service.list_enriched_quotes_for_event(db, event_id)
