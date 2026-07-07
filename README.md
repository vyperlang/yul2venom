# Yul2Venom

Yul to Vyper Venom IR translator.

This project takes Yul source as input and emits Venom IR. It does not invoke
`solc`, and it does not compile Venom IR to EVM bytecode. If bytecode is needed,
pipe or write the generated Venom IR into a compatible Vyper Venom compiler
entrypoint.

```text
Yul -> Venom IR
```

## Requirements

- Python 3.11+
- Vyper Venom IR Python modules, either installed as a package or available from
  a local Vyper checkout

## Installation

```bash
git clone https://github.com/yourorg/yul2venom.git
cd yul2venom

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

If Vyper is not installed in the active environment, clone a compatible Vyper
checkout next to this repository or pass it explicitly with `--vyper-path`.

## Quick Start

```bash
source .venv/bin/activate

# Translate a single-object Yul file to Venom IR.
python -m yul_to_venom.cli.solvenom MyContract.yul

# Translate a specific top-level object.
python -m yul_to_venom.cli.solvenom MyContract.yul --object Token

# Write Venom IR to a file.
python -m yul_to_venom.cli.solvenom MyContract.yul -o MyContract.venom
```

## Usage

```text
python -m yul_to_venom.cli.solvenom <yul_file> [options]
```

### Options

| Flag | Description |
|------|-------------|
| `--object NAME` | Translate a specific top-level Yul object |
| `--all` | Translate all top-level Yul objects in the file |
| `--json` | Output JSON with Venom IR |
| `-o FILE` | Write output to file instead of stdout |
| `-l IDENTIFIER=ADDR` | Resolve a `linkersymbol` identifier to an address, can repeat |
| `--vyper-path PATH` | Path to Vyper repository |
| `-v` | Verbose output |

Single-object Yul files do not need `--object`. Multi-object files require
`--object` unless `--all` is used.

The legacy `--contract` alias is accepted as a synonym for `--object`.

## JSON Output

```json
{
  "objectName": "Token",
  "sourcePath": "contracts/Token.yul",
  "venomIR": "function __global { ... }"
}
```

## Compiling Venom IR

Some Vyper branches expose a Venom IR compiler entrypoint:

```bash
python -m vyper.cli.venom_main MyContract.venom
```

That step is intentionally outside this project.

## Testing

```bash
python -m pytest test_solvenom.py -v
```

## License

See LICENSE file for details.
