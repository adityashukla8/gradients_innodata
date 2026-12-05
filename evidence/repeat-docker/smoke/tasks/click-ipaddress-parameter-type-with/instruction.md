# Add `click.IPAddress` parameter type and `click.IP_ADDRESS`

## Background
Click has built-in types for UUIDs, ints, paths and so on, but nothing for IP addresses. Users currently write their own callbacks to turn strings into `ipaddress` objects and to produce good error messages. Click should provide a built-in parameter type that does this. It should optionally restrict the IP version and optionally parse CIDR networks.

## Requirements
1. `click.IPAddress` is a new public parameter type, and `click.IP_ADDRESS` is a ready-made default instance of it (`IPAddress()`). Both are exported from the top-level `click` package. The type's `name` is `"ip_address"`.
2. Constructor: `IPAddress(version=None, network=False, strict=True)`. `version` may be `None`, `4` or `6`. Any other value must raise `ValueError` at construction. That covers `5`, `0`, `"4"`, `4.5` and `True`. `bool` is rejected even though `True == 1`.
3. Default mode (`network=False`) converts a string to `ipaddress.IPv4Address` or `ipaddress.IPv6Address`, depending on the string.
4. Network mode (`network=True`) converts a string to `ipaddress.IPv4Network` or `ipaddress.IPv6Network`. A bare address with no `/` becomes a single-host network (`/32` or `/128`).
5. `strict` only matters in network mode.
   - When `strict` is true, a value with a `/` whose host bits are set (e.g. `10.0.0.1/24`) must fail.
   - A clean network (`10.0.0.0/24`), `/32` hosts and bare addresses are accepted.
   - When `strict` is false, the host bits are masked off, so `10.0.0.1/24` becomes `10.0.0.0/24`.
6. When `version` is set, a value of the other IP version must fail validation.
7. Strings are not stripped. Leading or trailing whitespace (including a trailing newline) and the empty string must be rejected as invalid, in both modes.
8. Values that are already `ipaddress` objects are accepted.
   - An address object passes through unchanged (same object) in address mode.
   - A network object passes through unchanged (same object) in network mode.
   - In network mode an address object is converted to a single-host network.
   - A network object in address mode is rejected.
   - The `version` restriction applies to objects too.
9. All failures must raise `click.BadParameter` (usage error, exit code 2 on the CLI). The messages must be exactly:
   - Invalid or wrong-version value: `{value!r} is not a valid {kind}.` The kind is `IP address` or `IP network` when no version is set. With a version it is `IPv4 address`, `IPv6 network`, and so on. Example: `'::1' is not a valid IPv4 address.`
   - Strict host-bit failure: `{value!r} has host bits set.` Example: `'10.0.0.1/24' has host bits set.`
   
   Messages should be translatable like other Click messages.
10. The metavar shown in help is `IP` in address mode and `IP_NETWORK` in network mode (e.g. `--ip IP`).
11. `to_info_dict()` returns the usual base entries (with `param_type` equal to `"IPAddress"`) plus `version`, `network` and `strict`, holding the constructor values.
12. It must work with options and arguments, `multiple=True`, `nargs>1`, and string defaults. Defaults are converted, so an invalid or strict-violating default fails the same way as user input.
13. `import click` must stay lightweight. Don't import `ipaddress` at module import time if it can be avoided.
14. Add a changelog entry to `CHANGES.md` and an API docs entry for `IP_ADDRESS` in `docs/api.md`.

## Interface
```python
class IPAddress(ParamType):
    name = "ip_address"
    def __init__(self, version: int | None = None, network: bool = False, strict: bool = True) -> None: ...
    def to_info_dict(self) -> dict: ...
    def get_metavar(self, param, ctx) -> str: ...
    def convert(self, value, param, ctx): ...

IP_ADDRESS: IPAddress
```
Both are importable as `click.IPAddress` and `click.IP_ADDRESS`.

## Examples
(Illustrative.)
- `click.IPAddress().convert("10.0.0.1", None, None)` returns `IPv4Address('10.0.0.1')`.
- `click.IPAddress(network=True, strict=False).convert("10.0.0.1/24", None, None)` returns `IPv4Network('10.0.0.0/24')`.
- `--ip ::1` with `IPAddress(version=4)` exits with code 2. The output contains `'::1' is not a valid IPv4 address.`
- `--ip 10.0.0.1/24` with `IPAddress(network=True)` exits with code 2. The output contains `'10.0.0.1/24' has host bits set.`

## Constraints
- Keep existing behaviour and public API backward compatible.
- Do not add dependencies.
- Do not modify existing tests.
