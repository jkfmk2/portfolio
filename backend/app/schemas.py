from __future__ import annotations

from datetime import date
from math import isclose
from typing import Annotated, Literal

from pydantic import (
    BaseModel as PydanticBaseModel, BeforeValidator, ConfigDict, Field,
    field_validator, model_validator,
)

from .models import ACCOUNT_TYPES, ASSET_CLASSES, ASSET_TYPES, REGIONS, TXN_TYPES
from .services.cashflow import gross_amount
from .validation import parse_date

AssetType = str
TxnType = str
ApiDate = Annotated[date, BeforeValidator(parse_date)]
# Exclusive upper bounds match the integer capacity of the Numeric columns.
Units = Annotated[float, Field(gt=-1e14, lt=1e14)]
Price = Annotated[float, Field(ge=0, lt=1e14)]
Money = Annotated[float, Field(gt=-1e16, lt=1e16)]
PositiveMoney = Annotated[float, Field(ge=0.0001, lt=1e16)]
Rate = Annotated[float, Field(ge=0.00000001, lt=1e10)]


class BaseModel(PydanticBaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


def _upper(v: str | None) -> str | None:
    return v.upper() if isinstance(v, str) else v


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    broker: str | None = None
    account_type: str = "broker"
    currency: str = "TWD"
    note: str | None = None
    is_active: bool = True

    @field_validator("account_type")
    @classmethod
    def check_type(cls, v: str) -> str:
        if v not in ACCOUNT_TYPES:
            raise ValueError(f"account_type must be one of {ACCOUNT_TYPES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str) -> str:
        return v.upper()


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    broker: str | None = None
    account_type: str | None = None
    currency: str | None = None
    note: str | None = None
    is_active: bool | None = None

    @field_validator("account_type")
    @classmethod
    def check_type(cls, v: str | None) -> str | None:
        if v is not None and v not in ACCOUNT_TYPES:
            raise ValueError(f"account_type must be one of {ACCOUNT_TYPES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str | None) -> str | None:
        return _upper(v)


class InstrumentIn(BaseModel):
    bond_kind: Literal["zero_coupon", "coupon"] | None = None
    quote_convention: Literal["percent", "unit"] | None = None
    cusip: str | None = Field(default=None, pattern=r"^[A-Za-z0-9*@#]{9}$")
    day_count: str | None = Field(default=None, max_length=20)
    issue_quote: float | None = Field(default=None, gt=0, lt=1e6)
    symbol: str = Field(min_length=1, max_length=32)
    name: str = ""
    asset_type: str = "stock"
    asset_class: str | None = None
    currency: str = "TWD"
    exposure_currency: str | None = None
    region: str | None = None
    market: str = "TW"
    exchange: str | None = None
    face_value: float | None = None
    coupon_rate: float | None = None
    coupon_frequency: int | None = None
    maturity_date: ApiDate | None = None
    issue_date: ApiDate | None = None
    isin: str | None = None
    credit_rating: str | None = None
    interest_rate: float | None = None
    note: str | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def bond_terms(self):
        if self.asset_type == "bond":
            if self.quote_convention == "percent" or self.bond_kind == "zero_coupon":
                if self.face_value is None or not 0 < self.face_value < 1e14:
                    raise ValueError("債券每單位面額須大於零")
            if self.bond_kind == "zero_coupon":
                self.coupon_rate = 0
                self.coupon_frequency = None
                if self.maturity_date is None:
                    raise ValueError("零息債券須設定到期日")
        return self

    @field_validator("asset_type")
    @classmethod
    def check_asset(cls, v: str) -> str:
        if v not in ASSET_TYPES:
            raise ValueError(f"asset_type must be one of {ASSET_TYPES}")
        return v

    @field_validator("asset_class")
    @classmethod
    def check_asset_class(cls, v: str | None) -> str | None:
        if v is not None and v not in ASSET_CLASSES:
            raise ValueError(f"asset_class must be one of {ASSET_CLASSES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str) -> str:
        return v.upper()

    @field_validator("exposure_currency")
    @classmethod
    def up_exposure(cls, v: str | None) -> str | None:
        if not v:
            return None
        v = v.upper()
        if len(v) != 3:
            raise ValueError("exposure_currency must be a 3-letter code")
        return v

    @field_validator("region")
    @classmethod
    def check_region(cls, v: str | None) -> str | None:
        if not v:
            return None
        v = v.lower()
        if v not in REGIONS:
            raise ValueError(f"region must be one of {REGIONS}")
        return v

    @field_validator("market")
    @classmethod
    def up_market(cls, v: str) -> str:
        return v.upper()


class InstrumentUpdate(BaseModel):
    bond_kind: Literal["zero_coupon", "coupon"] | None = None
    quote_convention: Literal["percent", "unit"] | None = None
    cusip: str | None = Field(default=None, pattern=r"^[A-Za-z0-9*@#]{9}$")
    day_count: str | None = Field(default=None, max_length=20)
    issue_quote: float | None = Field(default=None, gt=0, lt=1e6)
    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = None
    asset_type: str | None = None
    asset_class: str | None = None
    currency: str | None = None
    exposure_currency: str | None = None
    region: str | None = None
    market: str | None = None
    exchange: str | None = None
    face_value: float | None = None
    coupon_rate: float | None = None
    coupon_frequency: int | None = None
    maturity_date: ApiDate | None = None
    issue_date: ApiDate | None = None
    isin: str | None = None
    credit_rating: str | None = None
    interest_rate: float | None = None
    note: str | None = None
    is_active: bool | None = None

    @field_validator("asset_type")
    @classmethod
    def check_asset(cls, v: str | None) -> str | None:
        if v is not None and v not in ASSET_TYPES:
            raise ValueError(f"asset_type must be one of {ASSET_TYPES}")
        return v

    @field_validator("asset_class")
    @classmethod
    def check_asset_class(cls, v: str | None) -> str | None:
        if v is not None and v not in ASSET_CLASSES:
            raise ValueError(f"asset_class must be one of {ASSET_CLASSES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str | None) -> str | None:
        return _upper(v)

    @field_validator("exposure_currency")
    @classmethod
    def up_exposure(cls, v: str | None) -> str | None:
        if not v:
            return None
        v = v.upper()
        if len(v) != 3:
            raise ValueError("exposure_currency must be a 3-letter code")
        return v

    @field_validator("region")
    @classmethod
    def check_region(cls, v: str | None) -> str | None:
        if not v:
            return None
        v = v.lower()
        if v not in REGIONS:
            raise ValueError(f"region must be one of {REGIONS}")
        return v

    @field_validator("market")
    @classmethod
    def up_market(cls, v: str | None) -> str | None:
        return _upper(v)


class TransactionIn(BaseModel):
    account_id: int
    cash_account_id: int | None = None
    instrument_id: int | None = None
    type: str
    trade_date: ApiDate
    quantity: Units = 0
    price: Price = 0
    gross_amount: Money | None = None
    fee: Money = 0
    tax: Money = 0
    currency: str | None = None
    fx_rate: Rate | None = None
    note: str | None = None
    external_id: str | None = None

    @model_validator(mode="after")
    def check_amounts(self):
        gross = gross_amount(self)
        if not -1e16 < gross < 1e16:
            raise ValueError("交易金額絕對值須小於 10^16")
        if self.type in {"buy", "sell", "redeem"}:
            if self.quantity < 0.000001 or self.price < 0.000001:
                raise ValueError("買賣數量與成交單價須至少為 0.000001")
            if gross < 0.0001 and not isclose(gross, 0.0001, rel_tol=1e-12):
                raise ValueError("買賣金額須至少為 0.0001")
            if self.gross_amount is not None and self.gross_amount <= 0:
                raise ValueError("指定的買賣金額須大於零")
        elif self.type == "split":
            if abs(self.quantity) < 0.000001:
                raise ValueError("分割增減股數不可為零，絕對值須至少為 0.000001")
            if any((self.price, self.gross_amount, self.fee, self.tax)):
                raise ValueError("股票分割的單價、金額、手續費與稅額須為零")
        else:
            if self.quantity != 0 or self.price != 0:
                raise ValueError("現金收支的數量與單價須為零")
            if self.type in {"fee", "tax"}:
                # Standalone refunds may use a negative gross, or a signed fee/tax.
                if not any(abs(v) >= 0.0001 for v in (gross, self.fee, self.tax)):
                    raise ValueError("費用或退費至少須有一筆非零金額")
            elif gross < 0.0001:
                raise ValueError("股利、利息、現金收支與轉帳金額須至少為 0.0001")
        if self.type in {"transfer_in", "transfer_out"} and (self.fee or self.tax):
            raise ValueError("轉帳不含手續費與稅額，請另外記錄費用或退費")
        return self

    @field_validator("type")
    @classmethod
    def check_txn(cls, v: str) -> str:
        if v not in TXN_TYPES:
            raise ValueError(f"type must be one of {TXN_TYPES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str | None) -> str | None:
        return _upper(v)


class TransferIn(BaseModel):
    """A matched ``transfer_out`` / ``transfer_in`` pair between two accounts."""

    from_account_id: int
    to_account_id: int
    trade_date: ApiDate
    amount: PositiveMoney
    # Required when the two accounts use different currencies: the amount
    # credited to the target account after conversion.
    to_amount: PositiveMoney | None = None
    note: str | None = None


class TransactionUpdate(BaseModel):
    account_id: int | None = None
    cash_account_id: int | None = None
    instrument_id: int | None = None
    type: str | None = None
    trade_date: ApiDate | None = None
    quantity: Units | None = None
    price: Price | None = None
    gross_amount: Money | None = None
    fee: Money | None = None
    tax: Money | None = None
    currency: str | None = None
    fx_rate: Rate | None = None
    note: str | None = None
    external_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_required_nulls(cls, values):
        if isinstance(values, dict):
            for key in (
                "account_id", "type", "trade_date", "quantity", "price",
                "gross_amount", "fee", "tax", "currency", "fx_rate",
            ):
                if key in values and values[key] is None:
                    raise ValueError(f"{key} 不可為 null；不變更時請省略欄位")
        return values

    @field_validator("type")
    @classmethod
    def check_txn(cls, v: str | None) -> str | None:
        if v is not None and v not in TXN_TYPES:
            raise ValueError(f"type must be one of {TXN_TYPES}")
        return v

    @field_validator("currency")
    @classmethod
    def up(cls, v: str | None) -> str | None:
        return _upper(v)


class PriceIn(BaseModel):
    instrument_id: int
    date: ApiDate
    close: float = Field(gt=0)
    currency: str | None = None
    source: str = "manual"

    @field_validator("currency")
    @classmethod
    def up(cls, v: str | None) -> str | None:
        return _upper(v)


class FxRateIn(BaseModel):
    base_currency: str
    quote_currency: str
    date: ApiDate
    rate: float = Field(gt=0)
    source: str = "manual"

    @field_validator("base_currency", "quote_currency")
    @classmethod
    def up(cls, v: str) -> str:
        return v.upper()
