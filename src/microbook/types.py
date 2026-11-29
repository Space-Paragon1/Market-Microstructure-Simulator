"""Core value types shared by the matching engine and the simulator."""

from __future__ import annotations

from enum import Enum
from typing import NamedTuple

__all__ = ["ExecutionReport", "Fill", "OrderRejected", "OrderStatus", "OrderType", "STPMode", "Side", "TimeInForce"]


class Side(str, Enum):
    """Side of an order or trade."""

    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        """+1 for BUY, -1 for SELL. Handy for signed quantities and PnL."""
        return 1 if self is Side.BUY else -1

    @property
    def opposite(self) -> Side:
        """The other side."""
        return Side.SELL if self is Side.BUY else Side.BUY


class OrderType(str, Enum):
    """Limit or market order."""

    LIMIT = "LIMIT"
    MARKET = "MARKET"


class TimeInForce(str, Enum):
    """How long an order's unfilled remainder stays on the book."""

    GTC = "GTC"  # good-till-cancel: remainder rests on the book
    IOC = "IOC"  # immediate-or-cancel: fill what you can, cancel the rest
    FOK = "FOK"  # fill-or-kill: fill the whole quantity immediately or do nothing


class OrderStatus(str, Enum):
    """Outcome of one order message, as reported in an [`ExecutionReport`][microbook.ExecutionReport]."""

    NEW = "NEW"  # resting, no fills on this message
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # some fills, remainder resting
    FILLED = "FILLED"  # fully executed
    CANCELED = "CANCELED"  # unfilled remainder removed (IOC/FOK/market/STP/cancel)
    REJECTED = "REJECTED"  # message refused; book unchanged


class STPMode(str, Enum):
    """Self-trade prevention: what happens when an order would trade with a
    resting order from the same ``owner``."""

    NONE = "NONE"  # allow self-trades
    CANCEL_RESTING = "CANCEL_RESTING"  # cancel the resting order, keep matching
    CANCEL_INCOMING = "CANCEL_INCOMING"  # stop matching, cancel the incoming remainder


class Fill(NamedTuple):
    """A single execution between an aggressing (taker) and a resting (maker) order.

    Immutable record (a ``NamedTuple`` rather than a frozen dataclass: it is
    created on the matching hot path, where frozen-dataclass construction costs
    ~2x more).
    """

    taker_order_id: str
    """Id of the incoming (aggressing) order."""
    maker_order_id: str
    """Id of the resting order it traded against."""
    price: float
    """Execution price: the resting order's price."""
    qty: int
    """Shares traded."""
    aggressor_side: Side | None = None
    """Side of the taker; `None` for fills built outside the book."""
    ts: int = 0
    """Timestamp of the taker order (the simulator stamps orders with their arrival time)."""


class ExecutionReport(NamedTuple):
    """Outcome of a single message (submit or modify) sent to the book."""

    order_id: str
    """Id of the order the message was about."""
    status: OrderStatus
    """Status of the order after the message."""
    fills: tuple[Fill, ...] = ()
    """Fills the message produced, in execution order."""
    resting_qty: int = 0
    """Quantity left on the book after the message."""
    canceled_qty: int = 0
    """Quantity removed without trading (IOC or FOK remainder, unfilled market order, self-trade prevention)."""
    stp_canceled: tuple[str, ...] = ()
    """Ids of resting orders removed by self-trade prevention."""
    reason: str | None = None
    """Why the message was rejected; `None` unless `status` is `REJECTED`."""

    @property
    def accepted(self) -> bool:
        """Whether the book accepted the message (status is not ``REJECTED``)."""
        return self.status is not OrderStatus.REJECTED

    @property
    def filled_qty(self) -> int:
        """Shares filled by this message."""
        return sum(f.qty for f in self.fills)


class OrderRejected(ValueError):
    """Raised by the convenience entry points (``place_limit``/``place_market``)
    when the book refuses an order. ``submit`` returns a REJECTED report instead."""

    def __init__(self, report: ExecutionReport) -> None:
        super().__init__(f"order {report.order_id!r} rejected: {report.reason}")
        self.report = report
