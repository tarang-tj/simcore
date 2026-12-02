"""Small models with answers known in advance. Importing this package registers them."""

from .inventory import ReorderPointInventory
from .queue import SingleServerQueue

__all__ = ["ReorderPointInventory", "SingleServerQueue"]
