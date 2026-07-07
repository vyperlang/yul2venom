#!/usr/bin/env python3
"""
Main test suite for Yul-to-Venom transpilation validation.
"""

import pytest

from test_validation.venom_utils import assert_ctx_eq
from vyper.venom.parser import parse_venom


class TestYulTranspilation:
    """Test Yul transpilation functionality."""

    def test_yul_to_venom_ir(self, yul_transpiler, simple_yul):
        """Test Yul to Venom IR conversion."""
        venom_ir = yul_transpiler.compile_yul_to_venom_ir(simple_yul)
        
        assert venom_ir is not None
        assert "function __global" in venom_ir
        assert "mstore" in venom_ir

    def test_multi_return_destructuring(self, yul_transpiler):
        multi_return_yul = """
        object "MultiReturn" {
            code {
                function foo() -> a, b {
                    a := 1
                    b := 2
                }

                let x, y := foo()
                mstore(0, x)
                mstore(32, y)
                return(0, 64)
            }
        }
        """

        expected_ir = """
        function __global {
          __global:
              %1, %2 = invoke @foo
              %x = %1
              %y = %2
              mstore 0, %x
              mstore 32, %y
              return 0, 64

          revert:
              revert 0, 0
        }

        function foo {
          foo:
              %1 = param
              %a = 1
              %b = 2
              ret %1, %b, %a
        }
        """

        actual_ir = yul_transpiler.compile_yul_to_venom_ir(multi_return_yul)
        expected_ctx = parse_venom(expected_ir)
        actual_ctx = parse_venom(actual_ir)

        assert_ctx_eq(expected_ctx, actual_ctx)

    def test_yul_syntax_validation(self, yul_transpiler):
        """Test Yul syntax validation."""
        valid_yul = """
        object "Test" {
            code {
                mstore(0, 1)
            }
        }
        """
        
        invalid_yul = """
        object "Test" {
            code {
                invalid_opcode(
            }
        }
        """
        
        is_valid, error = yul_transpiler.validate_yul_syntax(valid_yul)
        assert is_valid is True
        assert error is None
        
        is_valid, error = yul_transpiler.validate_yul_syntax(invalid_yul)
        assert is_valid is False
        assert error is not None


class TestEndToEnd:
    """End-to-end integration tests."""

    def test_simple_storage_translation(self, yul_transpiler, simple_yul_file):
        """Test end-to-end translation of a stored Yul fixture."""
        yul_code = simple_yul_file.read_text()

        venom_ir = yul_transpiler.compile_yul_to_venom_ir(yul_code)
        assert venom_ir is not None
        assert "function" in venom_ir

    @pytest.mark.parametrize("fixture_file", [
        "arithmetic.yul",
        "control_flow.yul",
    ])
    def test_yul_fixture_translation(self, yul_transpiler, fixtures_dir, fixture_file):
        """Test translation of various Yul fixtures."""
        yul_file = fixtures_dir / "yul" / fixture_file

        if not yul_file.exists():
            pytest.skip(f"Yul fixture not found: {yul_file}")

        yul_code = yul_file.read_text()
        assert yul_code is not None
        assert len(yul_code) > 100

        # Validate Yul syntax
        is_valid, error = yul_transpiler.validate_yul_syntax(yul_code)
        assert is_valid, f"Invalid Yul syntax: {error}"

        # Compile to Venom IR
        venom_ir = yul_transpiler.compile_yul_to_venom_ir(yul_code)
        assert venom_ir is not None
        assert "function" in venom_ir


class TestCLICompatibility:
    """Test CLI interface compatibility."""

    def test_cli_venom_generation(self, yul_transpiler, fixtures_dir):
        """Test Venom IR generation via CLI."""
        # Create a simple Yul file
        yul_file = fixtures_dir / "yul" / "test_cli_venom.yul"
        yul_file.parent.mkdir(exist_ok=True)
        
        yul_content = """
        object "Test" {
            code {
                let x := 42
                mstore(0, x)
                return(0, 32)
            }
        }
        """
        
        with open(yul_file, 'w') as f:
            f.write(yul_content)
        
        # Compile via CLI
        venom_ir = yul_transpiler.compile_via_cli(yul_file, output_format="venom")
        
        assert venom_ir is not None
        assert "function" in venom_ir
        assert "mstore" in venom_ir


if __name__ == "__main__":
    # Run tests with pytest
    pytest.main([__file__, "-v", "--tb=short"])
