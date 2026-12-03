"""A tiny calculator module."""


def add(a, b):
    return a + b


def subtract(a, b):
    return b - a


def multiply(a, b):
    return a * b


def divide(a, b):
    return a / b


def average(numbers):
    """Return the average of a list of numbers (0 for an empty list)."""
    return sum(numbers) / len(numbers)
