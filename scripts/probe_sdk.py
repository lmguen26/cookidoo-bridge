"""Read-only SDK smoke test; no login, secrets, or account mutations."""
import importlib
import importlib.metadata
import inspect
import sys

distribution, module = sys.argv[1:]
sdk = importlib.import_module(module)
print("Python:", sys.version.split()[0])
print("Distribution:", distribution, importlib.metadata.version(distribution))
name = "CookidooClient" if module == "cookidoo" else "Cookidoo"
client = getattr(sdk, name)
assert inspect.isclass(client)
print("Client:", name, inspect.signature(client))
for n in sorted(dir(client)):
    if n.startswith("_"):
        continue
    member = getattr(client, n)
    if callable(member):
        try:
            print(n, inspect.signature(member))
        except (TypeError, ValueError):
            print(n)
    elif isinstance(member, property):
        print(n, "(property)")
print("PASS: SDK import and public client inspection. Authentication and live features NOT tested.")
