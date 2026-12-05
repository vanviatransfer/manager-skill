# C and C++ parser: pattern lists (maintainer note)

What the code map's C/C++ line patterns (`codemap.py`, the block after `# C and C++`; tests in
`skills/code-map/scripts/test_cpp.py`) accept. The user-facing reference,
`plugins/manager-plugin/skills/code-map/references/cpp.md`, keeps the symbol kinds, what is missed
and how to read the output; this file keeps the pattern detail a model needs only when changing
the parser or its tests. Change both together when a pattern changes what a user sees.

## Signature forms

Recognised in a function's signature:
- trailing return types (`auto f() -> std::string`), `decltype(auto)`, nested
  `noexcept(noexcept(...))`, a parenthesised name (`int (max)(int, int)`), a function returning a
  function pointer (`void (*get_cb(void))(int)`), and `>` inside a template argument's
  parentheses (`enable_if_t<(sizeof(T) > 4)>`);
- tail words after the parameter list: `const`, `noexcept(...)`, `override`, upper-case macros
  (`ENGINE_DEPRECATED(...)`) and underscore-led ones (`__THROW`, `__wur`, `_NOEXCEPT`,
  `__nonnull((1))`, `__attribute__((...))`, SAL annotations such as `_Requires_lock_held_(cs)`),
  asm labels (`__asm__("x")`, `asm("x")`). A lower-case macro without a leading underscore
  (`const_fn`) is not a tail word: the function is unclassified (`cpp.md` keeps this miss).

## Prefixes skipped before a declaration

`template <...>`, a C++20 `requires` clause (names, `<...>` arguments and parenthesised
expressions joined by `&&` / `||`), `inline`, `static`, `constexpr`, `virtual`, `explicit`,
`extern "C"`, `[[attributes]]`, `__declspec(...)`, `__attribute__((...))`, an upper-case macro
before a keyword or type (`MYLIB_EXPORT template <...> class X`, `class MYLIB_EXPORT X`,
`MYLIB_PUBLIC(int) f()`), an upper-case macro call alone on its line or lines
(`DISABLE_WARNINGS_PUSH_(...)`), and an upper-case macro call between the return type and the
name (`static void PRINTF_FUNC(7, 8) log_msg(...)`: the name is `log_msg`; not when what follows
is `__declspec(...)`, `noexcept(...)` or another upper-case macro, which are tail words).

## Include roots, in order

`#include "..."` is resolved to a tracked file: relative to the including file, then the include
roots: in an Unreal project its own module's folder, `Public/`, `Private/`, `Classes/`, the
module's parent folder, and the folders its `Build.cs` adds with `PublicIncludePaths` /
`PrivateIncludePaths` (string literals, each relative to the module folder and to its parent,
and `Path.Combine(ModuleDirectory, "X")`; other computed paths are not read), then every other
module's and the repository root and every folder named `include`, `inc`, `src` or `Source`:
of the files found under these, the one whose root is nearest the including file (fewest folder
steps, so `libs/beta/src/x.cpp` gets `libs/beta/include/util.h`, not alpha's); two different
files equally near leave the include unresolved. Last, a single tracked file matching ignoring
case. `#include <...>` is followed only under those roots other than the repository root
(`<lib/core.h>` to `include/lib/core.h`; a project header of the same name as a system one,
such as a tracked `include/string.h`, is then taken for `<string.h>`); the repository root
counts for it when the path's first folder is a top-level folder holding headers
(`<Phys/Phys.h>` to `Phys/Phys.h`). Each folder, form and path is resolved once per run.
