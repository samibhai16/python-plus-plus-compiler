# Python++ Language Specification and Design Document

| | |
|---|---|
| **Language** | Python++ |
| **Version** | 1.1 (design decisions finalized — see §30) |
| **File extension** | `.pypp` |
| **Course** | CS 4031 – Compiler Construction, FAST-NUCES Faisalabad-Chiniot Campus |
| **Status** | Approved specification; all seven compiler phases are implemented (see §28 and README.md). |
| **Implementation language** | Python 3 (hand-written lexer + recursive-descent parser; PLY for the separate LALR(1) demo) |

---

## Table of Contents

1. [Introduction and Objectives](#1-introduction-and-objectives)
2. [Language Design Philosophy](#2-language-design-philosophy)
3. [Lexical Conventions](#3-lexical-conventions)
4. [Keywords and Reserved Words](#4-keywords-and-reserved-words)
5. [Identifiers](#5-identifiers)
6. [Data Types and Literals](#6-data-types-and-literals)
7. [Operators](#7-operators)
8. [Operator Precedence and Associativity](#8-operator-precedence-and-associativity)
9. [Program Structure](#9-program-structure)
10. [Variable Declaration and Assignment](#10-variable-declaration-and-assignment)
11. [Conditional Statements](#11-conditional-statements)
12. [SWITCH-CASE](#12-switch-case)
13. [Loops, BREAK and CONTINUE](#13-loops-break-and-continue)
14. [Functions](#14-functions)
15. [Arrays](#15-arrays)
16. [Input and Output](#16-input-and-output)
17. [Comments](#17-comments)
18. [Scope and Naming Rules](#18-scope-and-naming-rules)
19. [Type Compatibility and Conversion](#19-type-compatibility-and-conversion)
20. [Error-Handling Rules](#20-error-handling-rules)
21. [Formal Grammar (BNF)](#21-formal-grammar-bnf)
22. [Grammar Transformations: Left Recursion and Left Factoring](#22-grammar-transformations-left-recursion-and-left-factoring)
23. [FIRST and FOLLOW Sets and LL(1) Verification](#23-first-and-follow-sets-and-ll1-verification)
24. [Dangling-ELSE Ambiguity Resolution](#24-dangling-else-ambiguity-resolution)
25. [Chomsky Hierarchy Classification](#25-chomsky-hierarchy-classification)
26. [Valid Example Programs](#26-valid-example-programs)
27. [Invalid Programs and Expected Errors](#27-invalid-programs-and-expected-errors)
28. [Compiler Compatibility (Phases 2–7)](#28-compiler-compatibility-phases-27)
29. [Design Conflicts and Their Resolutions](#29-design-conflicts-and-their-resolutions)
30. [Finalized Design Decisions](#30-finalized-design-decisions)
- [Appendix A: Token Summary](#appendix-a-token-summary)

---

## 1. Introduction and Objectives

**Python++** is a small, statically typed, imperative programming language designed for teaching
compiler construction. It takes **readability** from Python (English keywords like `AND`, `OR`,
`NOT`, a simple `PRINT` that always ends the line, readable casts like `FLOAT(x)`) and **structure**
from C++ (explicit types, semicolons, braces for blocks, a three-part `FOR` loop).

### 1.1 Objectives

1. Provide a language that is **easy to read** for beginners.
2. Support **every feature required by the CS 4031 project**: five data types, all operator groups,
   IF / IF-ELSE / nested IF, SWITCH-CASE-DEFAULT, FOR / WHILE / DO-WHILE, functions with parameters
   and return values, arrays, INPUT / PRINT and comments.
3. Be **simple enough to implement completely** in one semester, through all seven phases
   (specification → lexer → parser → semantic analysis → TAC → optimization → target code).
4. Have a grammar that is **unambiguous**, **LL(1) after standard transformations**, and suitable
   for the **LR family** (LR(0) study, SLR(1), CLR(1), LALR(1)).
5. Make **every error category** (lexical, syntax, semantic, runtime) easy to demonstrate.

### 1.2 Non-goals (deliberately left out)

Classes/objects, pointers, multidimensional arrays, passing arrays to functions, user-defined types,
exceptions, modules/imports, function overloading, and `++` / `--` operators. Each of these would add
implementation effort without helping to demonstrate a required compiler phase. See §29 for reasons.

---

## 2. Language Design Philosophy

| Principle | What it means in Python++ |
|---|---|
| **Readable keywords** | All keywords are UPPERCASE English words (`IF`, `WHILE`, `AND`, `PRINT`). A reader can instantly tell keywords from user names. |
| **Explicit structure** | Every statement ends with `;`. Every block is wrapped in `{ }`. There is no indentation-sensitive syntax, so the lexer stays simple (no INDENT/DEDENT tokens like Python). |
| **Mandatory braces** | The body of `IF`, `ELSE`, loops, `CASE`, `DEFAULT` and functions **must** be a `{ }` block. This removes the dangling-ELSE ambiguity and a common class of beginner bugs. |
| **Strong static typing** | Every variable has a fixed type known at compile time. The only automatic conversion is `INT → FLOAT` (widening). Everything else needs an explicit cast such as `INT(x)`. |
| **Conditions must be BOOL** | `IF (x)` where `x` is `INT` is an error. You must write `IF (x != 0)`. This makes type checking meaningful and catches mistakes. |
| **Assignment is a statement, not an expression** | You cannot write `IF (x = 5)`. This avoids the classic C bug and keeps the expression grammar small. |
| **No fall-through in SWITCH** | Each `CASE` owns a block and finishes when the block ends. Forgetting `BREAK` can never run the next case by accident. |
| **One clear way to do things** | One loop variable style, one cast style, one comment style per kind. Small grammar → smaller parse tables → easier hand demonstrations. |
| **Implementable** | Every rule in this document can be checked with a symbol table and a single tree walk. Nothing needs backtracking or runtime type information. |

### 2.1 Summary of key design decisions

| Decision | Choice | Reason (simple English) |
|---|---|---|
| Program delimiters | `START` … `STOP` | Makes the main program easy to find; gives the parser a clear start and end token. |
| Function placement | Before `START` only | The main program stays at the bottom like a "main". Functions cannot be nested, so scopes stay simple. |
| Function keyword | `FUNC <type> name(...)` | The leading `FUNC` lets the parser know immediately (1 token) that a function is coming. |
| FOR loop | `FOR (INT i = 0; i < 10; i += 1) { }` | Three parts: initialization, condition, update. Familiar, flexible (any condition, any step), and its translation to TAC shows a general loop with a separate update block. The update is an ordinary assignment (there is no `++`), and the body must be a block. |
| Casting | `INT(x)`, `FLOAT(x)`, `CHAR(x)` | Function-like, readable, and does not clash with parenthesised expressions. |
| `NOT` precedence | Lower than comparisons (like Python) | `NOT a > b` means `NOT (a > b)`, which is what beginners expect. |
| Relational operators | Non-associative | `a < b < c` is a syntax error instead of a confusing result. |
| `PRINT` | Prints all arguments, then a newline | Most beginner programs print one line at a time. |

---

## 3. Lexical Conventions

### 3.1 Character set

Source files are plain ASCII text (UTF-8 files containing only ASCII are accepted). Any non-ASCII
character outside a string literal or comment is a lexical error.

### 3.2 Whitespace and line structure

- Space, tab (`\t`), carriage return (`\r`) and newline (`\n`) are **whitespace**.
- Whitespace separates tokens and is otherwise ignored. Python++ is **free-form**: indentation has no
  meaning (but is strongly recommended for readability).
- The lexer tracks **line and column numbers** for every token so errors can be reported precisely.

### 3.3 Token classes

| Class | Examples |
|---|---|
| Keywords | `START`, `INT`, `IF`, `WHILE`, `PRINT` |
| Identifiers | `count`, `total_marks`, `_temp1` |
| Literals | `42`, `3.14`, `'A'`, `"Hello"`, `TRUE` |
| Operators | `+ - * / % = += -= *= /= %= == != < <= > >=` |
| Punctuators | `; , ( ) { } [ ] :` |
| Comments | `// …` and `/* … */` (discarded by the lexer) |

### 3.4 Longest-match (maximal munch) rule

The lexer always takes the **longest** sequence of characters that forms a valid token.

| Input | Tokens produced | Not |
|---|---|---|
| `<=` | `<=` | `<` `=` |
| `==` | `==` | `=` `=` |
| `+=` | `+=` | `+` `=` |
| `//` | start of single-line comment | `/` `/` |
| `/*` | start of multi-line comment | `/` `*` |
| `count1` | one identifier `count1` | `count` `1` |
| `IFX` | identifier `IFX` | keyword `IF` + `X` |

Keyword recognition happens **after** an identifier-shaped word is fully read: the word is looked up
in the reserved-word table. This is the standard and simplest way to build the lexer DFA.

### 3.5 Regular definitions for tokens

```
letter      → [A-Za-z]
digit       → [0-9]
ID          → (letter | _) (letter | digit | _)*
INT_LIT     → digit+
FLOAT_LIT   → digit+ . digit+
escape      → \ ( n | t | r | 0 | \ | ' | " )
CHAR_LIT    → ' ( [^'\\\n] | escape ) '
STRING_LIT  → " ( [^"\\\n] | escape )* "
WS          → ( ' ' | \t | \r | \n )+
LINE_CMT    → // [^\n]*
BLOCK_CMT   → /* ( any character sequence not containing */ ) */
```

Additional lexical rules:

1. A number immediately followed by a letter or `_` (e.g. `12abc`) is a **lexical error**
   ("invalid numeric literal"), not two tokens.
2. `3.` and `.5` are **not** valid FLOAT literals. Both sides of the point need digits. This keeps
   the DFA simple and avoids confusion. Write `3.0` and `0.5`.
3. An INT literal must fit in a signed 32-bit integer (`0` … `2147483647`); a larger value is a
   lexical error. (Negative numbers are written with unary minus, e.g. `-5`.)
4. A lone `!` is not a token (only `!=` exists). Logical negation is `NOT`.
5. Identifiers longer than **31 characters** are a lexical error.

---

## 4. Keywords and Reserved Words

Keywords are **case-sensitive** and always **UPPERCASE**. Python++ has **28 reserved words**.
None of them may be used as an identifier.

| Category | Reserved words |
|---|---|
| Program structure | `START`, `STOP` |
| Data types | `INT`, `FLOAT`, `CHAR`, `STRING`, `BOOL`, `VOID` |
| Qualifier | `CONST` |
| Boolean literals | `TRUE`, `FALSE` |
| Selection | `IF`, `ELSE`, `SWITCH`, `CASE`, `DEFAULT` |
| Iteration | `FOR`, `WHILE`, `DO` |
| Jump | `BREAK`, `CONTINUE`, `RETURN` |
| Functions | `FUNC` |
| Input / Output | `INPUT`, `PRINT` |
| Logical operators | `AND`, `OR`, `NOT` |

Notes:

- `INT`, `FLOAT` and `CHAR` are also used as **cast operators** (`INT(3.7)`). This is the same token;
  the parser knows from context which meaning applies (§19.3).
- `PRINT` and `INPUT` are **statements**, not library functions. They are keywords so the grammar
  can treat them specially (they accept any number of arguments of any type).
- Lowercase spellings such as `print` or `int` are **not** keywords; they are ordinary identifiers.
  Because this can confuse beginners, the compiler issues a **warning** when an identifier matches a
  keyword ignoring case (see §29, conflict C3).

---

## 5. Identifiers

### 5.1 Rules

1. Must start with a letter (`A–Z`, `a–z`) or underscore `_`.
2. May continue with letters, digits (`0–9`) and underscores.
3. Maximum length: 31 characters.
4. Case-sensitive: `total`, `Total` and `TOTAL` are three different names.
5. Must not be a reserved word (§4).

| Valid | Invalid | Why invalid |
|---|---|---|
| `count` | `2count` | starts with a digit (lexical error) |
| `total_marks` | `total-marks` | `-` is an operator → parsed as `total - marks` |
| `_temp` | `WHILE` | reserved word |
| `studentAge2` | `my name` | spaces are not allowed (two identifiers) |
| `MAX_SIZE` | `cost$` | `$` is an invalid character |

### 5.2 Recommended naming conventions (style, not enforced)

| Kind | Style | Example |
|---|---|---|
| Variables, parameters | camelCase | `studentAge`, `totalMarks` |
| Functions | camelCase verb | `calculateAverage`, `isEven` |
| Constants | UPPER_SNAKE_CASE | `MAX_SIZE`, `PI` |

---

## 6. Data Types and Literals

### 6.1 Primitive data types

| Type | Meaning | Size (simulated) | Default value | Example literals |
|---|---|---|---|---|
| `INT` | signed whole number | 32-bit, range −2,147,483,648 … 2,147,483,647 | `0` | `0`, `42`, `2026` |
| `FLOAT` | real number | 64-bit IEEE-754 double | `0.0` | `3.14`, `0.5`, `100.0` |
| `CHAR` | one ASCII character | 8-bit | `'\0'` | `'A'`, `'z'`, `'\n'` |
| `STRING` | sequence of characters | variable | `""` (empty) | `"Hello"`, `""`, `"Line\n"` |
| `BOOL` | truth value | 1 byte | `FALSE` | `TRUE`, `FALSE` |

`VOID` is not a data type for variables; it is only used as a function return type meaning
"returns nothing".

### 6.2 Literal details

- **INT literals**: decimal digits only (`0`, `15`, `2026`). No octal/hex forms.
- **FLOAT literals**: digits, a point, digits (`3.14`, `0.0`). No exponent form in v1.0.
- **CHAR literals**: exactly one character or one escape between single quotes. `''` (empty) and
  `'ab'` (two characters) are lexical errors.
- **STRING literals**: zero or more characters between double quotes, on **one line**. A newline
  inside a string is a lexical error (use `\n`).
- **BOOL literals**: the keywords `TRUE` and `FALSE`.

**Escape sequences** (valid in CHAR and STRING literals):

| Escape | Meaning |
|---|---|
| `\n` | newline |
| `\t` | tab |
| `\r` | carriage return |
| `\0` | null character |
| `\\` | backslash |
| `\'` | single quote |
| `\"` | double quote |

Any other escape (e.g. `\q`) is a lexical error.

### 6.3 How values are printed

| Type | Printed as |
|---|---|
| `INT` | decimal digits, e.g. `-12` |
| `FLOAT` | shortest decimal form with at least one digit after the point, e.g. `15.0`, `3.4` |
| `CHAR` | the character itself |
| `STRING` | its characters without quotes |
| `BOOL` | `TRUE` or `FALSE` |

---

## 7. Operators

### 7.1 Arithmetic operators

| Operator | Meaning | Operand types | Result type |
|---|---|---|---|
| `+` | addition | INT/FLOAT | INT if both INT, else FLOAT |
| `+` | concatenation | STRING + STRING | STRING |
| `-` | subtraction | INT/FLOAT | INT if both INT, else FLOAT |
| `*` | multiplication | INT/FLOAT | INT if both INT, else FLOAT |
| `/` | division | INT/FLOAT | INT if both INT (**integer division, truncates toward zero**), else FLOAT |
| `%` | remainder | INT, INT only | INT (sign follows the left operand) |
| unary `-` | negation | INT/FLOAT | same as operand |
| unary `+` | no change | INT/FLOAT | same as operand |

Examples: `7 / 2` → `3`, `7.0 / 2` → `3.5`, `-7 / 2` → `-3`, `7 % 3` → `1`, `-7 % 3` → `-1`.

### 7.2 Relational operators

| Operator | Meaning | Allowed operand types | Result |
|---|---|---|---|
| `>` `<` `>=` `<=` | ordering | INT/FLOAT (mixed allowed); CHAR with CHAR (ASCII order) | BOOL |
| `==` `!=` | equality | any two values of the **same** type; INT with FLOAT allowed | BOOL |

STRING supports only `==` and `!=` (no ordering). BOOL supports only `==` and `!=`.

### 7.3 Logical operators

| Operator | Meaning | Operands | Result |
|---|---|---|---|
| `AND` | true if both are true | BOOL, BOOL | BOOL |
| `OR` | true if at least one is true | BOOL, BOOL | BOOL |
| `NOT` | inverts a truth value | BOOL | BOOL |

**Short-circuit evaluation**: in `a AND b`, `b` is not evaluated if `a` is `FALSE`; in `a OR b`, `b`
is not evaluated if `a` is `TRUE`. (This matters when `b` calls a function, and is naturally produced
by the jump-based TAC translation of booleans.)

### 7.4 Assignment operators

| Operator | Example | Equivalent to |
|---|---|---|
| `=` | `x = 5;` | — |
| `+=` | `x += 3;` | `x = x + 3;` |
| `-=` | `x -= 3;` | `x = x - 3;` |
| `*=` | `x *= 3;` | `x = x * 3;` |
| `/=` | `x /= 3;` | `x = x / 3;` |
| `%=` | `x %= 3;` | `x = x % 3;` |

Assignment is a **statement**, not an expression. It has no value and cannot appear inside another
expression. Chained assignment (`a = b = 0;`) is therefore a syntax error.

### 7.5 Other operators / punctuators

| Symbol | Use |
|---|---|
| `( )` | grouping, function calls, casts, statement headers |
| `[ ]` | array size and array indexing |
| `{ }` | blocks and array initialiser lists |
| `,` | separates arguments, parameters, declarators, list elements |
| `;` | ends a statement |
| `:` | follows a `CASE` label or `DEFAULT` |

---

## 8. Operator Precedence and Associativity

From **highest** (binds tightest) to **lowest**:

| Level | Operators | Description | Associativity |
|---|---|---|---|
| 1 | `( )` `[ ]` `f( )` `INT( )` | grouping, indexing, call, cast | left to right |
| 2 | unary `-`, unary `+` | sign | right to left |
| 3 | `*` `/` `%` | multiplicative | left to right |
| 4 | `+` `-` | additive | left to right |
| 5 | `<` `<=` `>` `>=` | relational | **non-associative** |
| 6 | `==` `!=` | equality | **non-associative** |
| 7 | `NOT` | logical negation | right to left |
| 8 | `AND` | logical and | left to right |
| 9 | `OR` | logical or | left to right |

Assignment operators are not in the table because assignment is a statement.

Examples:

| Expression | Parsed as |
|---|---|
| `2 + 3 * 4` | `2 + (3 * 4)` = 14 |
| `10 - 4 - 3` | `(10 - 4) - 3` = 3 (left-assoc) |
| `-x * y` | `(-x) * y` |
| `a + b > c * d` | `(a + b) > (c * d)` |
| `a < b == c < d` | `(a < b) == (c < d)` (BOOL == BOOL) |
| `a < b < c` | **syntax error** (relational is non-associative) |
| `NOT x > 5` | `NOT (x > 5)` |
| `NOT a AND b` | `(NOT a) AND b` |
| `a OR b AND c` | `a OR (b AND c)` |
| `x == NOT y` | **syntax error** — write `x == (NOT y)` |

**Why `NOT` is below comparisons**: in C, `!x > 5` means `(!x) > 5`, which is a type error in a
strongly typed language. Placing `NOT` below comparisons (as Python does) makes `NOT x > 5` mean what
it reads like. The cost is that `NOT` cannot appear directly as an operand of `==`; parentheses are
needed, exactly like in Python.

---

## 9. Program Structure

A Python++ source file has two parts:

1. **Global part** (optional): global variable/constant declarations and function definitions, in any
   order.
2. **Main part** (required): the statements between `START` and `STOP`.

```
// ---- global part ----
CONST INT LIMIT = 10;          // global constant
INT counter = 0;               // global variable

FUNC INT square(INT n) {       // function definition
    RETURN n * n;
}

// ---- main part ----
START
    PRINT(square(LIMIT));
STOP
```

Rules:

- Exactly one `START` and one `STOP` per file; `START` and `STOP` take **no semicolon**.
- Nothing may follow `STOP` except whitespace and comments.
- Functions may **only** be defined in the global part (never inside `START…STOP` or inside other
  functions).
- Execution begins at the first statement after `START` and ends at `STOP`.
- `RETURN` is not allowed in the main part.

---

## 10. Variable Declaration and Assignment

### 10.1 Declaration forms

```
INT age;                        // declaration, default value 0
INT age = 20;                   // declaration with initialisation
INT a = 1, b, c = a + 2;        // several declarators of the same type
FLOAT gpa = 3.5;
CHAR grade = 'A';
STRING name = "Sara";
BOOL done = FALSE;
CONST FLOAT PI = 3.14159;       // constant: must be initialised, cannot change
```

Rules:

1. A variable must be **declared before it is used** (top-to-bottom order).
2. Declarations may appear anywhere a statement may appear (not only at the top of a block).
3. A name may be declared **only once per scope** (§18).
4. An uninitialised variable gets the **default value** of its type (§6.1). The compiler may warn
   "variable used before being assigned".
5. The initialiser expression's type must be **assignment-compatible** with the declared type (§19).
6. `CONST` declarations: exactly one name, must have an initialiser, cannot be an array, and the
   name may never appear on the left side of an assignment or in `INPUT`.
7. In `INT a = 1, b, c = a + 2;` declarators are processed **left to right**, so `c` may use `a`.

### 10.2 Assignment

```
age = 21;
age += 1;
marks[2] = 95;
total = total + marks[i] * 2;
```

The left side must be a variable or an array element (an **l-value**). It cannot be a constant, a
literal, a function name or a whole array.

---

## 11. Conditional Statements

### 11.1 Forms

```
IF (condition) {
    statements
}

IF (condition) {
    statements
} ELSE {
    statements
}

IF (condition1) {
    statements
} ELSE IF (condition2) {
    statements
} ELSE {
    statements
}
```

### 11.2 Rules

1. The condition must be enclosed in parentheses and have type **BOOL**.
2. Each branch body must be a **block** `{ … }`, even if it holds one statement.
3. `ELSE IF` is not a separate keyword: it is `ELSE` followed directly by another `IF` statement.
   This gives unlimited `ELSE IF` chains without extra grammar.
4. IFs may be nested to any depth inside blocks.
5. Each block opens a new scope.

Nested example:

```
IF (marks >= 50) {
    IF (attendance >= 75) {
        PRINT("Pass");
    } ELSE {
        PRINT("Short attendance");
    }
} ELSE {
    PRINT("Fail");
}
```

---

## 12. SWITCH-CASE

### 12.1 Form

```
SWITCH (expression) {
    CASE 1: {
        statements
    }
    CASE 2: {
        statements
    }
    DEFAULT: {
        statements
    }
}
```

### 12.2 Rules

1. The switch expression must have type **INT** or **CHAR**.
2. Each `CASE` label must be a **literal** of the same type: an INT literal (optionally with a
   leading `-`) or a CHAR literal. Variables and general expressions are not allowed as labels
   (they must be known at compile time).
3. Case labels must be **unique** within one SWITCH (duplicate → semantic error).
4. `DEFAULT` is optional, may appear at most once, and must be the **last** clause
   (enforced by the grammar).
5. Each clause's body is a block. **There is no fall-through**: after a case's block finishes,
   control jumps to the end of the SWITCH.
6. `BREAK` inside a case block is allowed and exits the SWITCH early (§13.5).
7. If no label matches and there is no `DEFAULT`, nothing happens.
8. A SWITCH with no CASE and no DEFAULT is legal but produces a warning.

**Design reason for no fall-through**: in C/C++, forgetting `break` silently runs the next case.
Python++ removes that bug entirely. Because each case has its own block, translation to TAC is a
simple chain of comparisons and jumps (or a jump table).

---

## 13. Loops, BREAK and CONTINUE

### 13.1 FOR loop (three-part loop)

```
FOR (initialization; condition; update) {
    statements
}
```

```
FOR (INT i = 1; i <= 10; i += 1) {      // i = 1, 2, ..., 10
    statements
}

FOR (INT i = 20; i >= 0; i -= 5) {      // i = 20, 15, 10, 5, 0
    statements
}

INT k;
FOR (k = 1; k < n; k *= 2) {            // uses an existing variable: 1, 2, 4, 8, ...
    statements
}

FOR (;;) {                              // all parts empty: loops until BREAK
    statements
}
```

**The three parts** (each one is optional):

| Part | What may appear | If empty |
|---|---|---|
| Initialization | **one** variable declaration with initializer (`INT i = 0`), **or** one assignment (`i = 0`, `i += 2`, `arr[0] = 1`) | nothing is done |
| Condition | one expression of type **BOOL** | treated as `TRUE` (loop until `BREAK`) |
| Update | **one** assignment, using any assignment operator (`i += 1`, `i = i * 2`) | nothing is done |

Rules:

1. The two `;` inside the parentheses are **separators**, not statement terminators; they are always
   required, even if a part is empty (`FOR (;;)`).
2. A variable declared in the initialization part is visible in the condition, the update and the
   body, **and nowhere else** (it is in its own loop scope, §18). It may be of any scalar type, but it
   cannot be a `CONST` or an array.
3. The condition must have type **BOOL** (`FOR (INT i = 3; i; i -= 1)` is an error; write `i != 0`).
4. The update must be an **assignment**. Python++ has no `++`/`--` operators, so write `i += 1`.
   A function call or bare expression (`i + 1`) is not allowed in the update.
5. Only **one** initialization and **one** update are allowed (no comma lists like C's
   `i = 0, j = 10`). This keeps the grammar and the TAC simple.
6. The body must be a block. Variables may be changed in the body, including the loop variable
   (same as C++); the programmer is responsible for termination.
7. All normal type rules apply to the header (e.g. `FOR (INT i = 2.5; …)` is a type mismatch).

**Execution order**:

1. Run the initialization once.
2. Evaluate the condition; if it is `FALSE`, leave the loop.
3. Run the body.
4. Run the update, then go back to step 2.

Equivalent meaning:

```
initialization;
L_test:   if NOT condition goto L_exit;
          body;
L_update: update;                 // CONTINUE jumps here
          goto L_test;
L_exit:                           // BREAK jumps here
```

### 13.2 WHILE loop (pre-test)

```
WHILE (condition) {
    statements
}
```

The condition (type BOOL) is tested **before** each iteration; the body may run zero times.

### 13.3 DO-WHILE loop (post-test)

```
DO {
    statements
} WHILE (condition);
```

The body runs **at least once**; the condition (BOOL) is tested **after** each iteration.
Note the semicolon after the closing `)` — it marks the end of the statement, because a DO-WHILE
does not end with a block.

### 13.4 Comparison

| Loop | Test position | Minimum iterations | Typical use |
|---|---|---|---|
| FOR | before | 0 | counting loops: initialization, test and update in one header |
| WHILE | before | 0 | repeat while a condition holds |
| DO-WHILE | after | 1 | menus, input validation |

### 13.5 BREAK and CONTINUE

| Statement | Allowed inside | Effect |
|---|---|---|
| `BREAK;` | any loop or SWITCH | exits the **innermost** enclosing loop or SWITCH |
| `CONTINUE;` | any loop | skips to the next iteration of the **innermost** loop (in FOR: goes to the **update** part; in WHILE/DO-WHILE: goes to the condition test) |

Using `BREAK` outside a loop/SWITCH, or `CONTINUE` outside a loop, is a **semantic error**.
`CONTINUE` inside a SWITCH that is inside a loop applies to the loop.

---

## 14. Functions

### 14.1 Declaration

```
FUNC return_type name(type1 param1, type2 param2, ...) {
    statements
}
```

```
FUNC INT add(INT a, INT b) {
    RETURN a + b;
}

FUNC VOID showLine() {
    PRINT("----------");
}
```

### 14.2 Rules

1. Functions are defined only in the global part (before `START`).
2. The return type is one of the five data types or `VOID`.
3. Parameters are **scalar** values (INT, FLOAT, CHAR, STRING, BOOL), passed **by value**: changing a
   parameter does not affect the caller's variable.
4. Arrays cannot be parameters or return values in v1.0 (use a global array instead — see §29, C12).
5. Function names must be unique (no overloading), and must not clash with global variable names.
6. A function may call any function defined in the file, **including itself (recursion)** and
   functions defined later in the file. (The compiler first collects all function signatures, then
   checks bodies — a two-pass approach.)
7. Parameter names must be distinct; the function body's top-level block is the **same scope** as the
   parameters, so `FUNC INT f(INT x) { INT x; … }` is a redeclaration error.
8. Functions can see global variables declared **before** the function definition, but never the
   variables of `START…STOP`.

### 14.3 RETURN

- `RETURN expression;` — in a non-VOID function; the expression type must be assignment-compatible
  with the return type (e.g. returning an INT from a FLOAT function is allowed).
- `RETURN;` — only in a VOID function. A VOID function may also simply reach its closing `}`.
- **Missing return check** (conservative, easy to implement): a non-VOID function's body must
  "always return". A statement list always returns if its **last statement** always returns, where:
  - `RETURN e;` always returns;
  - an `IF … ELSE …` (including `ELSE IF` chains ending in `ELSE`) always returns if **every**
    branch always returns;
  - a `SWITCH` with `DEFAULT` always returns if every clause always returns;
  - a block `{ … }` always returns if its statement list does.
  Otherwise: semantic error "function 'f' may not return a value".

### 14.4 Calling

- As an **expression** (non-VOID functions): `x = add(2, 3) * 4;`
- As a **statement** (any function; the returned value, if any, is discarded): `showLine();`
- The number of arguments must equal the number of parameters, and each argument must be
  assignment-compatible with its parameter's type (INT argument → FLOAT parameter is allowed).
- Arguments are evaluated **left to right**.
- A VOID function used inside an expression is a semantic error.

---

## 15. Arrays

### 15.1 Declaration and initialisation

```
INT marks[5];                              // 5 elements, all 0
INT primes[5] = {2, 3, 5, 7, 11};          // fully initialised
FLOAT prices[4] = {9.5, 12.0};             // partial: remaining elements = 0.0
CHAR vowels[5] = {'a', 'e', 'i', 'o', 'u'};
STRING names[3] = {"Ali", "Sara", "Zain"};
BOOL flags[2];                             // FALSE, FALSE
```

### 15.2 Rules

1. Arrays are **one-dimensional** and of **fixed size**.
2. The size must be a **positive INT literal** (`[0]`, `[-3]`, `[n]` are errors). This lets the
   compiler know the size at compile time for storage allocation.
3. The initialiser list may have **at most** `size` elements; missing elements get the default value.
   Too many elements → semantic error. Each element must be assignment-compatible with the element type.
4. Indexing starts at **0**. Valid indices: `0 … size-1`.
5. The index expression must be of type **INT**.
6. A constant index outside the range (e.g. `marks[5]` for size 5) is a **compile-time** error;
   a computed index outside the range is a **runtime** error.
7. Arrays cannot be assigned as a whole (`a = b;` for arrays is an error), compared, printed as a
   whole, or used without an index in an expression.
8. `CONST` arrays are not supported.

### 15.3 Usage

```
marks[0] = 85;
marks[i + 1] = marks[i] * 2;
INPUT(marks[3]);
PRINT("First mark: ", marks[0]);
```

---

## 16. Input and Output

### 16.1 PRINT

```
PRINT(expression1, expression2, ...);
PRINT();                                  // prints an empty line
```

- Evaluates each argument left to right, prints them **one after another with no separator**, then
  prints a **newline**.
- Arguments may be of any of the five types (formats in §6.3). Whole arrays and VOID function calls
  are not allowed.

```
PRINT("Hello, World!");
PRINT("Sum = ", a + b);              // Sum = 15
PRINT(name, " is ", age, " years old");
```

### 16.2 INPUT

```
INPUT(variable1, variable2, ...);
```

- Each target must be a declared, non-CONST variable or an array element.
- Values are read in order from standard input:
  - INT, FLOAT: the next whitespace-separated token, which must be a valid number of that type
    (an INT value is accepted for a FLOAT target);
  - CHAR: the next non-whitespace character;
  - BOOL: the next token, which must be `TRUE` or `FALSE`;
  - STRING: the **rest of the current line** (or the next line, if the current one is used up),
    without the newline.
- Invalid input (e.g. `abc` for an INT) is a **runtime error**.

```
INT age;
STRING name;
INPUT(name);
INPUT(age);
```

---

## 17. Comments

| Kind | Syntax | Example |
|---|---|---|
| Single-line | `//` up to end of line | `INT x = 5;   // initial value` |
| Multi-line | `/*` … `*/`, may span lines | see below |

```
/* This program calculates
   the average of five numbers. */
```

Rules:

1. Comments are removed by the lexer and produce no tokens (they act like whitespace).
2. Comment markers inside a string literal are ordinary characters: `"http://site"` is a string.
3. Multi-line comments **do not nest**. In `/* a /* b */ c */`, the comment ends at the first `*/`;
   the remaining `c */` is then scanned as code (and causes an error).
4. An unterminated `/*` (no closing `*/` before end of file) is a lexical error.

---

## 18. Scope and Naming Rules

### 18.1 Scope levels

| Scope | Created by | Contains |
|---|---|---|
| Global (level 0) | the file | global variables, constants, all function names |
| Function | `FUNC … (params) {` | parameters + the function body's top-level declarations |
| Main | `START … STOP` | variables declared directly in the main part |
| Block | every `{ … }` (IF/ELSE/loop/CASE bodies, nested blocks) | declarations inside that block |
| FOR header | `FOR (INT i = …; …; …)` | the variable `i` declared in the initialization part, visible in the condition, update and body only |

Scopes nest, and lookup uses **static (lexical) scoping**: a name is searched in the current scope,
then each enclosing scope outward, ending at global. The symbol table is therefore a **stack of
scopes** (or a chained table), which is exactly the structure studied in the course.

### 18.2 Rules

1. **Declare before use**: variables are visible from their declaration point to the end of their
   scope. (Functions are visible everywhere in the file.)
2. **No redeclaration in the same scope**: `INT x; FLOAT x;` in one scope is an error.
3. **Shadowing is allowed** in an inner scope: an inner `x` hides an outer `x`. The compiler issues a
   warning, because shadowing is often accidental.
4. Global names (variables and functions) share **one namespace**: a function and a global variable
   may not have the same name.
5. Main-part variables are **not visible** inside functions.
6. Variables are destroyed when their scope ends (stack allocation); globals live for the whole run.

```
INT x = 1;                     // global x
START
    INT y = 2;                 // main-scope y
    IF (y > 0) {
        INT x = 10;            // shadows global x (warning)
        PRINT(x);              // 10
    }
    PRINT(x);                  // 1 (global x)
STOP
```

---

## 19. Type Compatibility and Conversion

### 19.1 Assignment compatibility

"Target ← value" is allowed if:

| Target type | Allowed value types |
|---|---|
| INT | INT |
| FLOAT | FLOAT, **INT** (implicitly widened) |
| CHAR | CHAR |
| STRING | STRING |
| BOOL | BOOL |

The same rule applies to initialisation, `RETURN e`, argument → parameter passing, array initialiser
elements, and compound assignment (`x += e` is valid only if `x = x + e` is valid).

FLOAT → INT is **never implicit** (it would lose information). Use `INT(f)`.

### 19.2 Expression typing summary

| Operator | Operand types | Result |
|---|---|---|
| `+ - * /` | INT, INT | INT |
| `+ - * /` | INT/FLOAT mixed or FLOAT, FLOAT | FLOAT (INT operand widened) |
| `+` | STRING, STRING | STRING |
| `%` | INT, INT | INT |
| unary `- +` | INT or FLOAT | same |
| `< <= > >=` | numeric, numeric | BOOL |
| `< <= > >=` | CHAR, CHAR | BOOL |
| `== !=` | numeric, numeric; or two operands of the same type | BOOL |
| `AND OR` | BOOL, BOOL | BOOL |
| `NOT` | BOOL | BOOL |
| anything else | — | **type error** |

### 19.3 Explicit conversion (casts)

Syntax: `INT(expr)`, `FLOAT(expr)`, `CHAR(expr)`.

| Cast | From | Result |
|---|---|---|
| `INT(x)` | FLOAT | truncated toward zero: `INT(3.9)` = 3, `INT(-3.9)` = -3 |
| `INT(x)` | CHAR | ASCII code: `INT('A')` = 65 |
| `INT(x)` | BOOL | `TRUE` → 1, `FALSE` → 0 |
| `INT(x)` | INT | unchanged |
| `FLOAT(x)` | INT, FLOAT | `FLOAT(7)` = 7.0 |
| `CHAR(x)` | INT | character with that ASCII code (0–127, else runtime error) |
| `CHAR(x)` | CHAR | unchanged |

All other casts (e.g. `INT("12")`, `CHAR(2.5)`, `FLOAT('a')`) are semantic errors. There is no
`STRING(…)` or `BOOL(…)` cast in v1.0.

### 19.4 Where conversions happen in the compiler

The semantic analyser inserts an explicit **conversion node** (e.g. `IntToFloat`) into the AST
wherever implicit widening happens. Later phases then see every conversion explicitly, and the TAC
contains instructions like `t1 = (float) a`.

---

## 20. Error-Handling Rules

### 20.1 Error categories

| Category | Detected by | Examples |
|---|---|---|
| **Lexical** | lexer (Phase 2) | invalid character, unterminated string/comment, malformed number, bad escape, identifier too long |
| **Syntax** | parser (Phase 3) | missing `;`, unbalanced braces, missing `START`/`STOP`, misplaced `ELSE`, `CASE` after `DEFAULT` |
| **Semantic** | semantic analyser (Phase 4) | undeclared/redeclared names, type mismatches, wrong argument count, misuse of `BREAK`, assignment to `CONST` |
| **Runtime** | generated code / simulator (Phase 7) | division by zero, array index out of bounds, invalid input |
| **Warning** (non-fatal) | lexer/semantic analyser | shadowing, unused variable, identifier resembling a keyword, empty SWITCH |

### 20.2 Message format

```
[<Category> Error] line <L>, col <C>: <message>
```

Examples:

```
[Lexical Error]  line 4, col 17: unterminated string literal
[Syntax Error]   line 7, col 5: expected ';' after expression, found 'PRINT'
[Semantic Error] line 9, col 9: variable 'total' is not declared
[Runtime Error]  line 12: division by zero
[Warning]        line 3, col 9: 'print' looks like keyword 'PRINT'
```

### 20.3 Complete list of semantic checks

1. Variable/array/function used but not declared.
2. Name redeclared in the same scope (including parameter vs. function-body top level).
3. Function name clashes with a global variable name.
4. Type mismatch in assignment, initialisation, RETURN, or argument passing (§19.1).
5. Invalid operand types for an operator (§19.2).
6. Condition of IF / WHILE / DO-WHILE is not BOOL.
7. Assignment to a `CONST`, or `CONST` used in INPUT, or `CONST` without initialiser.
8. Array size not a positive INT literal; too many initialiser elements.
9. Indexing a non-array; using an array without an index; index not INT; constant index out of range.
10. Calling a non-function; wrong number of arguments; argument type mismatch.
11. VOID function used in an expression or PRINT.
12. `RETURN e;` in a VOID function; `RETURN;` in a non-VOID function; RETURN in the main part.
13. Non-VOID function may not return a value (§14.3).
14. `BREAK` outside loop/SWITCH; `CONTINUE` outside loop.
15. SWITCH expression not INT/CHAR; case label type differs; duplicate case labels.
16. FOR condition not BOOL; FOR header declaration/assignment type mismatch; FOR header variable
    used outside the loop (reported as undeclared). (A `CONST` or array declaration in the header
    is already rejected by the grammar.)
17. Invalid cast (§19.3).
18. Division or modulus by the constant `0`.

### 20.4 Error recovery strategy

- **Lexer**: report the bad character/token, skip it, and continue scanning (so later errors are also
  found).
- **Parser**: **panic-mode recovery**. On a syntax error, report it, then discard tokens until a
  **synchronising token** is found: `;`, `}`, `STOP`, or the start of a statement keyword
  (`IF`, `WHILE`, `FOR`, `DO`, `SWITCH`, `PRINT`, `INPUT`, `RETURN`, a type keyword). Then resume.
  Phrase-level recovery may be added for very common cases (e.g. insert a missing `;`).
- **Semantic analyser**: report the error, give the erroneous expression the special type `ERROR`
  (which is compatible with everything) to avoid cascades of follow-on errors, and continue.
- Compilation **stops before code generation** if any error (not warning) occurred.
- After **25** errors the compiler stops and prints "too many errors".

---

## 21. Formal Grammar (BNF)

### 21.1 Notation

- `<name>` is a non-terminal.
- UPPERCASE words (`IF`, `INT`) and quoted symbols (`';'`, `'{'`) are terminals (tokens).
- `ID`, `INT_LIT`, `FLOAT_LIT`, `CHAR_LIT`, `STRING_LIT` are token classes from the lexer.
- `ε` is the empty string. `|` separates alternatives.

This section gives the **natural grammar** (G1). It uses left recursion for lists and left-associative
operators, which is the preferred form for **LR parsers** (shift-reduce, SLR, CLR, LALR) and for
building ASTs with the correct associativity. Section 22 transforms it into an **LL(1)** grammar (G2)
for recursive-descent and predictive parsing.

### 21.2 Grammar G1 — programs and declarations

```
 1  <program>          ::= <global-list> START <stmt-list> STOP

 2  <global-list>      ::= <global-list> <global-decl>
 3                      |  ε
 4  <global-decl>      ::= <func-decl>
 5                      |  <var-decl>

 6  <var-decl>         ::= <type> <declarator-list> ';'
 7                      |  CONST <type> ID '=' <expr> ';'
 8  <declarator-list>  ::= <declarator-list> ',' <declarator>
 9                      |  <declarator>
10  <declarator>       ::= ID
11                      |  ID '=' <expr>
12                      |  ID '[' INT_LIT ']'
13                      |  ID '[' INT_LIT ']' '=' '{' <expr-list> '}'
14  <type>             ::= INT | FLOAT | CHAR | STRING | BOOL
```

### 21.3 Grammar G1 — functions

```
15  <func-decl>        ::= FUNC <ret-type> ID '(' <param-list> ')' <block>
16                      |  FUNC <ret-type> ID '(' ')' <block>
17  <ret-type>         ::= <type> | VOID
18  <param-list>       ::= <param-list> ',' <param>
19                      |  <param>
20  <param>            ::= <type> ID
21  <func-call>        ::= ID '(' <expr-list> ')'
22                      |  ID '(' ')'
23  <expr-list>        ::= <expr-list> ',' <expr>
24                      |  <expr>
```

### 21.4 Grammar G1 — statements

```
25  <stmt-list>        ::= <stmt-list> <stmt>
26                      |  ε
27  <stmt>             ::= <var-decl>
28                      |  <assign-stmt>
29                      |  <call-stmt>
30                      |  <if-stmt>
31                      |  <switch-stmt>
32                      |  <for-stmt>
33                      |  <while-stmt>
34                      |  <do-while-stmt>
35                      |  <input-stmt>
36                      |  <print-stmt>
37                      |  <return-stmt>
38                      |  <break-stmt>
39                      |  <continue-stmt>
40                      |  <block>
41  <block>            ::= '{' <stmt-list> '}'

42  <assign-stmt>      ::= <simple-assign> ';'
43  <lvalue>           ::= ID
44                      |  ID '[' <expr> ']'
45  <assign-op>        ::= '=' | '+=' | '-=' | '*=' | '/=' | '%='
46  <call-stmt>        ::= <func-call> ';'

47  <return-stmt>      ::= RETURN <expr> ';'
48                      |  RETURN ';'
49  <break-stmt>       ::= BREAK ';'
50  <continue-stmt>    ::= CONTINUE ';'
```

### 21.5 Grammar G1 — conditionals and SWITCH

```
51  <if-stmt>          ::= IF '(' <expr> ')' <block>
52                      |  IF '(' <expr> ')' <block> ELSE <block>
53                      |  IF '(' <expr> ')' <block> ELSE <if-stmt>

54  <switch-stmt>      ::= SWITCH '(' <expr> ')' '{' <case-list> <default-part> '}'
55  <case-list>        ::= <case-list> <case-clause>
56                      |  ε
57  <case-clause>      ::= CASE <case-label> ':' <block>
58  <case-label>       ::= INT_LIT | '-' INT_LIT | CHAR_LIT
59  <default-part>     ::= DEFAULT ':' <block>
60                      |  ε
```

### 21.6 Grammar G1 — loops

```
61  <for-stmt>         ::= FOR '(' <for-init> ';' <for-cond> ';' <for-update> ')' <block>
62  <for-init>         ::= <type> ID '=' <expr>
63                      |  <simple-assign>
64                      |  ε
65  <for-cond>         ::= <expr>
66                      |  ε
67  <for-update>       ::= <simple-assign>
68                      |  ε
69  <simple-assign>    ::= <lvalue> <assign-op> <expr>
70  <while-stmt>       ::= WHILE '(' <expr> ')' <block>
71  <do-while-stmt>    ::= DO <block> WHILE '(' <expr> ')' ';'
```

### 21.7 Grammar G1 — input / output

```
72  <input-stmt>       ::= INPUT '(' <lvalue-list> ')' ';'
73  <lvalue-list>      ::= <lvalue-list> ',' <lvalue>
74                      |  <lvalue>
75  <print-stmt>       ::= PRINT '(' <expr-list> ')' ';'
76                      |  PRINT '(' ')' ';'
```

### 21.8 Grammar G1 — expressions

One non-terminal per precedence level (lowest first). Left-recursive rules give
**left associativity**; rules of the form `A op A | A` give **non-associativity**; right-recursive
unary rules give **right associativity**.

```
77  <expr>             ::= <expr> OR <and-expr>
78                      |  <and-expr>
79  <and-expr>         ::= <and-expr> AND <not-expr>
80                      |  <not-expr>
81  <not-expr>         ::= NOT <not-expr>
82                      |  <eq-expr>
83  <eq-expr>          ::= <rel-expr> <eq-op> <rel-expr>
84                      |  <rel-expr>
85  <rel-expr>         ::= <add-expr> <rel-op> <add-expr>
86                      |  <add-expr>
87  <add-expr>         ::= <add-expr> <add-op> <mul-expr>
88                      |  <mul-expr>
89  <mul-expr>         ::= <mul-expr> <mul-op> <unary-expr>
90                      |  <unary-expr>
91  <unary-expr>       ::= '-' <unary-expr>
92                      |  '+' <unary-expr>
93                      |  <primary>
94  <primary>          ::= INT_LIT | FLOAT_LIT | CHAR_LIT | STRING_LIT | TRUE | FALSE
95                      |  ID
96                      |  ID '[' <expr> ']'
97                      |  <func-call>
98                      |  '(' <expr> ')'
99                      |  <cast-type> '(' <expr> ')'
100 <cast-type>        ::= INT | FLOAT | CHAR

101 <eq-op>            ::= '==' | '!='
102 <rel-op>           ::= '<' | '<=' | '>' | '>='
103 <add-op>           ::= '+' | '-'
104 <mul-op>           ::= '*' | '/' | '%'
```

### 21.9 Consistency notes

- Every syntax form shown in §9–§17 is generated by G1, and every program generated by G1 has one of
  those forms. Rules that a CFG cannot express (declare-before-use, types, BREAK placement, unique
  case labels, array sizes > 0, etc.) are **semantic rules** listed in §20.3.
- Functions can only appear via `<global-decl>`, so nested functions are syntax errors.
- `<stmt>` has no "expression statement": a lone `a + b;` is a syntax error (it would do nothing).
  Only function calls may be used as statements.
- `{` begins a block in statement context and an initialiser list only after `ID [ INT_LIT ] =`;
  the contexts never overlap.

---

## 22. Grammar Transformations: Left Recursion and Left Factoring

Top-down parsers (recursive descent, LL(1)) **cannot** use G1 directly:

1. **Left recursion** (e.g. `<expr> ::= <expr> OR <and-expr>`) makes a recursive-descent parser call
   `expr()` forever without consuming input.
2. **Common prefixes** (e.g. three `IF` alternatives starting with `IF ( <expr> ) <block>`) make it
   impossible to choose an alternative by looking at one token.

### 22.1 Left recursion analysis

Immediate left recursion exists in G1 rules 2, 8, 18, 23, 25, 55, 73 (lists) and 77, 79, 87, 89
(left-associative operators).

**Indirect left recursion check**: a non-terminal `A` is indirectly left-recursive if
`A ⇒+ A α` through other non-terminals. In G1, the left-most symbols of the expression chain are
`<expr> → <and-expr> → <not-expr> → <eq-expr> → <rel-expr> → <add-expr> → <mul-expr> → <unary-expr>
→ <primary>`, and `<primary>` always begins with a terminal or with `<func-call>` / `<cast-type>`,
which also begin with terminals (`ID`, `INT`, `FLOAT`, `CHAR`). The only way back to `<expr>` is
after `'('` or `'['`, i.e. after consuming a token. Statement and declaration non-terminals begin
with keywords, `ID`, or `'{'`. Therefore **G1 has no indirect left recursion**; only immediate
left recursion needs removal.

**Elimination rule**: `A ::= A α | β` becomes

```
A  ::= β A'
A' ::= α A' | ε
```

Applying it:

| Original (G1) | Transformed (G2) |
|---|---|
| `<expr> ::= <expr> OR <and-expr> \| <and-expr>` | `<expr> ::= <and-expr> <or-tail>`<br>`<or-tail> ::= OR <and-expr> <or-tail> \| ε` |
| `<and-expr> ::= <and-expr> AND <not-expr> \| <not-expr>` | `<and-expr> ::= <not-expr> <and-tail>`<br>`<and-tail> ::= AND <not-expr> <and-tail> \| ε` |
| `<add-expr> ::= <add-expr> <add-op> <mul-expr> \| <mul-expr>` | `<add-expr> ::= <mul-expr> <add-tail>`<br>`<add-tail> ::= <add-op> <mul-expr> <add-tail> \| ε` |
| `<mul-expr> ::= <mul-expr> <mul-op> <unary-expr> \| <unary-expr>` | `<mul-expr> ::= <unary-expr> <mul-tail>`<br>`<mul-tail> ::= <mul-op> <unary-expr> <mul-tail> \| ε` |
| `<global-list> ::= <global-list> <global-decl> \| ε` | `<global-list> ::= <global-decl> <global-list> \| ε` |
| `<stmt-list> ::= <stmt-list> <stmt> \| ε` | `<stmt-list> ::= <stmt> <stmt-list> \| ε` |
| `<case-list> ::= <case-list> <case-clause> \| ε` | `<case-list> ::= <case-clause> <case-list> \| ε` |
| `<declarator-list> ::= <declarator-list> ',' <declarator> \| <declarator>` | `<declarator> <more-declarators>`<br>`<more-declarators> ::= ',' <declarator> <more-declarators> \| ε` |
| `<param-list>`, `<expr-list>`, `<lvalue-list>` | same pattern (`<more-params>`, `<more-args>`, `<more-lvalues>`) |

(For lists where `β = ε`, e.g. `A ::= A x | ε`, the result `A ::= x A | ε` generates the same
language `x*`.)

**Associativity is not lost**: the transformed grammar parses `a - b - c` as
`a (- b (- c))` in the tree shape, but the semantic actions in a tail rule carry an **inherited
attribute** (the left operand so far), producing the correct left-associative AST `((a - b) - c)`.
This is the standard L-attributed technique (§28.3).

### 22.2 Left factoring

**Rule**: `A ::= α β1 | α β2` becomes `A ::= α A'`, `A' ::= β1 | β2`.

| Where | Common prefix | Factored form (G2) |
|---|---|---|
| IF statement (51–53) | `IF ( <expr> ) <block>` | `<if-stmt> ::= IF '(' <expr> ')' <block> <else-part>`<br>`<else-part> ::= ELSE <else-tail> \| ε`<br>`<else-tail> ::= <block> \| <if-stmt>` |
| Assignment vs. call statement (42–46) | `ID` | `<id-stmt> ::= ID <id-tail> ';'`<br>`<id-tail> ::= <assign-op> <expr> \| '[' <expr> ']' <assign-op> <expr> \| '(' <arg-list-opt> ')'` |
| Declarator (10–13) | `ID` | `<declarator> ::= ID <decl-tail>`<br>`<decl-tail> ::= '=' <expr> \| '[' INT_LIT ']' <array-init-opt> \| ε`<br>`<array-init-opt> ::= '=' '{' <expr-list> '}' \| ε` |
| Function declaration (15–16) | `FUNC <ret-type> ID (` | `… '(' <param-list-opt> ')' <block>` |
| Function call / PRINT (21–22, 75–76) | `ID (` / `PRINT (` | `<arg-list-opt> ::= <expr> <more-args> \| ε` |
| RETURN (47–48) | `RETURN` | `<return-stmt> ::= RETURN <return-value> ';'`<br>`<return-value> ::= <expr> \| ε` |
| Equality / relational (83–86) | `<rel-expr>` / `<add-expr>` | `<eq-expr> ::= <rel-expr> <eq-tail>`, `<eq-tail> ::= <eq-op> <rel-expr> \| ε` (same for `<rel-tail>`) |
| Primary with ID (95–97) | `ID` | `ID <id-suffix>`, `<id-suffix> ::= '[' <expr> ']' \| '(' <arg-list-opt> ')' \| ε` |
| lvalue (43–44) | `ID` | `<lvalue> ::= ID <index-opt>`, `<index-opt> ::= '[' <expr> ']' \| ε` |

The FOR header (rules 61–69) needs **no** factoring: `<for-init>` alternatives start with a type
keyword, `ID`, or nothing (`;` follows), and `<for-cond>` / `<for-update>` are simply optional parts
written with ε-alternatives. Note that `<simple-assign>` (used in the FOR header) does **not** start
with the same prefix problem as statements, because a function call is not allowed there.

### 22.3 Grammar G2 — complete LL(1) grammar

This is the grammar the recursive-descent and LL(1) parsers will use. It generates exactly the
same language as G1.

```
-- Program
<program>          ::= <global-list> START <stmt-list> STOP
<global-list>      ::= <global-decl> <global-list> | ε
<global-decl>      ::= <func-decl> | <var-decl>

-- Declarations
<var-decl>         ::= CONST <type> ID '=' <expr> ';'
                    |  <type> <declarator> <more-declarators> ';'
<declarator>       ::= ID <decl-tail>
<decl-tail>        ::= '=' <expr>
                    |  '[' INT_LIT ']' <array-init-opt>
                    |  ε
<array-init-opt>   ::= '=' '{' <expr-list> '}' | ε
<more-declarators> ::= ',' <declarator> <more-declarators> | ε
<type>             ::= INT | FLOAT | CHAR | STRING | BOOL

-- Functions
<func-decl>        ::= FUNC <ret-type> ID '(' <param-list-opt> ')' <block>
<ret-type>         ::= <type> | VOID
<param-list-opt>   ::= <param> <more-params> | ε
<param>            ::= <type> ID
<more-params>      ::= ',' <param> <more-params> | ε

-- Statements
<stmt-list>        ::= <stmt> <stmt-list> | ε
<stmt>             ::= <var-decl> | <id-stmt> | <if-stmt> | <switch-stmt>
                    |  <for-stmt> | <while-stmt> | <do-while-stmt>
                    |  <input-stmt> | <print-stmt> | <return-stmt>
                    |  <break-stmt> | <continue-stmt> | <block>
<block>            ::= '{' <stmt-list> '}'
<id-stmt>          ::= ID <id-tail> ';'
<id-tail>          ::= <assign-op> <expr>
                    |  '[' <expr> ']' <assign-op> <expr>
                    |  '(' <arg-list-opt> ')'
<assign-op>        ::= '=' | '+=' | '-=' | '*=' | '/=' | '%='
<return-stmt>      ::= RETURN <return-value> ';'
<return-value>     ::= <expr> | ε
<break-stmt>       ::= BREAK ';'
<continue-stmt>    ::= CONTINUE ';'

-- Conditionals
<if-stmt>          ::= IF '(' <expr> ')' <block> <else-part>
<else-part>        ::= ELSE <else-tail> | ε
<else-tail>        ::= <block> | <if-stmt>
<switch-stmt>      ::= SWITCH '(' <expr> ')' '{' <case-list> <default-opt> '}'
<case-list>        ::= <case-clause> <case-list> | ε
<case-clause>      ::= CASE <case-label> ':' <block>
<case-label>       ::= INT_LIT | '-' INT_LIT | CHAR_LIT
<default-opt>      ::= DEFAULT ':' <block> | ε

-- Loops
<for-stmt>         ::= FOR '(' <for-init> ';' <for-cond> ';' <for-update> ')' <block>
<for-init>         ::= <type> ID '=' <expr> | <simple-assign> | ε
<for-cond>         ::= <expr> | ε
<for-update>       ::= <simple-assign> | ε
<simple-assign>    ::= <lvalue> <assign-op> <expr>
<while-stmt>       ::= WHILE '(' <expr> ')' <block>
<do-while-stmt>    ::= DO <block> WHILE '(' <expr> ')' ';'

-- Input / Output
<input-stmt>       ::= INPUT '(' <lvalue> <more-lvalues> ')' ';'
<lvalue>           ::= ID <index-opt>
<index-opt>        ::= '[' <expr> ']' | ε
<more-lvalues>     ::= ',' <lvalue> <more-lvalues> | ε
<print-stmt>       ::= PRINT '(' <arg-list-opt> ')' ';'

-- Argument lists
<arg-list-opt>     ::= <expr> <more-args> | ε
<expr-list>        ::= <expr> <more-args>
<more-args>        ::= ',' <expr> <more-args> | ε

-- Expressions
<expr>             ::= <and-expr> <or-tail>
<or-tail>          ::= OR <and-expr> <or-tail> | ε
<and-expr>         ::= <not-expr> <and-tail>
<and-tail>         ::= AND <not-expr> <and-tail> | ε
<not-expr>         ::= NOT <not-expr> | <eq-expr>
<eq-expr>          ::= <rel-expr> <eq-tail>
<eq-tail>          ::= <eq-op> <rel-expr> | ε
<rel-expr>         ::= <add-expr> <rel-tail>
<rel-tail>         ::= <rel-op> <add-expr> | ε
<add-expr>         ::= <mul-expr> <add-tail>
<add-tail>         ::= <add-op> <mul-expr> <add-tail> | ε
<mul-expr>         ::= <unary-expr> <mul-tail>
<mul-tail>         ::= <mul-op> <unary-expr> <mul-tail> | ε
<unary-expr>       ::= '-' <unary-expr> | '+' <unary-expr> | <primary>
<primary>          ::= INT_LIT | FLOAT_LIT | CHAR_LIT | STRING_LIT | TRUE | FALSE
                    |  ID <id-suffix>
                    |  '(' <expr> ')'
                    |  <cast-type> '(' <expr> ')'
<id-suffix>        ::= '[' <expr> ']' | '(' <arg-list-opt> ')' | ε
<cast-type>        ::= INT | FLOAT | CHAR
<eq-op>            ::= '==' | '!='
<rel-op>           ::= '<' | '<=' | '>' | '>='
<add-op>           ::= '+' | '-'
<mul-op>           ::= '*' | '/' | '%'
```

---

## 23. FIRST and FOLLOW Sets and LL(1) Verification

### 23.1 Abbreviations

To keep the tables readable:

| Symbol | Set |
|---|---|
| **TY** | `{ INT, FLOAT, CHAR, STRING, BOOL }` |
| **FE** = FIRST(`<expr>`) | `{ NOT, '-', '+', '(', ID, INT_LIT, FLOAT_LIT, CHAR_LIT, STRING_LIT, TRUE, FALSE, INT, FLOAT, CHAR }` |
| **FP** = FIRST(`<primary>`) | `{ '(', ID, INT_LIT, FLOAT_LIT, CHAR_LIT, STRING_LIT, TRUE, FALSE, INT, FLOAT, CHAR }` |
| **FS** = FIRST(`<stmt>`) | `{ CONST, INT, FLOAT, CHAR, STRING, BOOL, ID, IF, SWITCH, FOR, WHILE, DO, INPUT, PRINT, RETURN, BREAK, CONTINUE, '{' }` |
| **FX** = FOLLOW(`<expr>`) | `{ ';', ',', ')', ']', '}' }` |
| **AO** = assignment operators | `{ '=', '+=', '-=', '*=', '/=', '%=' }` |

### 23.2 How the sets are computed (method)

**FIRST(X)**:
1. If X is a terminal, FIRST(X) = {X}.
2. If X ::= ε, add ε.
3. If X ::= Y1 Y2 … Yk, add FIRST(Y1) − {ε}; if Y1 can derive ε, also add FIRST(Y2) − {ε}, and so on;
   if all Yi can derive ε, add ε.

**FOLLOW(A)**:
1. Put `$` in FOLLOW(start symbol).
2. For B ::= α A β, add FIRST(β) − {ε} to FOLLOW(A).
3. For B ::= α A, or B ::= α A β where β ⇒* ε, add FOLLOW(B) to FOLLOW(A).
4. Repeat until no set changes.

Worked example — FOLLOW(`<expr>`): `<expr>` appears before `';'` (initialiser in CONST, via
`<decl-tail>` and `<id-tail>`), before `')'` (IF/WHILE/SWITCH/DO headers, parentheses, casts),
before `']'` (indices), at the end of `<for-init>` and `<for-cond>` (followed by `';'`), at the end of
`<simple-assign>` (FOLLOW = `{ ';', ')' }`, because it ends a FOR initialization or a FOR update),
before `<more-args>` → `','` and, since it can vanish, FOLLOW(`<more-args>`) = `{ ')', '}' }`;
and before FOLLOW(`<decl-tail>`) = `{ ',', ';' }`.
Union: **FX** = `{ ';', ',', ')', ']', '}' }`.

### 23.3 FIRST sets

| Non-terminal | FIRST |
|---|---|
| `<program>` | `{ FUNC, CONST } ∪ TY ∪ { START }` |
| `<global-list>` | `{ FUNC, CONST } ∪ TY ∪ { ε }` |
| `<global-decl>` | `{ FUNC, CONST } ∪ TY` |
| `<var-decl>` | `{ CONST } ∪ TY` |
| `<declarator>` | `{ ID }` |
| `<decl-tail>` | `{ '=', '[', ε }` |
| `<array-init-opt>` | `{ '=', ε }` |
| `<more-declarators>` | `{ ',', ε }` |
| `<type>` | TY |
| `<func-decl>` | `{ FUNC }` |
| `<ret-type>` | TY ∪ `{ VOID }` |
| `<param-list-opt>` | TY ∪ `{ ε }` |
| `<param>` | TY |
| `<more-params>` | `{ ',', ε }` |
| `<stmt-list>` | FS ∪ `{ ε }` |
| `<stmt>` | FS |
| `<block>` | `{ '{' }` |
| `<id-stmt>` | `{ ID }` |
| `<id-tail>` | `{ '=', '+=', '-=', '*=', '/=', '%=', '[', '(' }` |
| `<assign-op>` | `{ '=', '+=', '-=', '*=', '/=', '%=' }` |
| `<return-stmt>` | `{ RETURN }` |
| `<return-value>` | FE ∪ `{ ε }` |
| `<break-stmt>` | `{ BREAK }` |
| `<continue-stmt>` | `{ CONTINUE }` |
| `<if-stmt>` | `{ IF }` |
| `<else-part>` | `{ ELSE, ε }` |
| `<else-tail>` | `{ '{', IF }` |
| `<switch-stmt>` | `{ SWITCH }` |
| `<case-list>` | `{ CASE, ε }` |
| `<case-clause>` | `{ CASE }` |
| `<case-label>` | `{ INT_LIT, '-', CHAR_LIT }` |
| `<default-opt>` | `{ DEFAULT, ε }` |
| `<for-stmt>` | `{ FOR }` |
| `<for-init>` | TY ∪ `{ ID, ε }` |
| `<for-cond>` | FE ∪ `{ ε }` |
| `<for-update>` | `{ ID, ε }` |
| `<simple-assign>` | `{ ID }` |
| `<while-stmt>` | `{ WHILE }` |
| `<do-while-stmt>` | `{ DO }` |
| `<input-stmt>` | `{ INPUT }` |
| `<lvalue>` | `{ ID }` |
| `<index-opt>` | `{ '[', ε }` |
| `<more-lvalues>` | `{ ',', ε }` |
| `<print-stmt>` | `{ PRINT }` |
| `<arg-list-opt>` | FE ∪ `{ ε }` |
| `<expr-list>` | FE |
| `<more-args>` | `{ ',', ε }` |
| `<expr>`, `<and-expr>`, `<not-expr>` | FE |
| `<or-tail>` | `{ OR, ε }` |
| `<and-tail>` | `{ AND, ε }` |
| `<eq-expr>`, `<rel-expr>`, `<add-expr>`, `<mul-expr>` | FP ∪ `{ '-', '+' }` |
| `<eq-tail>` | `{ '==', '!=', ε }` |
| `<rel-tail>` | `{ '<', '<=', '>', '>=', ε }` |
| `<add-tail>` | `{ '+', '-', ε }` |
| `<mul-tail>` | `{ '*', '/', '%', ε }` |
| `<unary-expr>` | FP ∪ `{ '-', '+' }` |
| `<primary>` | FP |
| `<id-suffix>` | `{ '[', '(', ε }` |
| `<cast-type>` | `{ INT, FLOAT, CHAR }` |
| `<eq-op>` / `<rel-op>` / `<add-op>` / `<mul-op>` | their operator tokens |

### 23.4 FOLLOW sets

| Non-terminal | FOLLOW |
|---|---|
| `<program>` | `{ $ }` |
| `<global-list>` | `{ START }` |
| `<global-decl>`, `<func-decl>` | `{ FUNC, CONST } ∪ TY ∪ { START }` |
| `<var-decl>` | FS ∪ `{ FUNC, START, STOP, '}' }` |
| `<declarator>` | `{ ',', ';' }` |
| `<decl-tail>`, `<array-init-opt>` | `{ ',', ';' }` |
| `<more-declarators>` | `{ ';' }` |
| `<type>` | `{ ID }` |
| `<ret-type>` | `{ ID }` |
| `<param-list-opt>`, `<more-params>` | `{ ')' }` |
| `<param>` | `{ ',', ')' }` |
| `<stmt-list>` | `{ STOP, '}' }` |
| `<stmt>` and every specific statement (`<id-stmt>`, `<if-stmt>`, `<switch-stmt>`, `<for-stmt>`, `<while-stmt>`, `<do-while-stmt>`, `<input-stmt>`, `<print-stmt>`, `<return-stmt>`, `<break-stmt>`, `<continue-stmt>`) | FS ∪ `{ STOP, '}' }` |
| `<else-part>`, `<else-tail>` | FS ∪ `{ STOP, '}' }` |
| `<block>` | FS ∪ `{ STOP, '}', ELSE, CASE, DEFAULT, FUNC, START }` |
| `<id-tail>` | `{ ';' }` |
| `<assign-op>` | FE |
| `<return-value>` | `{ ';' }` |
| `<case-list>` | `{ DEFAULT, '}' }` |
| `<case-clause>` | `{ CASE, DEFAULT, '}' }` |
| `<case-label>` | `{ ':' }` |
| `<default-opt>` | `{ '}' }` |
| `<for-init>`, `<for-cond>` | `{ ';' }` |
| `<for-update>` | `{ ')' }` |
| `<simple-assign>` | `{ ';', ')' }` |
| `<lvalue>`, `<index-opt>` | `{ ',', ')' }` ∪ AO |
| `<more-lvalues>` | `{ ')' }` |
| `<arg-list-opt>` | `{ ')' }` |
| `<expr-list>` | `{ '}' }` |
| `<more-args>` | `{ ')', '}' }` |
| `<expr>`, `<or-tail>` | FX |
| `<and-expr>`, `<and-tail>` | FX ∪ `{ OR }` |
| `<not-expr>`, `<eq-expr>`, `<eq-tail>` | FX ∪ `{ OR, AND }` |
| `<rel-expr>`, `<rel-tail>` | FX ∪ `{ OR, AND, '==', '!=' }` |
| `<add-expr>`, `<add-tail>` | FX ∪ `{ OR, AND, '==', '!=', '<', '<=', '>', '>=' }` |
| `<mul-expr>`, `<mul-tail>` | FOLLOW(`<add-expr>`) ∪ `{ '+', '-' }` |
| `<unary-expr>`, `<primary>`, `<id-suffix>` | FOLLOW(`<mul-expr>`) ∪ `{ '*', '/', '%' }` |
| `<cast-type>` | `{ '(' }` |
| `<eq-op>` | FIRST(`<rel-expr>`) |
| `<rel-op>` | FIRST(`<add-expr>`) |
| `<add-op>` | FIRST(`<mul-expr>`) |
| `<mul-op>` | FIRST(`<unary-expr>`) |

(Note `WHILE` ∈ FOLLOW(`<block>`) because of `DO <block> WHILE`; it is already in FS.)

### 23.5 LL(1) conditions

A grammar is LL(1) if, for every non-terminal `A` with alternatives `A ::= α | β`:

1. FIRST(α) ∩ FIRST(β) = ∅, and
2. if β ⇒* ε, then FIRST(α) ∩ FOLLOW(A) = ∅.

Checking every non-terminal with more than one alternative:

| Non-terminal | Alternatives' FIRST sets | FOLLOW (if ε) | Disjoint? |
|---|---|---|---|
| `<global-list>` | {FUNC, CONST} ∪ TY / ε | {START} | ✓ |
| `<global-decl>` | {FUNC} / {CONST} ∪ TY | — | ✓ |
| `<var-decl>` | {CONST} / TY | — | ✓ |
| `<decl-tail>` | {'='} / {'['} / ε | {',', ';'} | ✓ |
| `<array-init-opt>` | {'='} / ε | {',', ';'} | ✓ |
| `<more-declarators>`, `<more-params>`, `<more-lvalues>` | {','} / ε | {';'} or {')'} | ✓ |
| `<more-args>` | {','} / ε | {')', '}'} | ✓ |
| `<ret-type>` | TY / {VOID} | — | ✓ |
| `<param-list-opt>` | TY / ε | {')'} | ✓ |
| `<stmt-list>` | FS / ε | {STOP, '}'} | ✓ |
| `<stmt>` | each statement begins with a different token set: {CONST}∪TY, {ID}, {IF}, {SWITCH}, {FOR}, {WHILE}, {DO}, {INPUT}, {PRINT}, {RETURN}, {BREAK}, {CONTINUE}, {'{'} | — | ✓ |
| `<id-tail>` | assign-ops / {'['} / {'('} | — | ✓ |
| `<return-value>` | FE / ε | {';'} | ✓ |
| `<else-part>` | {ELSE} / ε | FS ∪ {STOP, '}'} — **no ELSE** | ✓ |
| `<else-tail>` | {'{'} / {IF} | — | ✓ |
| `<case-list>` | {CASE} / ε | {DEFAULT, '}'} | ✓ |
| `<case-label>` | {INT_LIT} / {'-'} / {CHAR_LIT} | — | ✓ |
| `<default-opt>` | {DEFAULT} / ε | {'}'} | ✓ |
| `<for-init>` | TY / {ID} / ε | {';'} | ✓ |
| `<for-cond>` | FE / ε | {';'} | ✓ (`';'` ∉ FE) |
| `<for-update>` | {ID} / ε | {')'} | ✓ |
| `<index-opt>` | {'['} / ε | {',', ')'} ∪ AO | ✓ |
| `<arg-list-opt>` | FE / ε | {')'} | ✓ |
| `<or-tail>` | {OR} / ε | FX | ✓ |
| `<and-tail>` | {AND} / ε | FX ∪ {OR} | ✓ |
| `<not-expr>` | {NOT} / FP ∪ {'-','+'} | — | ✓ |
| `<eq-tail>` | {'==','!='} / ε | FX ∪ {OR, AND} | ✓ (this is why `a == b == c` is rejected) |
| `<rel-tail>` | {'<','<=','>','>='} / ε | FX ∪ {OR, AND, '==', '!='} | ✓ |
| `<add-tail>` | {'+','-'} / ε | FOLLOW(`<add-expr>`) (no '+'/'-') | ✓ |
| `<mul-tail>` | {'*','/','%'} / ε | FOLLOW(`<mul-expr>`) (no '*','/','%') | ✓ |
| `<unary-expr>` | {'-'} / {'+'} / FP | — | ✓ |
| `<primary>` | each alternative starts with a distinct token; `<cast-type>` uses INT/FLOAT/CHAR which no other alternative uses | — | ✓ |
| `<id-suffix>` | {'['} / {'('} / ε | FOLLOW(`<primary>`) (no '[' or '(') | ✓ |

**Conclusion: G2 is LL(1).** Every LL(1) grammar is unambiguous, so G2 (and the equivalent G1)
is **unambiguous**.

### 23.6 Sample predictive-parse-table row

Row for `<stmt>` (M[`<stmt>`, lookahead]):

| Lookahead | Production chosen |
|---|---|
| `CONST`, `INT`, `FLOAT`, `CHAR`, `STRING`, `BOOL` | `<stmt> ::= <var-decl>` |
| `ID` | `<stmt> ::= <id-stmt>` |
| `IF` | `<stmt> ::= <if-stmt>` |
| `SWITCH` | `<stmt> ::= <switch-stmt>` |
| `FOR` | `<stmt> ::= <for-stmt>` |
| `WHILE` | `<stmt> ::= <while-stmt>` |
| `DO` | `<stmt> ::= <do-while-stmt>` |
| `INPUT` | `<stmt> ::= <input-stmt>` |
| `PRINT` | `<stmt> ::= <print-stmt>` |
| `RETURN` | `<stmt> ::= <return-stmt>` |
| `BREAK` | `<stmt> ::= <break-stmt>` |
| `CONTINUE` | `<stmt> ::= <continue-stmt>` |
| `'{'` | `<stmt> ::= <block>` |
| anything else | error (start panic-mode recovery) |

The full table will be generated (and printed) by the Phase 3 implementation.

---

## 24. Dangling-ELSE Ambiguity Resolution

### 24.1 The classic problem

In a language where IF bodies can be single statements, the grammar

```
S ::= IF ( E ) S | IF ( E ) S ELSE S | other
```

is **ambiguous**. The input `IF (a) IF (b) s1 ELSE s2` has two parse trees:

```
Tree 1 (ELSE with inner IF)          Tree 2 (ELSE with outer IF)
IF (a)                               IF (a)
   IF (b) s1 ELSE s2                    IF (b) s1
                                     ELSE s2
```

In an LR parser this appears as a **shift/reduce conflict** on `ELSE`; in an LL parser as a conflict
in the `<else-part>` row because ELSE ∈ FOLLOW(`<else-part>`).

### 24.2 How Python++ removes it

Python++ requires **every IF/ELSE body to be a block** `{ … }`. The two meanings must therefore be
written differently, so the ambiguity disappears from the language itself:

```
// ELSE belongs to the inner IF          // ELSE belongs to the outer IF
IF (a) {                                 IF (a) {
    IF (b) { s1; } ELSE { s2; }              IF (b) { s1; }
}                                        } ELSE {
                                             s2;
                                         }
```

Formally, in G2, FOLLOW(`<else-part>`) = FS ∪ {STOP, '}'}, which does **not** contain `ELSE`,
so the LL(1) table has no conflict (§23.5). In G1 for LR parsing, a reduction by
`<if-stmt> ::= IF ( <expr> ) <block>` is only done on FOLLOW(`<if-stmt>`), which again excludes
`ELSE`, so SLR(1)/LALR(1)/CLR(1) have **no shift/reduce conflict** on ELSE.

The `ELSE IF` chain is still unambiguous: in `IF (a) {…} ELSE IF (b) {…} ELSE {…}` the outer IF
has already used its ELSE, so the final ELSE can only belong to the inner IF.

### 24.3 For the parser study (if braces were optional)

To demonstrate the classic resolution techniques (required for the parser-comparison part of the
project), two standard alternatives can be shown on the classic grammar of §24.1:

1. **Parser rule**: resolve the shift/reduce conflict in favour of **shift** (what YACC/Bison do by
   default) — this attaches ELSE to the nearest IF.
2. **Grammar rewrite** (matched/unmatched statements):

```
S         ::= Matched | Unmatched
Matched   ::= IF ( E ) Matched ELSE Matched | other
Unmatched ::= IF ( E ) S | IF ( E ) Matched ELSE Unmatched
```

Python++ does not need either because of mandatory braces.

---

## 25. Chomsky Hierarchy Classification

| Level of Python++ | Chomsky type | Formalism | Phase |
|---|---|---|---|
| Tokens (lexical structure) | **Type 3 – Regular** | regular expressions / DFA (§3.5) | Lexical analysis |
| Program syntax | **Type 2 – Context-free** | BNF grammars G1/G2 (§21–22) | Syntax analysis |
| Full set of valid programs (with declarations and types) | **Type 1 – Context-sensitive** (in theory) | CFG + attribute rules / symbol table | Semantic analysis |

### 25.1 Justification

1. **Tokens are regular**: every token class is described by a regular expression with no nesting
   (identifiers, numbers, strings, operators). Comments do not nest, so they are regular too. A finite
   automaton is enough — no counting or stack is needed.

2. **Syntax is context-free**: every production of G1/G2 has exactly **one non-terminal on the left
   side** (`A ::= α`), which is the definition of a Type 2 grammar. The syntax needs nesting
   (balanced `{ }` and `( )`, nested IFs, nested expressions). Balanced brackets
   (like the language `{ (^n )^n }`) are **not regular** (pumping lemma), so the syntax cannot be
   Type 3; it really needs Type 2 (a pushdown automaton / parse stack).

3. **More precisely, deterministic context-free**: because G2 is LL(1) (and G1 is expected to be
   LALR(1), §28.2), the language is a **deterministic CFL**, parseable in linear time without
   backtracking. This is why practical parsers can be used.

4. **Some rules are beyond context-free**: "a variable must be declared before use" is like the
   language `{ w c w }` (the same name must appear twice, arbitrarily far apart), which is known to be
   **not context-free**. Similarly, "number of arguments equals number of parameters" and type
   agreement. These **context-sensitive** constraints are deliberately **not** put into the grammar;
   they are checked in Phase 4 using the symbol table and attribute grammars (SDD/SDT). This is the
   standard compiler design split: CFG for structure, semantic analysis for context.

---

## 26. Valid Example Programs

All programs below are valid under this specification. Expected output is shown in comments.

### 26.1 Hello World

```
// Program 1: Hello World
START
    PRINT("Hello, World!");
STOP
```

Output:
```
Hello, World!
```

### 26.2 All five data types

```
// Program 2: The five data types
START
    INT age = 21;
    FLOAT gpa = 3.75;
    CHAR grade = 'A';
    STRING name = "Ayesha";
    BOOL isEnrolled = TRUE;

    PRINT("Name     : ", name);
    PRINT("Age      : ", age);
    PRINT("GPA      : ", gpa);
    PRINT("Grade    : ", grade);
    PRINT("Enrolled : ", isEnrolled);

    INT unset;                     // default value 0
    PRINT("Default INT: ", unset);
STOP
```

Output:
```
Name     : Ayesha
Age      : 21
GPA      : 3.75
Grade    : A
Enrolled : TRUE
Default INT: 0
```

### 26.3 Variable operations

```
// Program 3: Declaration, initialisation, reassignment, constants
START
    CONST INT MAX_SCORE = 100;
    INT a = 10, b = 3, c;          // c gets default 0
    FLOAT ratio;
    STRING first = "Python", second = "++";

    c = a + b;                     // 13
    a += 5;                        // 15
    b *= 2;                        // 6
    c -= 1;                        // 12
    a %= 4;                        // 3
    ratio = c;                     // INT widened to FLOAT: 12.0
    ratio /= 8;                    // 1.5

    PRINT("a = ", a, ", b = ", b, ", c = ", c);
    PRINT("ratio = ", ratio);
    PRINT("Max score is ", MAX_SCORE);
    PRINT(first + second);         // STRING concatenation
STOP
```

Output:
```
a = 3, b = 6, c = 12
ratio = 1.5
Max score is 100
Python++
```

### 26.4 Arithmetic calculations

```
// Program 4: Arithmetic, precedence and casts
START
    CONST FLOAT PI = 3.14159;
    INT a = 17, b = 5;
    FLOAT radius = 2.5, area;

    PRINT("a + b = ", a + b);                 // 22
    PRINT("a - b = ", a - b);                 // 12
    PRINT("a * b = ", a * b);                 // 85
    PRINT("a / b = ", a / b);                 // 3   (integer division)
    PRINT("a % b = ", a % b);                 // 2
    PRINT("FLOAT(a) / b = ", FLOAT(a) / b);   // 3.4
    PRINT("2 + 3 * 4 = ", 2 + 3 * 4);         // 14
    PRINT("(2 + 3) * 4 = ", (2 + 3) * 4);     // 20
    PRINT("-a + b = ", -a + b);               // -12

    area = PI * radius * radius;
    PRINT("Area = ", area);                   // ≈ 19.6349375
    PRINT("Area (truncated) = ", INT(area));  // 19
    PRINT("ASCII of 'A' = ", INT('A'));       // 65
STOP
```

### 26.5 IF, IF-ELSE, ELSE IF and nested IF

```
// Program 5: Conditional statements
START
    INT marks = 78;
    BOOL hasAttendance = TRUE;

    // simple IF-ELSE
    IF (marks >= 50) {
        PRINT("Result: PASS");
    } ELSE {
        PRINT("Result: FAIL");
    }

    // ELSE IF chain
    IF (marks >= 85) {
        PRINT("Grade: A");
    } ELSE IF (marks >= 70) {
        PRINT("Grade: B");
    } ELSE IF (marks >= 55) {
        PRINT("Grade: C");
    } ELSE {
        PRINT("Grade: F");
    }

    // nested IF
    IF (marks >= 50) {
        IF (hasAttendance) {
            PRINT("Eligible for certificate");
        } ELSE {
            PRINT("Passed, but attendance is short");
        }
    }

    // logical operators
    IF (marks >= 70 AND marks < 85 OR NOT hasAttendance) {
        PRINT("Logical check is TRUE");
    }
STOP
```

Output:
```
Result: PASS
Grade: B
Eligible for certificate
Logical check is TRUE
```

(The last condition is `((marks >= 70) AND (marks < 85)) OR (NOT hasAttendance)` = `TRUE OR FALSE`.)

### 26.6 SWITCH-CASE

```
// Program 6: SWITCH with INT and CHAR
START
    INT day = 3;
    CHAR option = 'b';

    SWITCH (day) {
        CASE 1: { PRINT("Monday"); }
        CASE 2: { PRINT("Tuesday"); }
        CASE 3: { PRINT("Wednesday"); }
        CASE 4: { PRINT("Thursday"); }
        CASE 5: { PRINT("Friday"); }
        DEFAULT: { PRINT("Weekend"); }
    }

    SWITCH (option) {
        CASE 'a': {
            PRINT("You chose: Add");
        }
        CASE 'b': {
            PRINT("You chose: Subtract");
        }
        DEFAULT: {
            PRINT("Unknown option");
        }
    }
STOP
```

Output:
```
Wednesday
You chose: Subtract
```

### 26.7 FOR, WHILE and DO-WHILE (with BREAK / CONTINUE)

```
// Program 7: Loops
START
    // FOR: sum of 1..10
    INT sum = 0;
    FOR (INT i = 1; i <= 10; i += 1) {
        sum += i;
    }
    PRINT("Sum of 1..10 = ", sum);              // 55

    // FOR counting down
    FOR (INT k = 10; k >= 0; k -= 5) {
        PRINT("k = ", k);                       // 10, 5, 0
    }

    // FOR with an existing variable and an empty initialization
    INT p = 1;
    FOR (; p < 100; p *= 2) {
        PRINT("power of two: ", p);             // 1, 2, 4, 8, 16, 32, 64
    }

    // WHILE: count digits
    INT n = 12345, digits = 0;
    WHILE (n > 0) {
        n = n / 10;
        digits += 1;
    }
    PRINT("Digits: ", digits);                  // 5

    // DO-WHILE: body runs at least once
    INT count = 1;
    DO {
        PRINT("Count = ", count);
        count += 1;
    } WHILE (count <= 3);

    // BREAK and CONTINUE
    FOR (INT j = 1; j <= 10; j += 1) {
        IF (j % 2 == 0) {
            CONTINUE;                           // skip even numbers
        }
        IF (j > 7) {
            BREAK;                              // stop at 9
        }
        PRINT("odd: ", j);                      // 1, 3, 5, 7
    }
STOP
```

### 26.8 Functions with parameters and return values

```
// Program 8: Functions
FUNC INT add(INT a, INT b) {
    RETURN a + b;
}

FUNC INT factorial(INT n) {
    IF (n <= 1) {
        RETURN 1;
    }
    RETURN n * factorial(n - 1);           // recursion
}

FUNC BOOL isEven(INT x) {
    RETURN x % 2 == 0;
}

FUNC FLOAT average(FLOAT a, FLOAT b) {
    RETURN (a + b) / 2;                    // 2 is widened to 2.0
}

FUNC VOID greet(STRING who) {
    PRINT("Hello, ", who, "!");
}

START
    INT s = add(4, 6);
    PRINT("4 + 6 = ", s);                  // 10
    PRINT("5! = ", factorial(5));          // 120

    IF (isEven(s)) {
        PRINT(s, " is even");
    }

    PRINT("Average = ", average(3, 4.5));  // INT 3 → FLOAT; 3.75
    greet("Python++");                     // call used as a statement
STOP
```

Output:
```
4 + 6 = 10
5! = 120
10 is even
Average = 3.75
Hello, Python++!
```

### 26.9 Arrays and indexing

```
// Program 9: Arrays
START
    INT scores[5] = {72, 88, 95, 60, 81};
    FLOAT temps[3];                        // 0.0, 0.0, 0.0
    CHAR vowels[5] = {'a', 'e', 'i', 'o', 'u'};
    INT total = 0, highest = scores[0];

    FOR (INT i = 0; i < 5; i += 1) {
        total += scores[i];
        IF (scores[i] > highest) {
            highest = scores[i];
        }
    }
    PRINT("Total   = ", total);                     // 396
    PRINT("Average = ", FLOAT(total) / 5);          // 79.2
    PRINT("Highest = ", highest);                   // 95

    scores[3] = 65;                                 // update an element
    temps[0] = 36.6;
    PRINT("Updated scores[3] = ", scores[3]);       // 65
    PRINT("temps[0] = ", temps[0], ", temps[1] = ", temps[1]);
    PRINT("Third vowel: ", vowels[2]);              // i
STOP
```

### 26.10 Input and output

```
// Program 10: INPUT and PRINT
START
    STRING name;
    INT age;
    FLOAT height;

    PRINT("Enter your name:");
    INPUT(name);
    PRINT("Enter your age and height in metres:");
    INPUT(age, height);

    PRINT();
    PRINT("Hello ", name, "!");
    PRINT("Next year you will be ", age + 1, " years old.");
    PRINT("Your height in cm is ", height * 100);
STOP
```

Sample run:
```
Enter your name:
Bilal Ahmed
Enter your age and height in metres:
20 1.75

Hello Bilal Ahmed!
Next year you will be 21 years old.
Your height in cm is 175.0
```

### 26.11 Combined program — Student Result Processor

```
/* Program 11: Student Result Processor
   Demonstrates: globals, CONST, arrays, functions, recursion-free
   helpers, FOR, WHILE, DO-WHILE, IF/ELSE IF, SWITCH, INPUT, PRINT. */

CONST INT COUNT = 5;
INT marks[5];                              // global array used by functions

FUNC INT totalMarks() {
    INT sum = 0;
    FOR (INT i = 0; i < COUNT; i += 1) {
        sum += marks[i];
    }
    RETURN sum;
}

FUNC CHAR gradeOf(FLOAT avg) {
    IF (avg >= 85.0) {
        RETURN 'A';
    } ELSE IF (avg >= 70.0) {
        RETURN 'B';
    } ELSE IF (avg >= 50.0) {
        RETURN 'C';
    } ELSE {
        RETURN 'F';
    }
}

FUNC VOID printLine() {
    PRINT("------------------------------");
}

START
    STRING name;
    INT total;
    FLOAT average;
    CHAR grade;

    PRINT("Enter student name:");
    INPUT(name);

    // read marks with validation
    FOR (INT i = 0; i < COUNT; i += 1) {
        PRINT("Enter marks for subject ", i + 1, " (0-100):");
        INPUT(marks[i]);
        WHILE (marks[i] < 0 OR marks[i] > 100) {
            PRINT("Invalid! Enter marks between 0 and 100:");
            INPUT(marks[i]);
        }
    }

    total = totalMarks();
    average = FLOAT(total) / COUNT;
    grade = gradeOf(average);

    // count passed subjects with DO-WHILE
    INT idx = 0, passed = 0;
    DO {
        IF (marks[idx] >= 50) {
            passed += 1;
        }
        idx += 1;
    } WHILE (idx < COUNT);

    printLine();
    PRINT("Student : ", name);
    PRINT("Total   : ", total, " / ", COUNT * 100);
    PRINT("Average : ", average);
    PRINT("Grade   : ", grade);
    PRINT("Passed  : ", passed, " of ", COUNT, " subjects");

    SWITCH (grade) {
        CASE 'A': { PRINT("Remark  : Excellent"); }
        CASE 'B': { PRINT("Remark  : Very good"); }
        CASE 'C': { PRINT("Remark  : Satisfactory"); }
        DEFAULT:  { PRINT("Remark  : Needs improvement"); }
    }
    printLine();
STOP
```

---

## 27. Invalid Programs and Expected Errors

### 27.1 Lexical errors

**L1 – Invalid character**
```
START
    INT x = 5 @ 3;
STOP
```
`[Lexical Error] line 2, col 15: invalid character '@'` — `@` is not part of any token.

**L2 – Unterminated string**
```
START
    PRINT("Hello);
STOP
```
`[Lexical Error] line 2, col 11: unterminated string literal` — the line ends before the closing `"`.

**L3 – Malformed numbers**
```
START
    FLOAT f = 3.;
    INT 2count = 0;
STOP
```
`3.` has no digit after the point; `2count` is a number followed by letters
("invalid numeric literal '2count'"). Both are lexical errors (§3.5).

**L4 – Bad character literals and escape**
```
START
    CHAR a = 'ab';
    CHAR b = '';
    STRING s = "tab\q";
STOP
```
`'ab'` has two characters, `''` has none, and `\q` is not a valid escape.

**L5 – Unterminated multi-line comment**
```
START
    /* this comment never ends
    PRINT("hi");
STOP
```
`[Lexical Error] line 2, col 5: unterminated comment` — the lexer reaches end of file inside the
comment (and then the parser also reports missing `STOP`).

**L6 – Lone `!`**
```
START
    BOOL ok = !TRUE;
STOP
```
`!` alone is not a token. Write `NOT TRUE`.

### 27.2 Syntax errors

**S1 – Missing semicolon**
```
START
    INT x = 10
    PRINT(x);
STOP
```
`[Syntax Error] line 3, col 5: expected ';' or ',' after declaration, found 'PRINT'`.

**S2 – Missing STOP / unbalanced braces**
```
START
    IF (TRUE) {
        PRINT("yes");
```
`expected '}' , found end of file` and `expected STOP`.

**S3 – IF without parentheses or braces**
```
START
    INT x = 1;
    IF x > 0 PRINT("positive");
STOP
```
After `IF` the parser expects `'('`; braces are also mandatory.

**S4 – ELSE without IF**
```
START
    ELSE {
        PRINT("orphan");
    }
STOP
```
`ELSE` is not in FIRST(`<stmt>`), so it cannot start a statement.

**S5 – CASE after DEFAULT**
```
START
    INT d = 2;
    SWITCH (d) {
        DEFAULT: { PRINT("other"); }
        CASE 1:  { PRINT("one"); }
    }
STOP
```
After `<default-opt>` the parser expects `'}'`, not `CASE` — DEFAULT must be last.

**S6 – Chained relational operators**
```
START
    INT a = 1, b = 2, c = 3;
    IF (a < b < c) { PRINT("ordered"); }
STOP
```
Relational operators are non-associative; after `a < b` the parser expects `)`, not `<`.
Write `a < b AND b < c`.

**S7 – Function defined inside the main program**
```
START
    FUNC INT f() { RETURN 1; }
STOP
```
`FUNC` is not in FIRST(`<stmt>`); functions may only appear before `START`.

**S8 – Assignment used as an expression / chained assignment**
```
START
    INT a, b;
    a = b = 0;
STOP
```
After `a = b` the parser expects `;`. Assignment is a statement, not an expression.

**S9 – Expression used as a statement**
```
START
    INT a = 1;
    a + 1;
STOP
```
After `ID`, the parser expects an assignment operator, `[` or `(` — not `+`.

**S10 – Keyword written in lowercase used as a statement keyword**
```
START
    if (TRUE) { PRINT("x"); }
STOP
```
`if` is an identifier, so `if (TRUE)` is read as a **function call** followed by `{`; the parser
expects `;` after the call → syntax error (plus a warning that `if` resembles `IF`).

**S11 – Malformed FOR headers**
```
START
    FOR (INT i = 0 i < 5; i += 1) { PRINT(i); }
    FOR (INT k = 0; k < 5; k + 1) { PRINT(k); }
    FOR (INT m = 0; m < 5; m++) { PRINT(m); }
    FOR (INT a = 0, b = 9; a < b; a += 1) { PRINT(a); }
    FOR (INT n = 0; n < 5) { PRINT(n); }
STOP
```
1. Missing `;` after the initialization: after `INT i = 0` the parser expects `';'`, found `i`.
2. `k + 1` is not an assignment: after `ID` in the update the parser expects an assignment operator.
3. `++` does not exist: it is scanned as `+` `+`, and the parser expects an assignment operator after
   `m`, found `'+'`.
4. Only one declaration is allowed in the initialization: found `','`, expected `';'`.
5. Both `;` separators are mandatory: after the condition the parser expects `';'`, found `')'`.

### 27.3 Semantic errors

**M1 – Undeclared variable**
```
START
    total = 5;
STOP
```
`variable 'total' is not declared`.

**M2 – Redeclaration in the same scope**
```
START
    INT x = 1;
    FLOAT x = 2.0;
STOP
```
`'x' is already declared in this scope (line 2)`.

**M3 – Type mismatch in assignment**
```
START
    INT x = "hello";
    INT y = 3.7;
STOP
```
STRING cannot be assigned to INT; FLOAT → INT is not implicit (use `INT(3.7)`).

**M4 – Non-BOOL condition**
```
START
    INT x = 5;
    IF (x) { PRINT("non-zero"); }
    WHILE (1) { BREAK; }
STOP
```
Conditions must be BOOL. Write `IF (x != 0)` and `WHILE (TRUE)`.

**M5 – Wrong argument count / types**
```
FUNC INT add(INT a, INT b) { RETURN a + b; }
START
    INT r = add(1);
    INT q = add(1, "two");
STOP
```
`'add' expects 2 arguments but 1 given`; `argument 2 of 'add': cannot convert STRING to INT`.

**M6 – Return type problems**
```
FUNC INT half(INT n) {
    RETURN n / 2.0;
}
FUNC VOID hello() {
    RETURN 1;
}
FUNC INT sign(INT n) {
    IF (n > 0) { RETURN 1; }
}
START
STOP
```
`half` returns FLOAT where INT is expected; `hello` is VOID but returns a value; `sign` may not
return a value on every path (§14.3).

**M7 – BREAK / CONTINUE outside a loop**
```
START
    BREAK;
    IF (TRUE) { CONTINUE; }
STOP
```
`BREAK` must be inside a loop or SWITCH; `CONTINUE` must be inside a loop.

**M8 – Assignment to a constant**
```
START
    CONST INT LIMIT = 10;
    LIMIT = 20;
    INPUT(LIMIT);
STOP
```
`cannot assign to constant 'LIMIT'` (both lines).

**M9 – SWITCH errors**
```
START
    FLOAT f = 1.0;
    INT n = 2;
    SWITCH (f) { CASE 1: { PRINT("one"); } }
    SWITCH (n) {
        CASE 1:   { PRINT("a"); }
        CASE 1:   { PRINT("b"); }
        CASE 'c': { PRINT("c"); }
    }
STOP
```
FLOAT switch expression not allowed; duplicate label `1`; CHAR label in an INT switch.

**M10 – Array errors**
```
START
    INT a[3] = {1, 2, 3, 4};
    INT b[0];
    INT c[3];
    c[3] = 5;
    c[1.5] = 2;
    INT d = c;
    INT e = 5;
    e[0] = 1;
STOP
```
Too many initialisers; size must be positive; constant index 3 out of range 0..2; index must be INT;
array used without index; `e` is not an array.

**M11 – Invalid operand types**
```
START
    FLOAT f = 7.5 % 2;
    BOOL b = TRUE + 1;
    STRING s = "a" - "b";
    BOOL t = "abc" < "abd";
STOP
```
`%` needs INT operands; `+` is not defined for BOOL; `-` is not defined for STRING; STRING has no
ordering.

**M12 – FOR loop rules**
```
START
    FOR (INT i = 3; i; i -= 1) { PRINT(i); }
    FOR (INT k = 2.5; k < 10; k += 1) { PRINT(k); }
    FOR (INT j = 0; j < 3; j += 1) { PRINT(j); }
    PRINT(j);
STOP
```
The condition `i` is INT, not BOOL (write `i != 0`); `2.5` (FLOAT) cannot initialise an INT;
`j` was declared in the FOR header, so it is **not visible after the loop** → `'j' is not declared`.

**M13 – Calling an undefined function / lowercase keyword misuse**
```
START
    print("hi");
STOP
```
This is **syntactically valid** (`print` is an identifier, so this is a call statement), but
semantically `function 'print' is not declared` (plus warning: did you mean `PRINT`?).

**M14 – Scope violation**
```
FUNC VOID show() {
    PRINT(secret);
}
START
    INT secret = 42;
    show();
STOP
```
Variables of the main part are not visible inside functions → `'secret' is not declared`.

**M15 – Division by constant zero**
```
START
    INT x = 10 / 0;
STOP
```
Detected at compile time (constant operand) → semantic error. If the divisor is a variable that is
zero at run time, a runtime error is raised instead.

---

## 28. Compiler Compatibility (Phases 2–7)

This section describes how every required phase is implemented. It started as the Phase 1
plan and was updated after implementation, so it matches the code.

### 28.0 Compiler architecture (Python implementation)

The compiler is written in **Python 3** (3.10 or newer). The main compiler uses **no parser
generator**: the lexer and the parser are written by hand. **PLY (Python Lex-Yacc)** is used only in a
separate demonstration module to show LALR(1) parsing on grammar G1.

**Pipeline** (each arrow is the output of one phase and the input of the next):

```
 source.pypp
     │
     ▼
 [1] Lexer (hand-written)  ──────────►  token list  +  lexical errors
     │
     ▼
 [2] Recursive-descent parser (G2)  ─►  AST  +  syntax errors (panic-mode recovery)
     │
     ▼
 [3] Semantic analyser  ─────────────►  annotated AST  +  symbol tables  +  semantic errors/warnings
     │                                   (types, scopes, conversion nodes inserted)
     ▼
 [4] TAC generator (SDT over AST)  ──►  three-address code (quadruples / triples)
     │
     ▼
 [5] Optimizer  ─────────────────────►  optimized TAC  (basic blocks, DAG, folding, CSE, DCE, …)
     │
     ▼
 [6] Target code generator  ─────────►  simulated assembly for the register machine (§28.6)
     │
     ▼
 [7] Simulator / VM  ────────────────►  program output  +  runtime errors
```

**Project layout** (as implemented):

```
cc project/
├── docs/
│   └── Python++_Language_Specification.md     ← this document
├── pypp/                                      ← main compiler package
│   ├── tokens.py          TokenType enum, Token class (type, lexeme, line, col), keyword table
│   ├── lexer.py           hand-written scanner (character-by-character DFA)        Phase 2
│   ├── ast_nodes.py       AST node classes (§28.3)                                 Phase 3
│   ├── parser.py          hand-written recursive-descent parser for G2             Phase 3
│   ├── ast_printer.py     AST tree / fully parenthesised expression printing       Phase 3
│   ├── symbol_table.py    Symbol, Scope, scope stack, storage offsets              Phase 4
│   ├── semantic.py        type checker / scope checker (all checks of §20.3)       Phase 4
│   ├── tac.py             TAC instructions, quadruples, triples, indirect triples  Phase 5
│   ├── tac_generator.py   AST -> TAC translation (SDT)                             Phase 5
│   ├── tac_interpreter.py executes TAC (used to verify phases 5-7)                 Phase 5
│   ├── flowgraph.py       basic blocks, flow graph, dominators, loops, DAG, liveness  Phase 6
│   ├── optimizer.py       local, global and loop optimizations (§28.5)            Phase 6
│   ├── codegen.py         target code generation + register allocation (getReg)   Phase 7
│   └── vm.py              simulator for the target machine (§28.6)                Phase 7
├── parser_study/                              ← parsing-technique demonstrations
│   ├── grammar.py         grammar class, FIRST/FOLLOW; reads G1 and G2 from this document
│   ├── first_follow.py    prints FIRST/FOLLOW sets and the LL(1) check (§23)
│   ├── ll1_table.py       builds and prints the LL(1) table, traces a parse
│   ├── lr_tables.py       LR(0) / SLR(1) / CLR(1) / LALR(1) automata, tables and traces
│   ├── sdd_demo.py        S-attributed and L-attributed definitions (§28.3)
│   └── ply_lalr/          PLY-based LALR(1) lexer and parser for grammar G1
├── examples/                                  ← the valid programs of §26 as .pypp files
├── tests/                                     ← automated tests (they read §26/§27 directly)
├── main.py                                    ← command-line driver
├── requirements.txt                           ← PLY (only needed for the LALR demo)
└── README.md
```

Lexical, syntax, semantic and runtime errors are reported by the phase that detects them, each in
the format of §20.2 (there is no separate error module).

**Command-line driver** (`python main.py file.pypp [options]`) shows each phase's output for the
report/viva: `--tokens`, `--ast`, `--symbols`, `--tac`, `--quads`, `--triples`, `--indirect`,
`--blocks`, `--dag`, `--opt`, `--asm` (and `-o FILE` to save it), `--run` (target machine),
`--run-tac` (TAC interpreter), `--no-opt`, `--input FILE`. See README.md.

### 28.1 Phase 2 – Lexical analysis (hand-written)

- Token classes and regular definitions: §3.5 and Appendix A.
- Implementation: a hand-written `Lexer` class in Python that reads the source **character by
  character** (with one character of lookahead via `peek()`), following the DFA for each token
  class. It does **not** use regular-expression libraries or PLY, so every state transition is
  visible in the code.
- Output: a list of `Token(type, lexeme, line, col)` objects ending with `EOF`.
- Keyword recognition: read an identifier-shaped word, then look it up in the reserved-word
  dictionary (§3.4).
- Two-character operators (`<=`, `==`, `!=`, `+=`, …) and comments (`//`, `/*`) use one-character
  lookahead (maximal munch).
- Lexical errors (§27.1) are collected, reported in the §20.2 format, and scanning continues.

### 28.2 Phase 3 – Syntax analysis (all required parser techniques)

**Main compiler: hand-written recursive-descent parser on G2.** Each non-terminal of G2 becomes one
Python method; the method looks at the current token and chooses the alternative using the FIRST and
FOLLOW sets of §23. Example shape:

```python
def for_stmt(self):                      # <for-stmt> ::= FOR '(' <for-init> ';' <for-cond> ';' <for-update> ')' <block>
    tok = self.expect(TokenType.FOR)
    self.expect(TokenType.LPAREN)
    init = self.for_init()               # TY → declaration, ID → assignment, ';' → ε
    self.expect(TokenType.SEMI)
    cond = None if self.check(TokenType.SEMI) else self.expr()
    self.expect(TokenType.SEMI)
    update = None if self.check(TokenType.RPAREN) else self.simple_assign()
    self.expect(TokenType.RPAREN)
    body = self.block()
    return ForNode(init, cond, update, body, line=tok.line)
```

(Illustrative only; actual code is written in Phase 3.) Left-recursive levels of G1 are implemented
as `while` loops in the tail methods, which builds left-associative AST nodes directly.

**Other techniques** (demonstrated in `parser_study/`, not used by the main compiler):

| Technique | Grammar to use | How it is demonstrated |
|---|---|---|
| Recursive descent | G2 (§22.3) | **Main compiler parser** (`pypp/parser.py`). |
| LL(1) table-driven | G2 | `ll1_table.py` builds the table from FIRST/FOLLOW (§23) and prints a stack trace for sample input. |
| Shift-reduce (handle pruning) | G1 expression part | Stack / input / action traces for expressions like `a + b * c`. |
| LR(0) | small sub-grammar (see below) | `lr_tables.py` builds LR(0) item sets; full G1 is **not LR(0)** (ε-rules and expression rules give LR(0) conflicts), which is itself a useful demonstration. |
| SLR(1) | sub-grammar; G1 via PLY (`method='SLR'`) | FOLLOW sets resolve the LR(0) conflicts. |
| CLR(1) | sub-grammar | `lr_tables.py` builds canonical LR(1) items (too many states to do G1 by hand). |
| LALR(1) | **G1 with PLY** (`ply_lalr/`) | PLY's `yacc` builds LALR(1) tables by default and writes all states and any conflicts to `parser.out`; also shown by merging CLR(1) states with equal cores for the sub-grammar. |

**PLY notes**: ε-alternatives are written in PLY as an empty right-hand side (a `|` with nothing
after it), exactly as in G1. A shared `empty :` rule must **not** be used: it merges the FOLLOW sets
of every place where ε occurs and, on its own, creates 13 shift/reduce conflicts under SLR(1)
(LALR(1) is unaffected). G1 is already stratified by precedence, so no PLY `precedence` table is
needed. PLY only counts and reports conflicts when its `debug` option is enabled, so the demo always
builds with `debug=True`. The PLY parser only parses (and builds the same AST for comparison);
semantic analysis and later phases always use the main compiler.

Recommended **sub-grammars** for hand-built tables (the full grammar would produce hundreds of
states):

```
Expression grammar (precedence/associativity):
E ::= E + T | T
T ::= T * F | F
F ::= ( E ) | id

Assignment grammar (classic SLR vs LALR distinction):
S ::= L = R | R
L ::= * R | id
R ::= L
```

(The second grammar is not SLR(1) but is LALR(1) — useful for showing why LALR is stronger. It is
used only as a study example; Python++ itself has no pointers.)

**Verified status of G1** (Phase 3): G1 is unambiguous, has no dangling-ELSE conflict and no
operator-precedence conflict. It is **SLR(1), CLR(1) and LALR(1) conflict-free**, confirmed by
both `parser_study/lr_tables.py` and PLY (SLR and LALR):

| Method | States | Conflicts |
|---|---|---|
| LR(0) | 232 | 56 shift/reduce (G1 is not LR(0)) |
| SLR(1) | 232 | 0 |
| CLR(1) | 1213 | 0 |
| LALR(1) | 232 | 0 |

**PLY verification** (`parser_study/ply_lalr/verify.py`): the PLY grammar is checked to be exactly
the 130 productions of G1 above; PLY's LALR(1) and SLR(1) tables have no conflicts and 232 states
each, the same as `lr_tables.py`; and PLY is compared with the hand-written lexer and
recursive-descent parser on all specification and example programs, random programs and
programs with one token deleted. Valid programs must give an identical AST, and invalid programs
must be rejected at the same line and column; both parsers have the valid-prefix property, so
they stop at the same token. All checks pass.

### 28.3 Phase 4 – SDD, SDT and semantic analysis

**AST node kinds** (as implemented in `pypp/ast_nodes.py`):

- declarations: `Program`, `FuncDecl`, `Param`, `Declaration` (one `Declarator` per name, scalar
  or array), `Block`;
- statements: `Assign` (operator `=`, `+=`, `-=`, `*=`, `/=` or `%=`), `CallStmt`, `If`,
  `Switch`, `Case`, `For`, `While`, `DoWhile`, `Break`, `Continue`, `Return`, `Input`, `Print`;
- expressions: `Literal`, `Identifier`, `Index`, `Call`, `Cast`, `UnaryOp`, `BinaryOp`, and
  `IntToFloat` (inserted by the semantic analyser for implicit widening).

**Symbol table entry**: `name, kind (var | const | array | func | param), type, array size,
scope level, memory offset, declaration line, parameter list (for functions), initialised flag`.
Scopes are managed with a **stack of hash tables** (§18).

**S-attributed example** (synthesized attributes only — fits bottom-up/LR parsing):

| Production (G1) | Semantic rule |
|---|---|
| `<add-expr> ::= <add-expr>1 '+' <mul-expr>` | `add.type = numeric_result(add1.type, mul.type)`; `add.node = new BinaryOp('+', add1.node, mul.node)` |
| `<primary> ::= INT_LIT` | `primary.type = INT`; `primary.val = INT_LIT.lexval` |
| `<rel-expr> ::= <add-expr>1 <rel-op> <add-expr>2` | `rel.type = BOOL` if both numeric, else `ERROR` |

**L-attributed example** (inherited attributes — fits top-down/LL parsing):

| Production (G2) | Semantic rule |
|---|---|
| `<var-decl> ::= <type> <declarator> <more-declarators> ';'` | `declarator.inh = type.type`; `more-declarators.inh = type.type` |
| `<more-declarators> ::= ',' <declarator> <more-declarators>1` | `declarator.inh = more-declarators.inh`; `more-declarators1.inh = more-declarators.inh` |
| `<declarator> ::= ID <decl-tail>` | `addSymbol(ID.lexeme, declarator.inh)` |
| `<add-tail> ::= '+' <mul-expr> <add-tail>1` | `add-tail1.inh = new BinaryOp('+', add-tail.inh, mul-expr.node)`; `add-tail.syn = add-tail1.syn` |
| `<add-tail> ::= ε` | `add-tail.syn = add-tail.inh` |

The last two rows show how left associativity is recovered from the right-recursive LL grammar.

**SDT** (actions embedded in productions), e.g.
`<while-stmt> ::= WHILE { L1 = newlabel(); emit(L1 ':') } '(' <expr> ')' { … } <block> { … }`.

SDT for the three-part FOR (labels: `Ltest`, `Lupdate`, `Lexit`):

```
<for-stmt> ::= FOR '('
                 { openScope() }
               <for-init> ';'
                 { Ltest = newlabel(); Lupdate = newlabel(); Lexit = newlabel(); emit(Ltest ':') }
               <for-cond> ';'
                 { if cond present: emit('ifFalse' cond.place 'goto' Lexit) }
               <for-update> ')'
                 { save update code instead of emitting it now }
               <block>
                 { emit(Lupdate ':'); emit(saved update code); emit('goto' Ltest);
                   emit(Lexit ':'); closeScope() }
```

The update is parsed **before** the body but must run **after** it, so its code is generated into a
temporary buffer and emitted after the body. (With an AST, the generator simply visits the update
node after the body node.) `BREAK` jumps to `Lexit`, `CONTINUE` jumps to `Lupdate`; the generator
keeps a stack of `(continue-label, break-label)` pairs for nested loops.

**STRING concatenation**: the semantic analyser checks that both operands of `+` are STRING (or both
numeric); for STRING it annotates the node so TAC emits `x = concat y, z` instead of an arithmetic
`+`. Mixing STRING with any other type (e.g. `"Age: " + 5`) is a type error; use `PRINT("Age: ", 5)`.

### 28.4 Phase 5 – Three-address code (TAC)

**TAC instruction set**:

| Form | Meaning |
|---|---|
| `x = y op z` | binary operation (`+ - * / %`, relational) |
| `x = op y` | unary (`-`, `not`, `(float)`, `(int)`, `(char)`) |
| `x = concat y, z` | STRING concatenation |
| `x = y` | copy |
| `x = y[i]` / `x[i] = y` | indexed load / store |
| `goto L` | unconditional jump |
| `if x relop y goto L` / `ifFalse x goto L` | conditional jumps |
| `param x` / `call f, n` / `x = call f, n` | function call with n arguments |
| `return` / `return x` | return |
| `read x` / `print x` / `println` | I/O (`println` ends a PRINT statement) |
| `L:` | label |

Representations: **quadruples**, **triples** and **indirect triples** can all be produced from this
form.

Example source:

```
INT sum = 0;
FOR (INT i = 1; i <= n; i += 1) {
    IF (i % 2 == 0) { sum += i; }
}
```

TAC:

```
        sum = 0
        i = 1                // initialization
L1:     if i > n goto L3     // condition (re-tested every iteration): leave when NOT (i <= n)
        t1 = i % 2           // body
        if t1 != 0 goto L2
        t2 = sum + i
        sum = t2
L2:     t3 = i + 1           // update; CONTINUE would jump here
        i = t3
        goto L1
L3:                          // exit; BREAK would jump here
```

Because the condition is re-evaluated on every iteration (C-style semantics), an invariant part of
it such as `n * 2` in `i < n * 2` is a natural target for **loop-invariant code motion** in Phase 6.

Boolean expressions use **jumping code** with short-circuit evaluation (`AND`/`OR`), and
every control construct has a single entry and a single exit. The generator allocates symbolic
labels before it emits the jumps that use them (e.g. `Ltest`, `Lupdate`, `Lexit` for a FOR loop),
so no backpatching is needed; backpatching is the equivalent technique for a one-pass translator
that emits numbered instructions before their targets are known.

### 28.5 Phase 6 – Optimization

| Optimization | Python++ example |
|---|---|
| Constant folding | `x = 2 * 3 + 4` → `x = 10` |
| Constant propagation | `a = 5; b = a + 1` → `b = 6` |
| Copy propagation | `t1 = a; b = t1 + 1` → `b = a + 1` |
| Common sub-expression elimination (via **DAG**) | `x = a*b + a*b` → `t1 = a*b; x = t1 + t1` |
| Dead code elimination | code after `RETURN`, `IF (FALSE) { … }`, unused temporaries |
| Strength reduction | `x * 2` → `x + x`; `t = i * 4` in a loop where `i` changes only by `i = i + c` → `t = i * 4` once before the loop and `t = t + 4c` after each update of `i` |
| Loop-invariant code motion | moving `t = n * 2` out of a WHILE body if `n` is not changed in the loop |
| Algebraic simplification | `x + 0`, `x * 1` → `x` |

**DAG construction**: each basic block (found by the leader algorithm on TAC) is converted into a
DAG; identical sub-expressions share a node. Python++ has no pointers or aliasing, so DAG-based
optimization is safe (except across array stores, which kill array-element nodes for that array).

### 28.6 Phase 7 – Target code generation (simulated machine)

The target is a simulated **register machine** (`pypp/codegen.py` generates the code,
`pypp/vm.py` executes it):

- eight general registers `R0`–`R7`, plus the stack pointer `SP` and frame pointer `FP`;
  a register holds one value of any Python++ type and the instruction decides how it is treated
  (`ADD` is INT arithmetic, `FADD` is FLOAT arithmetic);
- byte-addressed memory: globals in a data area starting at `G` = 4096, a stack that grows
  downward from 1048576 in 8-byte slots; element `k` of an array is at `base + k * size`
  with the sizes of §6.1.

Addressing modes: `#5` immediate, `R1` register, `[FP-12]` frame-relative, `[G+4]` global,
`[FP-40+R3]` frame-relative plus an index register (arrays).

**Instruction set**:

```
MOV   Rd, src        LOAD  Rd, mem        STORE Rs, mem
ADD/SUB/MUL/DIV/MOD   Rd, src             (INT, 32-bit wrap, DIV truncates toward zero)
FADD/FSUB/FMUL/FDIV   Rd, src             (FLOAT)
CONCAT Rd, src                            (STRING +)
NEG / FNEG / NOT Rd   ITOF / FTOI / CTOI / BTOI / ITOC Rd      (conversions, §19.3)
CMP   Ra, src        sets the comparison flags
JMP L                JE / JNE / JL / JLE / JG / JGE L          (jump on the flags)
SETE / SETNE / SETL / SETLE / SETG / SETGE Rd                  (Rd = BOOL from the flags)
PUSH src             POP Rd               CALL f              RET
BOUND src, #n, name  runtime check 0 <= src < n (array index)
IN    Rd, type       OUT src, type        OUTNL               HALT
```

`SETcc`, `CONCAT` and `BOUND` extend the Phase 1 list; they are needed for BOOL values,
STRING concatenation and array bounds checking.

**Calling convention**: the caller pushes the arguments from left to right, executes `CALL f`
(which pushes the return address) and then removes the arguments with `ADD SP, #8*n`. The
callee executes `PUSH FP; MOV FP, SP; SUB SP, #size` on entry, leaves its result in `R0`, and
returns with `MOV SP, FP; POP FP; RET`. Inside a function, parameter *i* of *n* is at
`[FP + 16 + 8*(n-1-i)]` and locals and temporaries are at negative offsets `[FP - k]`.
The program starts with `CALL main; HALT`.

**Register allocation** follows the simple code generator of the course, one basic block at a
time: a *register descriptor* records which variables each register holds and an *address
descriptor* records where each variable's current value is. `getReg` chooses, in order, the
register of an operand that dies at this instruction, an empty register, a register whose values
are already in memory or dead, and finally spills (stores) a value. Liveness information from
Phase 6 means dead values are never stored. Changed values that are still live, and changed
globals, are stored at the end of each block, before jumps and before calls.

Example: `INT x = a + b * c;` after `INPUT(a, b, c);` (generated by the compiler):

```
        IN     R1, INT              ; read a
        IN     R2, INT              ; read b
        IN     R3, INT              ; read c
        MUL    R2, R3               ; t1 = b * c
        ADD    R1, R2               ; x = a + t1
        OUT    R1, INT
        OUTNL
```

No `LOAD` or `STORE` is needed: `b` and `a` die at the multiplication and the addition, so their
registers are reused for the results. Runtime errors (division by zero, array index out of
range, invalid input, `CHAR(x)` outside 0..127) are detected by the simulator and reported with
the source line, using the same messages as the TAC interpreter.

---

## 29. Design Conflicts and Their Resolutions

These are the conflicts and ambiguities found while designing Python++ and how each was resolved.

| # | Conflict / ambiguity | Resolution |
|---|---|---|
| C1 | **Dangling ELSE** | Mandatory braces for all IF/ELSE bodies (§24). ELSE ∉ FOLLOW(`<if-stmt>`), so no parser conflict. |
| C2 | **Unary vs. binary minus** (`a - -b`, `-5`) | The lexer always emits `'-'`; the grammar decides by position (`<unary-expr>` vs `<add-op>`). Negative literals are unary minus + literal; constant folding turns `-5` into a constant. Exception: CASE labels allow `'-' INT_LIT` explicitly because they must be compile-time constants. |
| C3 | **Lowercase keywords** (`print`, `if`) are legal identifiers | Kept legal (keywords are case-sensitive by requirement) but the lexer/semantic analyser gives a **warning**. See S10 and M13 for how such code fails. |
| C4 | **`{` means block or initialiser list** | Initialiser lists appear only after `ID [ INT_LIT ] =`; blocks appear only in statement positions. The contexts are disjoint in the grammar. |
| C5 | **`INT` as type vs. as cast** (`INT x` vs `INT(x)`) | A declaration only starts a statement; a cast only appears inside an expression; expressions never start a statement. No lookahead conflict (§23.5). |
| C6 | **Statements beginning with `ID`** (assignment, indexed assignment, call) | Left-factored into `<id-stmt> ::= ID <id-tail> ';'` (§22.2). |
| C7 | **Assignment as expression** would allow `IF (x = 5)` bugs and complicate the grammar | Assignment is a statement only; chained assignment is not allowed. |
| C8 | **`NOT` precedence** (C puts `!` high, Python puts `not` low) | Python-style low precedence; `x == NOT y` needs parentheses. Documented in §8. |
| C9 | **`a < b < c`** means different things in C (compare a BOOL to c) and Python (chained) | Made a **syntax error** (non-associative) to avoid both surprises. |
| C10 | **Integer vs. real division** with `/` | INT/INT → INT (truncation); any FLOAT operand → FLOAT. Use `FLOAT(a) / b` for real division. |
| C11 | **SWITCH fall-through and the meaning of BREAK** | No fall-through. BREAK still allowed in a case and exits the SWITCH (innermost loop-or-SWITCH rule, like C/C++), so behaviour is familiar. |
| C12 | **Arrays as function parameters** would need pass-by-reference and descriptors | Not supported in v1.0; functions use global arrays. Possible v2.0 extension: `INT a[]` parameters passed by reference. |
| C13 | **Calling a function defined later / mutual recursion** | Two-pass semantic analysis: collect all function signatures first. No forward declarations needed. |
| C14 | **`;` inside the FOR header vs. `;` as statement terminator** | The header uses its own productions (`<for-init>`, `<for-cond>`, `<for-update>`), not `<stmt>`, so its two `;` are separators inside the parentheses. Both are mandatory even when parts are empty (`FOR (;;)`), which keeps the header LL(1). |
| C15 | **No `++` / `--` in the FOR update** (C++ habit `i++`) | Python++ has no increment operators (they are expressions with side effects, and `++` would also clash visually with the language name). The update is an ordinary assignment: `i += 1`. `i++` gives a clear syntax error (S11). |
| C21 | **Code order of the FOR update** — the update is written before the body but runs after it | The TAC generator emits the body first, then the update (via the AST, or a buffer in SDT form, §28.3). |
| C22 | **Scope of a FOR header variable** | Declared in a dedicated loop scope wrapping the header and body; it disappears after the loop, so two consecutive loops may both declare `INT i`. |
| C16 | **Nested `/* */` comments** | Not supported; first `*/` closes the comment (documented, §17). |
| C17 | **`!` without `=`** | Not a token → lexical error; use `NOT`. |
| C18 | **Uninitialised variables** | Get type default values (deterministic), with an optional warning. |
| C19 | **PRINT and newlines** | PRINT always ends with a newline; `PRINT()` prints a blank line. A prompt without newline is not possible in v1.0 (minor, accepted for simplicity). |
| C20 | **Main-part variables vs. functions** | Main variables are local to `START…STOP`; only globals (declared before the function) are visible in functions. Prevents hidden dependencies. |

---

## 30. Finalized Design Decisions

The following decisions were reviewed and approved. They apply throughout this document (v1.1).

| # | Topic | Final decision | Where it is applied |
|---|---|---|---|
| D1 | FOR loop | C-style three-part loop `FOR (init; condition; update) { … }`; each part optional; one declaration or assignment in init; one assignment in update; condition must be BOOL. Keywords `TO` and `STEP` removed. | §2.1, §4, §13.1, §18, §20.3, G1 rules 61–69, G2, §23, §26.7/26.9/26.11, M12, S11, §28.3–28.4, C14/C15/C21/C22 |
| D2 | Comments | `//` single-line and `/* … */` multi-line (non-nesting). | §3, §17, L5 |
| D3 | PRINT | Always appends a newline after printing all arguments; `PRINT()` prints an empty line. | §16.1, C19, TAC `println` |
| D4 | Array parameters | Not supported in v1.0. Functions take scalar parameters (by value) and may access global arrays declared before them. | §14.2, §15.2, C12, Program 11 |
| D5 | String concatenation | `STRING + STRING → STRING`; any other mix with STRING is a semantic error; STRING supports only `==`/`!=` comparisons. | §7.1, §19.2, M11, §28.3, TAC `concat` |
| D6 | Implementation | Main compiler in **Python 3**: hand-written lexer, hand-written recursive-descent parser (G2). **PLY** used separately to demonstrate LALR(1) parsing (G1). | Title block, §28.0–28.2 |

### 30.1 Change log

| Version | Changes |
|---|---|
| 1.0 | Initial draft (counting `FOR … TO … STEP` loop, open points listed). |
| 1.1 | Decisions D1–D6 applied: C-style FOR, removed `TO`/`STEP` (28 keywords), FIRST/FOLLOW and LL(1) checks recomputed, examples and error cases updated, Python compiler architecture and PLY demo plan added. |
| 1.1 (editorial) | §28.2 corrected after Phase 3: PLY ε-alternatives are written inline (a shared `empty` rule causes SLR conflicts); PLY conflict reporting needs `debug=True`; G1's verified LR results recorded. No language changes. |
| 1.1 (editorial) | §28 updated after implementation (phases 2–7): actual project layout and command-line options, AST node names, symbolic labels instead of backpatching, induction-variable strength reduction, the implemented target machine, instruction set, calling convention and register allocator. No language changes. |

---

## Appendix A: Token Summary

| Token name | Lexeme / pattern | Token name | Lexeme / pattern |
|---|---|---|---|
| `START` | `START` | `PLUS` | `+` |
| `STOP` | `STOP` | `MINUS` | `-` |
| `INT` | `INT` | `STAR` | `*` |
| `FLOAT` | `FLOAT` | `SLASH` | `/` |
| `CHAR` | `CHAR` | `PERCENT` | `%` |
| `STRING` | `STRING` | `ASSIGN` | `=` |
| `BOOL` | `BOOL` | `PLUS_ASSIGN` | `+=` |
| `VOID` | `VOID` | `MINUS_ASSIGN` | `-=` |
| `CONST` | `CONST` | `STAR_ASSIGN` | `*=` |
| `TRUE` | `TRUE` | `SLASH_ASSIGN` | `/=` |
| `FALSE` | `FALSE` | `PERCENT_ASSIGN` | `%=` |
| `IF` | `IF` | `EQ` | `==` |
| `ELSE` | `ELSE` | `NE` | `!=` |
| `SWITCH` | `SWITCH` | `LT` | `<` |
| `CASE` | `CASE` | `LE` | `<=` |
| `DEFAULT` | `DEFAULT` | `GT` | `>` |
| `FOR` | `FOR` | `GE` | `>=` |
| `WHILE` | `WHILE` | `SEMI` | `;` |
| `DO` | `DO` | `COMMA` | `,` |
| `BREAK` | `BREAK` | `COLON` | `:` |
| `CONTINUE` | `CONTINUE` | `LPAREN` / `RPAREN` | `(` / `)` |
| `RETURN` | `RETURN` | `LBRACE` / `RBRACE` | `{` / `}` |
| `FUNC` | `FUNC` | `LBRACKET` / `RBRACKET` | `[` / `]` |
| `INPUT` | `INPUT` | `ID` | `(letter\|_)(letter\|digit\|_)*` |
| `PRINT` | `PRINT` | `INT_LIT` | `digit+` |
| `AND` | `AND` | `FLOAT_LIT` | `digit+ . digit+` |
| `OR` | `OR` | `CHAR_LIT` | `' (char \| escape) '` |
| `NOT` | `NOT` | `STRING_LIT` | `" (char \| escape)* "` |
| | | `EOF` | end of input (`$`) |

**Totals**: 28 keywords (including the word operators `AND`, `OR`, `NOT`), 17 symbolic operator
tokens (5 arithmetic, 6 assignment, 6 relational; `+`/`-` are also used as unary operators),
9 punctuators, 5 literal/identifier token classes, and EOF.

---

*End of Python++ Language Specification v1.1.*
