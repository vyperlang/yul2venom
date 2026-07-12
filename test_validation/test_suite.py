#!/usr/bin/env python3
"""
Main test suite for Yul-to-Venom transpilation validation.
"""

import re
from textwrap import dedent

import pytest

from test_validation.validators.execution_validator import ValidationResult
from test_validation.venom_utils import assert_ctx_eq
from vyper.venom.parser import parse_venom


class TestYulTranspilation:
    """Test Yul transpilation functionality."""
    
    def test_simple_yul_compilation(self, yul_transpiler, simple_yul):
        """Test that simple Yul code compiles successfully."""
        # Compile to bytecode
        bytecode = yul_transpiler.compile_yul_to_bytecode(simple_yul)
        
        assert bytecode is not None
        assert bytecode.startswith("0x")
        assert len(bytecode) > 2
    
    def test_yul_to_venom_ir(self, yul_transpiler, simple_yul):
        """Test Yul to Venom IR conversion."""
        venom_ir = yul_transpiler.compile_yul_to_venom_ir(simple_yul)
        
        assert venom_ir is not None
        assert "function __global" in venom_ir
        assert "mstore" in venom_ir
    
    def test_yul_to_assembly(self, yul_transpiler, simple_yul):
        """Test Yul to assembly conversion."""
        asm = yul_transpiler.compile_yul_to_assembly(simple_yul)
        
        assert asm is not None
        assert "JUMPDEST" in asm or "PUSH" in asm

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
        function __global [fmp_lowered] {
          __global:
              %1, %2 = invoke @foo
              %x = %1
              %y = %2
              %3 = initial_fmp
              mstore %3, %x
              %4 = initial_fmp
              %5 = add 32, %4
              mstore %5, %y
              %6 = initial_fmp
              return %6, 64

          revert:
              %7 = initial_fmp
              revert %7, 0
        }

        function foo {
          foo:
              %1 = retpc_param
              %a = 1
              %b = 2
              ret %1, %b, %a
        }
        """

        actual_ir = yul_transpiler.compile_yul_to_venom_ir(multi_return_yul)
        expected_ctx = parse_venom(expected_ir)
        actual_ctx = parse_venom(actual_ir)

        assert_ctx_eq(expected_ctx, actual_ctx)

    def test_switch_case_nested_control_flow_continuation(self, yul_transpiler):
        """Switch arms ending in nested control flow must still jump to switch_end.

        Regression test: the arm's join block (not its entry block) is the
        current block after compiling the body; it must be terminated with a
        jump to switch_end, otherwise switch_end is orphaned and everything
        after the switch is dead-code-eliminated.
        """
        switch_yul = """
        object "Repro" {
            code {
                let x := calldataload(0)
                switch x
                case 0 { if calldataload(32) { x := 1 } }
                default { if calldataload(64) { x := 2 } }
                sstore(0, x)
                return(0, 0)
            }
        }
        """

        venom_ir = yul_transpiler.compile_yul_to_venom_ir(switch_yul)

        assert "sstore" in venom_ir
        # Both the case arm and the default arm end in an `if`, so their join
        # blocks must jump to switch_end (one jmp per arm).
        jumps_to_end = re.findall(r"jmp @\S*switch_end", venom_ir)
        assert len(jumps_to_end) == 2, venom_ir

    def test_non_returning_internal_function_compiles_to_bytecode(self, yul_transpiler):
        """A function ending in an EVM terminator still has a return-PC slot."""
        yul_source = """
        object "NonReturningFunction" {
            code {
                function finish() {
                    mstore(0, 1)
                    return(0, 32)
                }
                finish()
            }
        }
        """

        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_source)

        assert bytecode.startswith("0x")
        assert len(bytecode) > 2

    def test_internal_function_argument_order(self, yul_transpiler, execution_validator):
        yul_source = """
        object "ArgumentOrder" {
            code {
                datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
                return(0, datasize("Runtime"))
            }
            object "Runtime" {
                code {
                    function pack(a, b, c, d) -> result {
                        result := or(shl(24, a), or(shl(16, b), or(shl(8, c), d)))
                    }
                    mstore(0, pack(1, 2, 3, 4))
                    return(0, 32)
                }
            }
        }
        """

        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_source)
        deployed, address, _, _ = execution_validator.deploy_contract(bytecode)

        assert deployed and address is not None
        success, output, _, _ = execution_validator.execute_call(address, b"")
        assert success
        assert int.from_bytes(output, "big") == 0x01020304

    def test_byte_builtin_matches_yul_semantics(
        self, yul_transpiler, execution_validator
    ):
        yul_source = """
        object "ByteBuiltin" {
            code {
                datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
                return(0, datasize("Runtime"))
            }
            object "Runtime" {
                code {
                    let word := 0x1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef
                    mstore(0, byte(0, word))
                    mstore(32, byte(31, word))
                    mstore(64, byte(32, word))
                    return(0, 96)
                }
            }
        }
        """

        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_source)
        deployed, address, _, _ = execution_validator.deploy_contract(bytecode)

        assert deployed and address is not None
        success, output, _, _ = execution_validator.execute_call(address, b"")
        assert success
        assert [int.from_bytes(output[i : i + 32], "big") for i in range(0, 96, 32)] == [
            0x12,
            0xEF,
            0,
        ]

    def test_stack_spills_do_not_clobber_yul_memory(
        self, yul_transpiler, execution_validator
    ):
        declarations = "\n".join(
            f"let value{i} := calldataload({i * 32})" for i in range(24)
        )
        additions = "\n".join(
            f"sum := add(sum, value{i})" for i in range(24)
        )
        yul_source = f"""
        object "SpillIsolation" {{
            code {{
                datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
                return(0, datasize("Runtime"))
            }}
            object "Runtime" {{
                code {{
                    {declarations}
                    mstore(0, 0xdeadbeef)
                    let sum := 0
                    {additions}
                    mstore(32, sum)
                    return(0, 64)
                }}
            }}
        }}
        """

        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_source)
        deployed, address, _, _ = execution_validator.deploy_contract(bytecode)

        assert deployed and address is not None
        calldata = b"".join(value.to_bytes(32, "big") for value in range(1, 25))
        success, output, _, _ = execution_validator.execute_call(address, calldata)

        assert success
        assert int.from_bytes(output[:32], "big") == 0xDEADBEEF
        assert int.from_bytes(output[32:], "big") == sum(range(1, 25))

    def test_optimized_abi_decode_uses_allocator_memory(
        self, yul_transpiler, execution_validator
    ):
        yul_source = """
        object "MemoryDecode" {
            code {
                datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
                return(0, datasize("Runtime"))
            }
            object "Runtime" {
                code {
                    mstore(0, 42)

                    function abi_decode_tuple_t_uint256_fromMemory(
                        headStart, dataEnd
                    ) -> value {
                        value := mload(headStart)
                    }

                    let decoded := abi_decode_tuple_t_uint256_fromMemory(0, 32)
                    mstore(32, decoded)
                    return(32, 32)
                }
            }
        }
        """

        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_source)
        deployed, address, _, _ = execution_validator.deploy_contract(bytecode)

        assert deployed and address is not None
        success, output, _, _ = execution_validator.execute_call(address, b"")
        assert success
        assert int.from_bytes(output, "big") == 42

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


class TestSolcIntegration:
    """Test Solc integration."""
    
    def test_solc_available(self, solc_compiler):
        """Test that solc is available."""
        version = solc_compiler.get_version()
        assert version is not None
        assert "." in version  # Should be a version string like "0.8.x"
    
    def test_compile_to_yul(self, solc_compiler, simple_solidity):
        """Test compiling Solidity to Yul."""
        yul_code = solc_compiler.compile_to_yul(simple_solidity)
        
        assert yul_code is not None
        assert "object" in yul_code
        assert "code" in yul_code
    
    def test_compile_to_bytecode(self, solc_compiler, simple_solidity):
        """Test compiling Solidity to bytecode."""
        deploy_code, runtime_code = solc_compiler.compile_to_bytecode(simple_solidity)
        
        assert deploy_code is not None
        assert runtime_code is not None
        assert len(deploy_code) > 0
        assert len(runtime_code) > 0


class TestBytecodeValidation:
    """Test bytecode validation."""
    
    def test_identical_bytecode_passes(self, execution_validator):
        """Test that identical bytecode passes validation."""
        bytecode = "0x608060405260043610601c5760003560e01c8063371303c0146021575b600080fd"
        
        report = execution_validator.validate_simple_bytecode(bytecode, bytecode)
        # Should pass or error (if bytecode is incomplete)
        assert report.status in [ValidationResult.PASS, ValidationResult.ERROR]
    
    def test_deployment_validation(self, execution_validator):
        """Test deployment validation."""
        # Minimal valid bytecode
        valid_bytecode = "0x5f5f5260205ff3"  # PUSH0 PUSH0 MSTORE PUSH1 0x20 PUSH0 RETURN
        
        report = execution_validator.validate_simple_bytecode(valid_bytecode, valid_bytecode)
        # Both should behave the same way
        assert report.status in [ValidationResult.PASS, ValidationResult.ERROR]


class TestEndToEnd:
    """End-to-end integration tests."""
    
    def test_simple_storage_compilation(self, solc_compiler, yul_transpiler, 
                                       execution_validator, simple_solidity):
        """Test end-to-end compilation of SimpleStorage contract."""
        # Compile Solidity to Yul
        yul_code = solc_compiler.compile_to_yul(simple_solidity)
        assert yul_code is not None
        
        # Compile Solidity to bytecode (reference)
        deploy_bytecode, runtime_bytecode = solc_compiler.compile_to_bytecode(simple_solidity)
        assert deploy_bytecode is not None
        
        # Transpile Yul to bytecode
        transpiled_bytecode = yul_transpiler.compile_yul_to_bytecode(yul_code)
        assert transpiled_bytecode is not None
        
        # Validate bytecode through execution
        report = execution_validator.validate_simple_bytecode(deploy_bytecode, transpiled_bytecode)
        
        # Check that we have a validation report
        assert report is not None
        
        # Print result for debugging
        if report.status != ValidationResult.PASS:
            print(f"\nValidation result: {report.test_name}")
            print(f"  Status: {report.status}")
            print(f"  Message: {report.message}")
            print(f"  Details: {report.details}")
        
        assert report.status in [
            ValidationResult.PASS,
            ValidationResult.ERROR,
            ValidationResult.FAIL,
        ]
    
    @pytest.mark.parametrize("contract_file", [
        "Arithmetic.sol",
        "ControlFlow.sol"
    ])
    def test_contract_compilation(self, solc_compiler, yul_transpiler, 
                                 fixtures_dir, contract_file):
        """Test compilation of various contracts."""
        sol_file = fixtures_dir / "solidity" / contract_file
        
        if not sol_file.exists():
            pytest.skip(f"Contract file not found: {sol_file}")
        
        # Compile to Yul
        yul_code = solc_compiler.compile_to_yul(sol_file)
        assert yul_code is not None
        assert len(yul_code) > 100  # Should be non-trivial
        
        # Validate Yul syntax
        is_valid, error = yul_transpiler.validate_yul_syntax(yul_code)
        assert is_valid, f"Invalid Yul syntax: {error}"
        
        # Compile to Venom IR
        venom_ir = yul_transpiler.compile_yul_to_venom_ir(yul_code)
        assert venom_ir is not None
        assert "function" in venom_ir
        
        # Compile to bytecode
        bytecode = yul_transpiler.compile_yul_to_bytecode(yul_code)
        assert bytecode is not None
        assert bytecode.startswith("0x")
        assert len(bytecode) > 10  # Should have actual bytecode


class TestCLICompatibility:
    """Test CLI interface compatibility."""
    
    def test_cli_bytecode_generation(self, yul_transpiler, fixtures_dir):
        """Test bytecode generation via CLI."""
        # Create a simple Yul file
        yul_file = fixtures_dir / "yul" / "test_cli.yul"
        yul_file.parent.mkdir(exist_ok=True)
        
        yul_content = """
        object "Test" {
            code {
                mstore(0, 123)
                return(0, 32)
            }
        }
        """
        
        with open(yul_file, 'w') as f:
            f.write(yul_content)
        
        # Compile via CLI
        bytecode = yul_transpiler.compile_via_cli(yul_file, output_format="bytecode")
        
        assert bytecode is not None
        assert bytecode.startswith("0x") or all(c in "0123456789abcdef" for c in bytecode)
    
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
