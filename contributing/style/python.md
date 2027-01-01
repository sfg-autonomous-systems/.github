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

- Order members by category first, then by scope.
- Use the following order for categories:
  1. Nested classes.
  2. Class variables, including the fields of dataclasses.
  3. Properties.
  4. Dunder methods.
  5. Methods.
- Use the following order for scopes: public, private.
- Within each scope, order methods by static methods, class methods and instance methods.
- Deviate only if a definition needs a name that would otherwise be declared later.
