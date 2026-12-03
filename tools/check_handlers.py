"""Safety check: aiogram runs the FIRST handler whose filters match, so a command handler that is written
below a catch-all handler (e.g. "every private message") never runs. Run:  python tools/check_handlers.py"""
import ast
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "app" / "main.py")
tree = ast.parse(path.read_text(encoding="utf-8"))

CATCH_ALL = ("F.chat.type == 'private'", "F.chat.type.in_(GROUP_TYPES)")
catch_all_at = {}
commands = []  # (line, name, decorator text)
for node in tree.body:
    if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
        continue
    for dec in node.decorator_list:
        text = ast.unparse(dec)
        if not text.startswith("dp.message("):
            continue
        inner = text[len("dp.message("):-1]
        if inner in CATCH_ALL:
            catch_all_at.setdefault(inner, node.lineno)
        elif "Command(" in inner:
            commands.append((node.lineno, node.name, inner))

problems = []
for line, name, inner in commands:
    for catch, first in catch_all_at.items():
        group_only = "GROUP_TYPES" in inner
        private_only = "'private'" in inner
        applies = (catch == CATCH_ALL[0] and not group_only) or (catch == CATCH_ALL[1] and not private_only)
        if applies and line > first:
            problems.append(f"line {line}: {name} ({inner}) is below the catch-all {catch} (line {first}) and will never run")

if problems:
    print("\n".join(problems))
    sys.exit(1)
print(f"OK: {len(commands)} command handlers, all above the catch-all handlers")
