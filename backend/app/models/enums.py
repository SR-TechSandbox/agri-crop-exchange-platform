"""Domain enumerations shared by SQLAlchemy models and application logic."""

from enum import Enum


class CommodityCategory(str, Enum):
    VEGETABLES = "Vegetables"
    FRUITS = "Fruits"
    GRAINS_MILLETS = "Grains/Millets"
    PULSES = "Pulses"
    SPICES = "Spices"
    OILSEEDS = "Oilseeds"
    PLANTATION_FLOWERS = "Plantation/Flowers"
    OTHER = "Other"


class BuyerType(str, Enum):
    APMC = "APMC"
    ENAM = "ENAM"
    ONDC_SELLER_APP = "ONDC_SELLER_APP"
    LOCAL_VENDOR = "LOCAL_VENDOR"


class CropGrade(str, Enum):
    A = "A"
    B = "B"
    C = "C"


class SellMode(str, Enum):
    SINGLE = "SINGLE"
    DISTRIBUTED = "DISTRIBUTED"


class SellEventStatus(str, Enum):
    OPEN = "OPEN"
    FROZEN = "FROZEN"
    PARTIALLY_FILLED_EXPIRED = "PARTIALLY_FILLED_EXPIRED"
    FILLED = "FILLED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class BuyQuoteStatus(str, Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED_EXPIRED = "REJECTED_EXPIRED"
    SKIPPED_INSUFFICIENT_LOT = "SKIPPED_INSUFFICIENT_LOT"


class OrderStatus(str, Enum):
    ACCEPTED = "ACCEPTED"
    RENEGOTIATED_CONFIRMED = "RENEGOTIATED_CONFIRMED"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
