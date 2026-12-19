"""Compatibility entry point for the existing contact rollback chain."""
from functools import partial
from contact_upgrade import change as upgrade, main

change = partial(upgrade, p2=False)

if __name__ == "__main__":
    main(p2=False)
