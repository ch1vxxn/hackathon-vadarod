import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SourceRole = Literal[
    "filing", "payment", "rollover", "calendar", "guidance", "document"
]
IpTopic = Literal[
    "tax_obligation",
    "tax_nonpayment",
    "tax_regime",
    "registration",
    "closure",
    "allowed_activity",
    "social_contributions",
    "employment",
    "cash_register",
    "accounting",
]
CORPUS_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "legal.json"
OFFICIAL_HOSTS = {
    "etalonline.by",
    "pravo.by",
    "nalog.gov.by",
    "mintrud.gov.by",
    "government.by",
}


def _digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class Fragment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sourceId: str = Field(pattern=r"^[a-z0-9-]+$")
    act: str = Field(min_length=1)
    title: str = Field(min_length=1)
    article: str | None
    point: str | None
    url: HttpUrl
    type: Literal["normative", "ministry_clarification", "charter"]
    role: SourceRole
    validFrom: date
    validTo: date
    checkedAt: date
    excerpt: str = Field(min_length=1, max_length=1500)
    searchText: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    ipTopic: IpTopic | None = None
    nominalDay: int | None = Field(default=None, ge=1, le=28)
    workingDays: dict[date, bool] | None = None
    versionHash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_fragment(self) -> Self:
        hosts = {"www.sber-bank.by"} if self.type == "charter" else OFFICIAL_HOSTS
        if self.url.scheme != "https" or self.url.host not in hosts:
            raise ValueError("Источник должен вести на официальный домен по HTTPS.")
        if self.validFrom > self.validTo:
            raise ValueError("Интервал действия источника некорректен.")
        if self.ipTopic is not None and (
            self.role != "document"
            or self.type != "normative"
            or self.url.host != "pravo.by"
        ):
            raise ValueError("Нормы для ИП принимаются только с pravo.by.")
        if self.role == "document":
            if not (self.article or self.point) or (
                self.page is None and self.ipTopic is None
            ):
                raise ValueError("Для выдержки укажите страницу и статью или пункт.")
        elif self.page is not None or self.type == "charter" or len(self.excerpt) > 450:
            raise ValueError("Неверные метаданные фрагмента налогового корпуса.")
        if (self.role in {"filing", "payment"}) != (self.nominalDay is not None):
            raise ValueError(
                "Базовое число месяца требуется только для срока подачи или уплаты."
            )
        if self.role == "calendar":
            if not self.workingDays or any(
                not self.validFrom <= day <= self.validTo for day in self.workingDays
            ):
                raise ValueError(
                    "Календарь должен содержать проверенные даты в своём интервале."
                )
        elif self.workingDays is not None:
            raise ValueError("Рабочие дни допустимы только для календаря.")
        excluded = {"versionHash", "page"} if self.page is None else {"versionHash"}
        if self.ipTopic is None:
            excluded.add("ipTopic")
        if _digest(self.model_dump(mode="json", exclude=excluded)) != self.versionHash:
            raise ValueError(f"Хеш фрагмента {self.sourceId} не совпадает.")
        return self


class Corpus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fragments: list[Fragment] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_corpus(self) -> Self:
        if len({fragment.sourceId for fragment in self.fragments}) != len(
            self.fragments
        ):
            raise ValueError("sourceId должны быть уникальны в версии корпуса.")
        rules = [fragment for fragment in self.fragments if fragment.role != "document"]
        if {fragment.role for fragment in rules} != {
            "filing",
            "payment",
            "rollover",
            "calendar",
            "guidance",
        }:
            raise ValueError("Корпус должен содержать нормы, календарь и разъяснение.")
        windows: dict[SourceRole, date] = {}
        for fragment in sorted(rules, key=lambda item: item.validFrom):
            previous = windows.get(fragment.role)
            if previous and fragment.validFrom <= previous:
                raise ValueError(f"Пересекающиеся редакции для роли {fragment.role}.")
            windows[fragment.role] = fragment.validTo
        editions: dict[tuple[str, str], tuple[date, date]] = {}
        for fragment in self.fragments:
            if fragment.role == "document":
                key = (fragment.act, fragment.title)
                start, end = editions.get(key, (fragment.validFrom, fragment.validTo))
                editions[key] = (
                    min(start, fragment.validFrom),
                    max(end, fragment.validTo),
                )
        previous_end: dict[str, date] = {}
        for (act, _), (start, end) in sorted(
            editions.items(), key=lambda edition: edition[1]
        ):
            if act in previous_end and start <= previous_end[act]:
                raise ValueError(f"Пересекающиеся редакции документа {act}.")
            previous_end[act] = end
        return self

    @property
    def version(self) -> str:
        return _digest(
            [
                fragment.versionHash
                for fragment in sorted(self.fragments, key=lambda item: item.sourceId)
            ]
        )


