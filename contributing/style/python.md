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
