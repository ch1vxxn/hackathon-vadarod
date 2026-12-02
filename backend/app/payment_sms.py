import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import get_settings
from app.errors import ApiError
from app.models import Client, PaymentDraft, PaymentSmsChallenge

LIFETIME = timedelta(minutes=3)
RESEND = timedelta(seconds=30)
WINDOW = timedelta(minutes=15)
MAX_FAILURES = 5
MAX_SENDS = 5
DEMO_PREFIX = "+120255501"


class SmsChallenge(BaseModel):
    challengeId: UUID
    maskedPhone: str
    expiresAt: datetime
    resendAt: datetime
    demo: bool


def payment_phone(client: Client | None) -> str:
    phone = (client.profile.get("contacts") or {}).get("chiefPhone") if client else None
    if not isinstance(phone, str) or not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise ApiError(
            409,
            "SMS_PHONE_UNAVAILABLE",
            "Для подписанта не указан номер для подтверждения.",
        )
    return phone


def _mac(domain: str, value: str) -> bytes:
    secret = get_settings().bank_jwt_secret.get_secret_value().encode()
    return hmac.digest(secret, f"bubi-sms:{domain}:{value}".encode(), "sha256")


def _fingerprint(draft: PaymentDraft, phone: str) -> str:
    details = json.dumps(
        draft.details, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return _mac(
        "draft", f"{draft.owner_id}:{draft.id}:{draft.version}:{phone}:{details}"
    ).hex()


def challenge_code(challenge: PaymentSmsChallenge) -> str:
    digest = _mac("code", f"{challenge.id}:{challenge.fingerprint}")
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


async def latest_challenge(
    session: AsyncSession, draft_id: UUID
) -> PaymentSmsChallenge | None:
    return (
        await session.scalars(
            select(PaymentSmsChallenge)
            .where(PaymentSmsChallenge.draft_id == draft_id)
            .order_by(
                PaymentSmsChallenge.created_at.desc(), PaymentSmsChallenge.id.desc()
            )
            .limit(1)
        )
    ).one_or_none()


async def _deliver(phone: str, challenge: PaymentSmsChallenge) -> None:
    settings = get_settings()
    if settings.bubi_sms_mode == "demo":
        return
    if phone.startswith(DEMO_PREFIX):
        raise ApiError(
            409,
            "SMS_PHONE_UNAVAILABLE",
            "Укажите проверенный номер подписанта для реальной доставки.",
        )
    sid = settings.bubi_sms_account_sid
    token = settings.bubi_sms_auth_token.get_secret_value()
    if (
        not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid)
        or not token
        or not settings.bubi_sms_from
    ):
        raise ApiError(503, "SMS_UNAVAILABLE", "Отправка SMS не настроена.")
    try:
        async with httpx.AsyncClient(timeout=5) as http:
            response = await http.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                auth=(sid, token),
                data={
                    "To": phone,
                    "From": settings.bubi_sms_from,
                    "Body": f"Буби. Код подтверждения платежа: {challenge_code(challenge)}. Действует 3 минуты.",
                },
            )
            response.raise_for_status()
    except httpx.HTTPError:
        raise ApiError(
            503, "SMS_UNAVAILABLE", "Не удалось отправить SMS. Повторите позже."
        ) from None


async def issue_challenge(session: AsyncSession, draft: PaymentDraft) -> SmsChallenge:
    client = await session.get(Client, draft.owner_id, with_for_update=True)
    phone = payment_phone(client)
    now = datetime.now(UTC)
    latest = await latest_challenge(session, draft.id)
    if latest and latest.version == draft.version and now < latest.created_at + RESEND:
        raise ApiError(
            429, "SMS_COOLDOWN", "Подождите 30 секунд перед повторной отправкой."
        )
    failures = 0
    if latest and latest.version == draft.version and now < latest.created_at + WINDOW:
        failures = latest.failures
    count = await session.scalar(
        select(func.count())
        .select_from(PaymentSmsChallenge)
        .where(
            PaymentSmsChallenge.owner_id == draft.owner_id,
            PaymentSmsChallenge.created_at > now - WINDOW,
        )
    )
    if failures >= MAX_FAILURES or (count or 0) >= MAX_SENDS:
        raise ApiError(
            429, "SMS_LIMIT", "Лимит SMS исчерпан. Попробуйте через 15 минут."
        )
    challenge = PaymentSmsChallenge(
        id=uuid4(),
        draft_id=draft.id,
        owner_id=draft.owner_id,
        version=draft.version,
        fingerprint=_fingerprint(draft, phone),
        created_at=now,
        expires_at=now + LIFETIME,
        failures=failures,
        consumed=False,
    )
    await _deliver(phone, challenge)
    session.add(challenge)
    return SmsChallenge(
        challengeId=challenge.id,
        maskedPhone="•••• " + phone[-4:],
        expiresAt=challenge.expires_at,
        resendAt=now + RESEND,
        demo=get_settings().bubi_sms_mode == "demo",
    )


async def verify_challenge(
    session: AsyncSession,
    draft: PaymentDraft,
    challenge_id: UUID | None,
    code: str | None,
) -> PaymentSmsChallenge:
    if challenge_id is None or code is None:
        raise ApiError(
            422, "SMS_REQUIRED", "Подтвердите платёж кодом из SMS в карточке."
        )
    challenge = await latest_challenge(session, draft.id)
    if (
        challenge is None
        or challenge.id != challenge_id
        or challenge.consumed
        or challenge.version != draft.version
        or challenge.owner_id != draft.owner_id
        or not hmac.compare_digest(
            challenge.fingerprint,
            _fingerprint(
                draft, payment_phone(await session.get(Client, draft.owner_id))
            ),
        )
        or datetime.now(UTC) >= challenge.expires_at
    ):
        raise ApiError(410, "SMS_EXPIRED", "Код больше не действует. Запросите новый.")
    if challenge.failures >= MAX_FAILURES:
        raise ApiError(
            429, "SMS_LIMIT", "Лимит попыток исчерпан. Попробуйте через 15 минут."
        )
    if not hmac.compare_digest(challenge_code(challenge), code):
        challenge.failures += 1
        if challenge.failures >= MAX_FAILURES:
            raise ApiError(
                429, "SMS_LIMIT", "Лимит попыток исчерпан. Попробуйте через 15 минут."
            )
        raise ApiError(
            400, "SMS_INVALID", "Неверный код. Проверьте SMS и попробуйте ещё раз."
        )
    return challenge
