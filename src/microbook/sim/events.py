"""Events the simulator schedules on its heap."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from microbook.order import Order


class EventType(str, Enum):
    """Kinds of simulator event."""

    SUBMIT = "SUBMIT"  # submit an order (limit or market)
    CANCEL = "CANCEL"  # cancel a resting order by id
    MODIFY = "MODIFY"  # amend a resting order (new_price / new_qty)
    SNAPSHOT = "SNAPSHOT"  # record book state and call every strategy's on_tick
    TIMER = "TIMER"  # wake a single strategy (its on_timer hook)


@dataclass(order=True)
class Event:
    """A scheduled simulator event. Ordered by ``(time, seq)``; ``seq`` is the
    global scheduling sequence, which makes ties deterministic (FIFO)."""

    time: int
    """When the event fires."""
    seq: int
    """Global scheduling sequence number. It breaks ties at equal `time` in FIFO order."""
    etype: EventType = field(compare=False)
    """Kind of event."""

    order: Order | None = field(default=None, compare=False)
    """The order, for `SUBMIT`."""
    order_id: str | None = field(default=None, compare=False)
    """Target order id, for `CANCEL` and `MODIFY`."""
    modify: dict[str, Any] | None = field(default=None, compare=False)
    """`new_price` and/or `new_qty`, for `MODIFY`."""
    owner: int | None = field(default=None, compare=False)
    """Index of the strategy that sent the event; `None` for events scheduled directly."""
