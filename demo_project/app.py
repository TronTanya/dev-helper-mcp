"""Sample project for MCP Dev Helper demo: tech-debt markers (TODO/FIXME/HACK)."""

def add(a, b):
    # TODO: handle non-numeric inputs safely
    return a + b


def divide(a, b):
    # FIXME: this will crash on division by zero, add proper error handling
    return a / b


def main():
    # HACK: quick-and-dirty demo entrypoint
    print(add(1, 2))
    print(divide(1, 0))


if __name__ == "__main__":
    main()
