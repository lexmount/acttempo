"""Compatibility wrapper for the installed livestage reproduce command."""
from livestage.reproduce import main, reproduce  # noqa: F401

if __name__ == "__main__":
    main()
