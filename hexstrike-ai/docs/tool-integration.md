# Tool integration guide

Every tool is an adapter in `integrations/`. Adapters are small, typed and
independent from the API and MCP layers.

## Contract

`integrations.base.ToolAdapter` provides:

- Metadata: `name`, `category`, `domain`, `binary`, `library`, `description`.
- Policy: `risk`, `requires_approval`, `enabled`, `timeout`, `cacheable`.
- Scope: `target_param` names the parameter that the scope enforcer validates.
- Discovery: `available()` and `availability_detail()` check `PATH` and Python
  modules, and explain what is missing.
- Validation: `parameter_specs()` returns `ParameterSpec` rules. Unknown keys are
  rejected.
- Execution: `build_command(params)` returns an argv list. A shell is never used.
- Parsing: `parse(process_result, params)` returns a JSON serializable dict.

`services/process_manager.ProcessManager` runs the argv with a clean environment,
a new process group, a hard timeout, output caps and no shell. Credential-like
environment variables are removed before the child starts.

## Add a tool

1. Create `integrations/<name>/adapter.py` with a `ToolAdapter` subclass.
2. Declare parameters with `ParameterSpec`. Use a strict regex for anything that
   reaches the command line.
3. Build argv only from validated values. Do not concatenate strings.
4. Parse output into structured data; raise `ParseError` when the output is not
   usable.
5. Register the class in `integrations/loader.py:ADAPTER_CLASSES`.
6. Add metadata to `config/tools.yaml`: risk, timeout, parser, description and
   parameter names. YAML parameter names must exist in the adapter.
7. Add unit tests for validation, argv building and parsing.

Example skeleton:

```python
class MyToolAdapter(ToolAdapter):
    name = "mytool"
    binary = "mytool"
    risk = "low"
    timeout = 120
    target_param = "target"

    @classmethod
    def parameter_specs(cls):
        return (ParameterSpec("target", required=True, pattern=r"^[A-Za-z0-9.-]{1,253}$"),)

    def build_command(self, params):
        return ["mytool", "--json", "--", params["target"]]

    def parse(self, result, params):
        return {"target": params["target"], "raw_lines": len(result.stdout.splitlines())}
```

## Implemented adapters

| Adapter | Binary or library | Risk | Notes |
| --- | --- | --- | --- |
| `nmap` | `nmap` | medium | Fixed scan presets, token checked arguments |
| `nuclei` | `nuclei` | high | JSONL, approval for `active_testing` |
| `radare2` | `r2` | low | `ij`, `iij`, `aflj` JSON documents |
| `ghidra` | `analyzeHeadless` | medium | Uses `scripts/export_functions.py`, needs `GHIDRA_HOME` |
| `gdb` | `gdb` | high | Fixed read only command list, approval for `exploit_execution` |
| `pwntools` | `pwn` | low | Fixed script reads ELF metadata only |
| `angr` | `angr` | medium | CFG fast; optional symbolic exploration with `find_address` |
| `strings` | `strings` | low | Min length filter, interesting string hints |
| `objdump` | `objdump` | low | Section headers |
| `binwalk` | `binwalk` | low | Signature scan |
| `checksec` | `checksec` | low | JSON or text protections |

Availability is reported per tool. A missing tool does not break a workflow: the
engine returns a skip and the module records `skipped_tools`. The tests cover
this path.

## Safety rules

- Validate before executing; never pass raw user text to argv.
- No shell, no `eval`, no user supplied code for script wrappers.
- Bound timeouts, output size and request counts.
- Destructive or intrusive tools require approval.
- Scope is checked for every tool with a `target_param`.
