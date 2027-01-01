<!-- rumdl-disable-next-line MD063 -->
# C/C++

Semantic coding standards for C/C++. See [Code Style & Tooling Guidelines](../code_style_and_tooling_guidelines.md) for the shared setup.

## Header Management

- Use `#pragma once` at the top of all header files instead of traditional include guards.
- Use **quotes (`" "`)** for our own workspace and local project headers.
- Use **angle brackets (`< >`)** for system standard libraries and third-party dependencies.

### Example

```cpp
#pragma once

#include <rclcpp/rclcpp.hpp>
#include <string>

#include "sfg_agent/agent_discoverer.hpp"
```

## Naming Conventions

- **Classes, Structs, Enums, and Typedefs:** Use `PascalCase`.
- **Functions and Local Variables:** Use `snake_case`.
- **Class Member Variables:** Use `snake_case` prefixed with `m_`.
- **Static Variables:** Use `snake_case` prefixed with `s_`.
- **Macros, and Defines:** Use `UPPER_SNAKE_CASE`.
- **Enum Values:** Use `PascalCase` for modern scoped enums (`enum class`), or `UPPER_SNAKE_CASE` if using legacy enums.

### Example

```cpp
constexpr int max_buffer_size = 1024;

enum class OperationMode
{
    IdleMode,
    ActiveMode
};

class AgentController
{
public:
    void start_process();

private:
    static int s_active_controllers;
    int m_target_velocity;
};
```

## Class/Struct Declaration Order

- Order members by scope first, then by category.
- Use the following order for scopes: `public`, `protected`, `private`. Use each scope exactly once.
- Use the following order for categories:
  1. Types, aliases, or nested declarations (`typedef`, `using`, `enum`, `struct`, ...).
  2. Static constants (`static constexpr`, `static const`).
  3. Constructors, assignment operators, and destructors.
  4. Methods (member functions).
  5. Member variables (fields).
- Within each scope, order methods and member variables by static members and instance members.
- Declare friends before the first scope.
- Deviate only if necessary.

## Other Remarks

- Always use namespaces for your code.
- Have no more than one top-level class/struct declaration per file.
- Use `auto` when the type is explicitly clear on the right-hand side of the assignment.
- Do not use the `this` pointer unless required.
- Write comments with `//` only. Do not use `/* */`.
