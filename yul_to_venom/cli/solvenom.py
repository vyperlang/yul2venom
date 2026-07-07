#!/usr/bin/env python3
"""
Yul-to-Venom command line interface.

This tool reads Yul source files and emits Vyper Venom IR. It deliberately
stops at Venom IR; bytecode generation is left to Vyper's Venom tooling.

Usage:
    python -m yul_to_venom.cli.solvenom <yul_file> [options]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

__version__ = "0.1.0"

_this_file = Path(__file__).resolve()
_repo_root = _this_file.parents[2]
sys.path.insert(0, str(_repo_root))


@dataclass
class TranslationResult:
    """Result of translating a single Yul object to Venom IR."""

    object_name: str
    source_path: str
    venom_ir: str


@dataclass
class MultiObjectResult:
    """Result of translating all top-level objects in a Yul file."""

    objects: Dict[str, TranslationResult]
    primary_object: Optional[str]
    warnings: list[str]


class YulVenomTranslator:
    """Yul to Venom IR translator."""

    def __init__(self, vyper_path: Optional[str] = None):
        from test_validation.runners.yul_transpiler import YulTranspiler

        self.transpiler = YulTranspiler(vyper_path=vyper_path)

    def translate(
        self,
        yul_file: Path,
        object_name: Optional[str] = None,
        link_libraries: Optional[Mapping[str, int | str]] = None,
    ) -> TranslationResult:
        yul_code = self._read_yul(yul_file)
        selected_name = self._select_object_name(yul_code, object_name)

        try:
            venom_ir = self.transpiler.compile_yul_to_venom_ir(
                yul_code,
                object_name=selected_name,
                link_libraries=link_libraries,
            )
        except Exception as e:
            raise RuntimeError(f"Yul to Venom translation failed: {e}") from e

        return TranslationResult(
            object_name=selected_name,
            source_path=str(yul_file),
            venom_ir=venom_ir,
        )

    def translate_all(
        self,
        yul_file: Path,
        link_libraries: Optional[Mapping[str, int | str]] = None,
    ) -> MultiObjectResult:
        yul_code = self._read_yul(yul_file)
        objects = self.transpiler.list_objects(yul_code)
        results: Dict[str, TranslationResult] = {}
        warnings: list[str] = []

        for name in objects:
            try:
                results[name] = self.translate(
                    yul_file,
                    object_name=name,
                    link_libraries=link_libraries,
                )
            except Exception as e:
                warnings.append(f"{name}: {e}")

        if not results and objects:
            warnings.append("No Yul objects translated successfully")

        return MultiObjectResult(
            objects=results,
            primary_object=self._default_object_name(objects.keys(), yul_file),
            warnings=warnings,
        )

    def _read_yul(self, yul_file: Path) -> str:
        if not yul_file.exists():
            raise FileNotFoundError(f"Yul file not found: {yul_file}")

        with open(yul_file, "r") as f:
            return f.read()

    def _select_object_name(self, yul_code: str, object_name: Optional[str]) -> str:
        objects = self.transpiler.list_objects(yul_code)
        if not objects:
            raise ValueError("No Yul objects found in input")

        if object_name is not None:
            selected = self.transpiler._select_yul_object(yul_code, object_name)
            return selected.name

        if len(objects) == 1:
            return next(iter(objects))

        available = ", ".join(objects)
        raise ValueError(
            "Multiple Yul objects detected; specify --object. "
            f"Available: {available}"
        )

    @staticmethod
    def _default_object_name(names, yul_file: Path) -> Optional[str]:
        names = list(names)
        if not names:
            return None

        stem = yul_file.stem
        for name in names:
            if name == stem or name.lower() == stem.lower():
                return name

        return names[0]


def _parse_library_arg(value: str) -> Tuple[str, str]:
    """Parse --library argument in format 'identifier=address'."""
    if "=" not in value:
        raise argparse.ArgumentTypeError(
            f"Invalid library format '{value}'. Expected 'identifier=address'"
        )
    name, address = value.split("=", 1)
    return name.strip(), address.strip()


def _json_result(result: TranslationResult) -> dict:
    return {
        "objectName": result.object_name,
        "sourcePath": result.source_path,
        "venomIR": result.venom_ir,
    }


def main():
    parser = argparse.ArgumentParser(
        prog="yul2venom",
        description="Yul to Vyper Venom IR translator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s MyContract.yul                    # Translate a single-object Yul file
  %(prog)s MyContract.yul --object Token     # Translate a specific top-level object
  %(prog)s MyContract.yul --json             # Emit JSON
  %(prog)s MyContract.yul --all              # Translate all top-level objects
  %(prog)s MyContract.yul --library Math=0x1234...  # Resolve linkersymbol
        """,
    )

    parser.add_argument(
        "yul_file",
        type=Path,
        help="Path to Yul source file",
    )

    parser.add_argument(
        "--object",
        "--contract",
        "-c",
        type=str,
        default=None,
        dest="object_name",
        help="Top-level Yul object name to translate (auto-selected for single-object input)",
    )

    parser.add_argument(
        "--all",
        "-a",
        action="store_true",
        help="Translate all top-level objects in the file",
    )

    parser.add_argument(
        "--json",
        action="store_true",
        help="Output JSON with Venom IR",
    )

    parser.add_argument(
        "--library",
        "-l",
        action="append",
        type=_parse_library_arg,
        default=[],
        dest="libraries",
        metavar="IDENTIFIER=ADDRESS",
        help="Resolve linkersymbol identifier to address (can be repeated)",
    )

    parser.add_argument(
        "--vyper-path",
        type=str,
        default=None,
        help="Path to Vyper repository (auto-detected if not specified)",
    )

    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Verbose output",
    )

    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        metavar="FILE",
        help="Write output to FILE instead of stdout",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    args = parser.parse_args()

    if args.object_name and args.all:
        print("Error: --object and --all cannot be used together", file=sys.stderr)
        sys.exit(1)

    if not args.yul_file.exists():
        print(f"Error: File not found: {args.yul_file}", file=sys.stderr)
        sys.exit(1)

    if args.yul_file.suffix != ".yul":
        print(f"Warning: File '{args.yul_file}' does not have .yul extension", file=sys.stderr)

    link_libraries = dict(args.libraries) if args.libraries else None

    try:
        translator = YulVenomTranslator(vyper_path=args.vyper_path)
    except Exception as e:
        print(f"Error initializing translator: {e}", file=sys.stderr)
        sys.exit(1)

    output_file = None
    try:
        output_file = open(args.output, "w") if args.output else sys.stdout

        if args.all:
            result = translator.translate_all(
                args.yul_file,
                link_libraries=link_libraries,
            )

            if args.json:
                output = {
                    "objects": {
                        name: _json_result(r)
                        for name, r in result.objects.items()
                    },
                    "primaryObject": result.primary_object,
                    "warnings": result.warnings,
                }
                print(json.dumps(output, indent=2), file=output_file)
            else:
                for name, r in result.objects.items():
                    print(f"# === Object: {name} ===", file=output_file)
                    print(r.venom_ir, file=output_file)
                    print(file=output_file)

                if result.warnings:
                    for warning in result.warnings:
                        print(f"Warning: {warning}", file=sys.stderr)

        else:
            result = translator.translate(
                args.yul_file,
                object_name=args.object_name,
                link_libraries=link_libraries,
            )

            if args.verbose:
                print(f"Translated: {result.source_path}:{result.object_name}", file=sys.stderr)

            if args.json:
                print(json.dumps(_json_result(result), indent=2), file=output_file)
            else:
                print(result.venom_ir, file=output_file)

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        if args.verbose:
            import traceback

            traceback.print_exc()
        sys.exit(1)

    finally:
        if output_file is not None and args.output:
            output_file.close()


if __name__ == "__main__":
    main()
