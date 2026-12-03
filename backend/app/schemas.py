import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)


class Branch(BaseModel):
    id: int
    bic: str | None
    nameBic: str


class ClientType(BaseModel):
    id: int | None
    nameShort: str
    description: str


class Address(BaseModel):
    address: str
    country: str
    region: str | None = None
    zip: str | None = None


class Contacts(BaseModel):
    chiefName: str | None = None
    chiefPhone: str | None = None


class ClientProfile(BaseModel):
    id: int
    name: str
    branch: Branch
    unp: str
    type: ClientType
    lawAddress: Address
    contacts: Contacts | None = None
    accounts: list[str]


class CounterpartyView(BaseModel):
    counterparty_id: str
    name: str
    unp: str
    account: str
    bank: str
    bic: str


class Currency(BaseModel):
    code: str
    alphaCode: str


class BalanceView(BaseModel):
    clientId: int
    accountNumber: str
    currency: Currency
    balance: Decimal

    @field_serializer("balance")
    def serialize_balance(self, value: Decimal) -> str:
        return format(value, ".2f")


class OperationView(BaseModel):
    documentId: int
    executedAt: datetime
    amount: Decimal
    currency: str | None
    recipientName: str | None
    purpose: str | None


class DocumentStatus(BaseModel):
    id: int
    name: str
    businessDescription: str | None = None
    iconName: str | None = None
    statusColor: str | None = None


class Attribute(BaseModel):
    enumName: str
    value: str | None


class PayDocRequisites(BaseModel):
    amount: Decimal = Field(max_digits=15, decimal_places=2)
    doc_date: date
    executed_at: datetime | None
    payer_account: str
    recipient_name: str
    recipient_account: str
    recipient_unp: str
    recipient_bic: str
    currency_code: str
    purpose: str


class DocumentView(BaseModel):
    id: int
    docType: str
    status: DocumentStatus
    customerCreatorId: int
    postClientCreatorId: int
    serviceType: str
    isFavorite: bool
    attributes: list[Attribute]

    def requisites(self) -> PayDocRequisites:
        values = {field.enumName: field.value for field in self.attributes}
        execution = values.get("COMMON_COLUMNS_DATE_EXECUTION")
        return PayDocRequisites.model_validate(
            {
                "amount": values.get("COMMON_COLUMNS_AMOUNT"),
                "doc_date": datetime.strptime(
                    str(values.get("COMMON_COLUMNS_DOC_DATE")), "%d.%m.%Y"
                ).date(),
                "executed_at": datetime.strptime(
                    execution, "%d.%m.%Y %H:%M:%S"
                ).replace(tzinfo=timezone(timedelta(hours=3)))
                if execution
                else None,
                "payer_account": values.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"),
                "recipient_name": values.get("COMMON_COLUMNS_CONTRAGENT"),
                "recipient_account": values.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT"),
                "recipient_unp": values.get(
                    "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"
                ),
                "recipient_bic": values.get("COMMON_COLUMNS_CONTRAGENT_BANK_BIC"),
                "currency_code": values.get("COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE"),
                "purpose": values.get("PAYMENT_PURPOSE"),
            }
        )


class SeedBalance(BaseModel):
    client_id: int
    iban: str
    balance: Decimal = Field(max_digits=15, decimal_places=2)


class SeedLink(BaseModel):
    client_id: int
    counterparty_id: str


class SeedDocument(BaseModel):
    client_id: int
    document: DocumentView


class DemoRecipient(BaseModel):
    name: str
    iban: str = Field(pattern=r"^BY[0-9]{2}[A-Z0-9]{24}$")


class DemoSalary(DemoRecipient):
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)


class DemoTax(DemoRecipient):
    unp: str = Field(pattern=r"^\d{9}$")
    bic: str
    code: str
    year: int
    quarter: int = Field(ge=1, le=4)

    @property
    def purpose(self) -> str:
        return (
            f"Тестовый подоходный налог ИП за {self.quarter} квартал "
            f"{self.year} года. Код платежа {self.code}."
        )


class DemoDisbursements(BaseModel):
    signer_id: int
    personal: DemoRecipient
    tax: DemoTax | None = None
    payroll_iban: str = Field(pattern=r"^BY[0-9]{2}[A-Z0-9]{24}$")
    payroll_period: str
    payroll: list[DemoSalary] = Field(min_length=1)

    @property
    def accounts(self) -> set[str]:
        accounts = {self.personal.iban, *(employee.iban for employee in self.payroll)}
        if self.tax:
            accounts.add(self.tax.iban)
        return accounts


class FixtureClient(ClientProfile):
    demo_disbursements: DemoDisbursements | None = None


class BankFixture(BaseModel):
    clients: list[FixtureClient]
    counterparties: list[CounterpartyView]
    links: list[SeedLink]
    balances: list[SeedBalance]
    documents: list[SeedDocument]


class DocumentFilters(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    doc_type: str | None = Field(default=None, alias="docType", min_length=1)
    status_id: int | None = Field(default=None, alias="statusId", ge=1, le=2147483647)
    date_from: date | None = Field(default=None, alias="dateFrom")
    date_to: date | None = Field(default=None, alias="dateTo")
    is_favorite: bool | None = Field(default=None, alias="isFavorite")
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2147483647)

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def validate_date_format(cls, value: object) -> object:
        if isinstance(value, str) and not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
        ):
            raise ValueError("Передайте дату в формате YYYY-MM-DD.")
        return value

    @model_validator(mode="after")
    def validate_date_range(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("dateFrom должна быть не позже dateTo.")
        return self
