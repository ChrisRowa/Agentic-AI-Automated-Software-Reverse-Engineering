def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


class Calculator:
    """Simple calculator class."""

    def __init__(self, name: str):
        self.name = name

    def compute(self, x: int, y: int) -> int:
        return add(x, y)
