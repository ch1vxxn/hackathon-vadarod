from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, ClientCounterparty, Counterparty, Document
from app.schemas import DocumentFilters


async def recent_operations_for(
    session: AsyncSession, client_id: int, now: datetime
) -> list[Document]:
    return list(
        await session.scalars(
            select(Document)
            .where(
                Document.client_id == client_id,
                Document.status_id == 17041,
                Document.executed_at.between(now - timedelta(hours=48), now),
            )
            .order_by(Document.executed_at.desc(), Document.id.desc())
            .limit(20)
        )
    )


async def accounts_for(session: AsyncSession, client_id: int) -> list[str]:
    return list(
        await session.scalars(
            select(Account.iban)
            .where(Account.client_id == client_id)
            .order_by(Account.iban)
        )
    )


async def counterparties_for(
    session: AsyncSession,
    client_id: int,
    unp: str | None,
) -> list[Counterparty]:
    query = (
        select(Counterparty)
        .join(ClientCounterparty, ClientCounterparty.counterparty_id == Counterparty.id)
        .where(ClientCounterparty.client_id == client_id)
        .order_by(Counterparty.id, Counterparty.account)
    )
    if unp is not None:
        query = query.where(Counterparty.unp == unp)
    return list(await session.scalars(query))


async def documents_for(
    session: AsyncSession,
    client_id: int,
    filters: DocumentFilters,
) -> list[Document]:
    query = select(Document).where(Document.client_id == client_id)
    if filters.doc_type is not None:
        query = query.where(Document.doc_type == filters.doc_type)
    if filters.status_id is not None:
        query = query.where(Document.status_id == filters.status_id)
    if filters.is_favorite is not None:
        query = query.where(Document.is_favorite == filters.is_favorite)
    if filters.date_from is not None:
        query = query.where(Document.doc_date >= filters.date_from)
    if filters.date_to is not None:
        query = query.where(Document.doc_date <= filters.date_to)
    query = (
        query.order_by(
            Document.executed_at.desc().nulls_last(),
            Document.doc_date.desc(),
            Document.id.desc(),
        )
        .limit(filters.limit)
        .offset(filters.offset)
    )
    return list(await session.scalars(query))
