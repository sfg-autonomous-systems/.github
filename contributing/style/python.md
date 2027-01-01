# Python

Semantic coding standards for Python. See [Code Style & Tooling Guidelines](../code_style_and_tooling_guidelines.md) for the shared setup.

## Typing

- **Rule:** Add type hints to all class-level attributes.

### Example

```python
class AgentRegistry:
    MAX_AGENTS: int = 10
```

## Naming Conventions

- **Modules:** Use `snake_case`.
- **Internal/Private Variables and Methods:** Use `snake_case` prefixed with a single underscore `_` to denote that they are class internals.
- **Constants:** Use `UPPER_SNAKE_CASE`, both for global constants and for constants in classes. Prefix internal ones with a single underscore `_`.

## Class Declaration Order

- Order the members of a class by category first:
  1. Nested classes.
  2. Class variables, including the fields of dataclasses.
  3. Properties.
  4. Dunder methods.
  5. Methods.
- Within each category, order public members before private ones.
- Order public methods, and then private methods, by static methods, class methods and instance methods.
- Deviate only if a definition needs a name that would otherwise be declared later, such as a public class variable that is built from a private one.

This differs from [C/C++](c_cpp.md#classstruct-declaration-order), where members are ordered by scope first and then by category.

### Example

```python
class AgentRegistry:
    class Status(Enum):
        Online = 1
        Offline = 2

    MAX_AGENTS: int = 10
    _TIMEOUT: float = 5.0

    @property
    def names(self) -> list[str]: ...

    def __init__(self) -> None: ...

    @classmethod
    def from_file(cls, filepath: Path) -> AgentRegistry: ...

    def register(self, name: str) -> None: ...

    @staticmethod
    def _normalize(name: str) -> str: ...

    def _remove_offline_agents(self) -> None: ...
```
