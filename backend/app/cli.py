import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import jwt
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import get_settings
from app.legal_corpus import CORPUS_PATH, Corpus, activate
from app.models import (
    Account,
    Client,
    ClientCounterparty,
    Conversation,
    Counterparty,
    Document,
    PaymentDecision,
    PaymentDraft,
    PaymentSmsChallenge,
)
from app.payment_sms import challenge_code, payment_phone
from app.payment_workflow import PENDING
from app.schemas import BankFixture, FixtureClient

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "bank.json"
FIXTURE_LOCK = 354318


def read_fixture() -> BankFixture:
    return BankFixture.model_validate_json(FIXTURE_PATH.read_bytes())


async def load_corpus(corpus: Corpus) -> str:
    engine = create_async_engine(get_settings().database_url, hide_parameters=True)
    try:
        async with async_sessionmaker(engine)() as session:
            return await activate(session, corpus)
    finally:
        await engine.dispose()


async def seed_demo_accounts(
    session: AsyncSession, owner: int, accounts: set[str]
) -> None:
    await session.execute(
        insert(Account)
        .values(
            [
                {"client_id": owner, "iban": iban, "currency_code": "933", "balance": 0}
                for iban in sorted(accounts)
            ]
        )
        .on_conflict_do_nothing()
    )


async def load_fixture(
    mode: Literal["seed", "reset"], fixture: BankFixture, *, full: bool = False
) -> None:
    engine = create_async_engine(get_settings().database_url, hide_parameters=True)
    try:
        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {
                    "key": FIXTURE_LOCK,
                },
            )
            if mode == "seed" and await session.scalar(select(Client.id).limit(1)):
                for fixture_client in fixture.clients:
                    client = await session.get(Client, fixture_client.id)
                    demo = fixture_client.demo_disbursements
                    if client is None or demo is None:
                        continue
                    previous = FixtureClient.model_validate(
                        client.profile
                    ).demo_disbursements
                    if previous is not None:
                        employee_accounts = {
                            row.name: row.iban for row in previous.payroll
                        }
                        demo = demo.model_copy(
                            update={
                                "payroll": [
                                    row.model_copy(
                                        update={"iban": employee_accounts[row.name]}
                                    )
                                    if row.name in employee_accounts
                                    else row
                                    for row in demo.payroll
                                ],
                                "tax": previous.tax or demo.tax,
                            }
                        )
                    client.profile = {
                        **client.profile,
                        "demo_disbursements": demo.model_dump(mode="json"),
                    }
                    await seed_demo_accounts(session, fixture_client.id, demo.accounts)
                return
            if mode == "reset":
                if full:
                    await session.execute(delete(Conversation))
                elif await session.scalar(select(PaymentDecision.id).limit(1)):
                    raise ValueError(
                        "Для сброса после платёжных решений остановите API и используйте reset --all."
                    )
                for table in (
                    PaymentSmsChallenge,
                    Document,
                    ClientCounterparty,
                    Account,
                    Counterparty,
                    Client,
                ):
                    await session.execute(delete(table))

            session.add_all(
                Client(id=client.id, profile=client.model_dump(mode="json"))
                for client in fixture.clients
            )
            session.add_all(
                Counterparty(
                    id=item.counterparty_id,
                    account=item.account,
                    name=item.name,
                    unp=item.unp,
                    profile=item.model_dump(),
                )
                for item in fixture.counterparties
            )
            await session.flush()

            for fixture_client in fixture.clients:
                if fixture_client.demo_disbursements:
                    await seed_demo_accounts(
                        session,
                        fixture_client.id,
                        fixture_client.demo_disbursements.accounts,
                    )

            balances = {
                (row.client_id, row.iban): row.balance for row in fixture.balances
            }
            accounts = {
                (client.id, iban)
                for client in fixture.clients
                for iban in client.accounts
            }
            session.add_all(
                Account(
                    client_id=client_id,
                    iban=iban,
                    currency_code="933",
                    balance=balances.get((client_id, iban)),
                )
                for client_id, iban in sorted(accounts | balances.keys())
            )
            session.add_all(
                ClientCounterparty(
                    client_id=link.client_id, counterparty_id=link.counterparty_id
                )
                for link in fixture.links
            )
            for row in fixture.documents:
                doc = row.document
                requisites = doc.requisites()
                session.add(
                    Document(
                        id=doc.id,
                        client_id=row.client_id,
                        doc_type=doc.docType,
                        status_id=doc.status.id,
                        is_favorite=doc.isFavorite,
                        doc_date=requisites.doc_date,
                        executed_at=requisites.executed_at,
                        amount=requisites.amount,
                        payload=doc.model_dump(),
                    )
                )
    finally:
        await engine.dispose()


async def read_sms(client_id: int) -> str:
    settings = get_settings()
    if settings.bubi_sms_mode != "demo":
        raise ValueError("Входящие SMS доступны только в деморежиме.")
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        async with async_sessionmaker(engine)() as session:
            now = datetime.now(UTC)
            row = await session.scalar(
                select(PaymentSmsChallenge)
                .join(PaymentDraft, PaymentDraft.id == PaymentSmsChallenge.draft_id)
                .where(PaymentSmsChallenge.owner_id == client_id)
                .order_by(
                    PaymentSmsChallenge.created_at.desc(), PaymentSmsChallenge.id.desc()
                )
                .limit(1)
            )
            if row is not None and not row.consumed and row.expires_at > now:
                draft = await session.get(PaymentDraft, row.draft_id)
                if (
                    draft is not None
                    and draft.status == PENDING
                    and draft.version == row.version
                ):
                    phone = payment_phone(await session.get(Client, client_id))
                    return f"Тестовое SMS на {phone}. Код {challenge_code(row)}"
            raise ValueError("У клиента нет действующего тестового SMS.")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Управление локальными демоданными BUBI"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed")
    reset = commands.add_parser("reset")
    reset.add_argument("--all", action="store_true")
    legal = commands.add_parser("legal-load")
    legal.add_argument("--file", type=Path, default=CORPUS_PATH)
    token = commands.add_parser("token")
    token.add_argument("client_id", type=int)
    sms = commands.add_parser("sms-inbox")
    sms.add_argument("client_id", type=int)
    args = parser.parse_args()
    if args.command == "token":
        settings = get_settings()
        if not 0 < args.client_id <= 2**63 - 1:
            parser.error("Укажите положительный ID клиента в диапазоне int64.")
        if len(settings.bank_jwt_secret.get_secret_value().encode()) < 32:
            parser.error("BANK_JWT_SECRET должен содержать не менее 32 байт.")
        print(
            jwt.encode(
                {
                    "sub": str(args.client_id),
                    "exp": datetime.now(UTC) + timedelta(hours=12),
                },
                settings.bank_jwt_secret.get_secret_value(),
                algorithm="HS256",
            )
        )
    elif args.command == "sms-inbox":
        try:
            print(asyncio.run(read_sms(args.client_id)))
        except ValueError as error:
            parser.error(str(error))
    elif args.command == "legal-load":
        try:
            corpus = Corpus.model_validate_json(args.file.read_bytes())
            version = asyncio.run(load_corpus(corpus))
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Активный корпус {version}, фрагментов: {len(corpus.fragments)}")
    else:
        try:
            asyncio.run(
                load_fixture(
                    args.command, read_fixture(), full=getattr(args, "all", False)
                )
            )
        except ValueError as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