async def activate(session: AsyncSession, corpus: Corpus) -> str:
    version = corpus.version
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(354319)"))
        exists = await session.scalar(
            text("SELECT version FROM legal_corpus_versions WHERE version = :version"),
            {"version": version},
        )
        if not exists:
            await session.execute(
                text("INSERT INTO legal_corpus_versions (version) VALUES (:version)"),
                {"version": version},
            )
            await session.execute(
                text(
                    "INSERT INTO legal_fragments "
                    "(version, source_id, valid_from, valid_to, search_text, payload) "
                    "VALUES (:version, :source, :valid_from, :valid_to, :search_text, CAST(:payload AS jsonb))"
                ),
                [
                    {
                        "version": version,
                        "source": item.sourceId,
                        "valid_from": item.validFrom,
                        "valid_to": item.validTo,
                        "search_text": item.searchText,
                        "payload": item.model_dump_json(),
                    }
                    for item in corpus.fragments
                ],
            )
        await session.execute(
            text(
                "INSERT INTO legal_corpus_active (id, version) VALUES (1, :version) "
                "ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version"
            ),
            {"version": version},
        )
    return version


async def active_version(session: AsyncSession) -> str | None:
    value = await session.scalar(
        text("SELECT version FROM legal_corpus_active WHERE id = 1")
    )
    return str(value) if value is not None else None


async def retrieve(
    session: AsyncSession,
    version: str,
    applicable: date,
    calendar_date: date,
) -> list[Fragment]:
    rows = await session.scalars(
        text(
            "WITH candidates AS ("
            " SELECT payload, source_id, ts_rank(to_tsvector('russian', search_text), "
            " to_tsquery('russian', 'декларация | уплата | перенос | календарь')) AS rank"
            " FROM legal_fragments WHERE version = :version"
            " AND payload->>'role' <> 'document'"
            " AND CASE WHEN payload->>'role' = 'calendar'"
            " THEN :calendar_date BETWEEN valid_from AND valid_to"
            " ELSE :applicable BETWEEN valid_from AND valid_to END"
            " AND to_tsvector('russian', search_text) @@"
            " to_tsquery('russian', 'декларация | уплата | перенос | календарь')"
            ") SELECT payload FROM candidates ORDER BY rank DESC, source_id LIMIT 5"
        ),
        {"version": version, "applicable": applicable, "calendar_date": calendar_date},
    )
    return [Fragment.model_validate(row) for row in rows]


async def retrieve_document(
    session: AsyncSession,
    version: str,
    act: str,
    applicable: date,
    *,
    article: str | None,
    point: str | None,
    keywords: str,
) -> list[Fragment]:
    rows = await session.scalars(
        text(
            """
            WITH question AS (
                SELECT plainto_tsquery('russian', :keywords) AS query
            )
            SELECT payload
            FROM legal_fragments CROSS JOIN question
            WHERE version = :version
              AND payload->>'role' = 'document'
              AND payload->>'act' = :act
              AND :applicable BETWEEN valid_from AND valid_to
              AND (CAST(:article AS text) IS NULL OR payload->>'article' = :article)
              AND (CAST(:point AS text) IS NULL OR payload->>'point' = :point)
              AND (
                  CAST(:article AS text) IS NOT NULL OR CAST(:point AS text) IS NOT NULL
                  OR to_tsvector('russian', search_text) @@ query
              )
            ORDER BY ts_rank(to_tsvector('russian', search_text), query) DESC,
                     source_id
            LIMIT 5
            """
        ),
        {
            "version": version,
            "act": act,
            "applicable": applicable,
            "article": article,
            "point": point,
            "keywords": keywords,
        },
    )
    return [Fragment.model_validate(row) for row in rows]


async def latest_document_date(
    session: AsyncSession, version: str, act: str, today: date
) -> date | None:
    value = await session.scalar(
        text(
            "SELECT max(valid_from) FROM legal_fragments"
            " WHERE version = :version AND payload->>'role' = 'document'"
            " AND payload->>'act' = :act AND valid_from <= :today"
        ),
        {"version": version, "act": act, "today": today},
    )
    return value if isinstance(value, date) else None


async def retrieve_ip_rules(
    session: AsyncSession, version: str, topic: IpTopic, applicable: date
) -> list[Fragment]:
    rows = await session.scalars(
        text(
            "SELECT payload FROM legal_fragments "
            "WHERE version = :version AND payload->>'ipTopic' = :topic "
            "AND :applicable BETWEEN valid_from AND valid_to "
            "ORDER BY source_id LIMIT 5"
        ),
        {"version": version, "topic": topic, "applicable": applicable},
    )
    return [Fragment.model_validate(row) for row in rows]
