#!/usr/bin/env python3
"""
Tests for the Yul-to-Venom CLI (yul_to_venom/cli/solvenom.py).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent
FIXTURES_DIR = REPO_ROOT / "test_validation" / "fixtures" / "yul"


def has_compatible_vyper():
    try:
        import yul_to_venom.cli.yul  # noqa: F401
    except Exception:
        return False
    return True


pytestmark = pytest.mark.skipif(
    not has_compatible_vyper(),
    reason="compatible Vyper Venom modules are not available",
)


def get_vyper_path():
    """Get the path to the Vyper repository, if a checkout is used."""
    vyper_path = os.environ.get("VYPER_PATH") or os.environ.get("VYPER_REPO")
    if vyper_path and os.path.isdir(vyper_path):
        return vyper_path

    local_path = REPO_ROOT / "vyper"
    if local_path.is_dir():
        return str(local_path)

    default_path = REPO_ROOT.parent / "vyper"
    if default_path.is_dir():
        return str(default_path)

    if find_spec("vyper") is not None:
        return None

    raise RuntimeError(
        "Vyper not found. Install vyper, set VYPER_PATH/VYPER_REPO, or clone vyper to ./vyper or ../vyper"
    )


def get_cli_env():
    """Get environment variables for CLI invocation."""
    env = os.environ.copy()
    vyper_path = get_vyper_path()
    if vyper_path is not None:
        env["PYTHONPATH"] = f"{vyper_path}:."
    return env


def run_yul2venom(*args, check=True, **kwargs):
    """Run the Yul-to-Venom CLI with given arguments."""
    cmd = [sys.executable, "-m", "yul_to_venom.cli.solvenom", *args]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=get_cli_env(),
        **kwargs,
    )
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, cmd, result.stdout, result.stderr
        )
    return result


def run_venom(ir: str):
    """Compile Venom IR with the Vyper venom CLI."""
    return subprocess.run(
        ["venom", "--stdin"],
        input=ir,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def simple_yul_file():
    """Create a simple Yul object in a temp file."""
    code = """
object "Simple" {
    code {
        mstore(0, 42)
        return(0, 32)
    }
}
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yul", delete=False) as f:
        f.write(code)
        f.flush()
        yield Path(f.name)
    os.unlink(f.name)


@pytest.fixture
def multi_object_yul_file():
    """Create a Yul file with multiple top-level objects."""
    code = """
object "First" {
    code {
        mstore(0, 1)
        return(0, 32)
    }
}

object "Second" {
    code {
        mstore(0, 2)
        return(0, 32)
    }
}
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yul", delete=False) as f:
        f.write(code)
        f.flush()
        yield Path(f.name)
    os.unlink(f.name)


def assert_venom_ir(output: str):
    assert "function" in output.lower()
    assert "__global" in output or "mstore" in output
    assert not output.strip().startswith("0x")


@pytest.mark.skipif(shutil.which("venom") is None, reason="venom CLI is not available")
class TestVenomCliCompatibility:
    """Test that emitted Venom IR can be consumed by Vyper's venom CLI."""

    def test_simple_output_compiles_with_venom(self, simple_yul_file):
        result = run_yul2venom(str(simple_yul_file))
        compiled = run_venom(result.stdout)

        assert compiled.returncode == 0, compiled.stderr
        assert compiled.stdout.strip().startswith("0x")

    def test_byte_builtin_lowers_to_compilable_venom(self):
        code = """
object "ByteBuiltin" {
    code {
        let word := calldataload(0)
        mstore(0, byte(1, word))
        return(0, 32)
    }
}
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yul", delete=False) as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            result = run_yul2venom(temp_path)
            compiled = run_venom(result.stdout)
        finally:
            os.unlink(temp_path)

        assert compiled.returncode == 0, compiled.stderr
        assert compiled.stdout.strip().startswith("0x")


class TestBasicTranslation:
    """Test basic Yul to Venom translation."""

    def test_translate_simple_yul(self, simple_yul_file):
        result = run_yul2venom(str(simple_yul_file))
        assert_venom_ir(result.stdout)

class TestOutputFormats:
    """Test output format flags."""

    def test_json_flag_outputs_json(self, simple_yul_file):
        result = run_yul2venom(str(simple_yul_file), "--json")

        data = json.loads(result.stdout)
        assert data["objectName"] == "Simple"
        assert data["sourcePath"] == str(simple_yul_file)
        assert_venom_ir(data["venomIR"])
        assert set(data) == {"objectName", "sourcePath", "venomIR"}


class TestObjectSelection:
    """Test --object flag for selecting specific Yul objects."""

    def test_select_specific_object(self, multi_object_yul_file):
        result1 = run_yul2venom(str(multi_object_yul_file), "--object", "First", "--json")
        data1 = json.loads(result1.stdout)
        assert data1["objectName"] == "First"

        result2 = run_yul2venom(str(multi_object_yul_file), "--object", "Second", "--json")
        data2 = json.loads(result2.stdout)
        assert data2["objectName"] == "Second"

    def test_contract_alias_selects_object(self, multi_object_yul_file):
        result = run_yul2venom(str(multi_object_yul_file), "--contract", "First", "--json")
        data = json.loads(result.stdout)
        assert data["objectName"] == "First"

    def test_multi_object_without_selector_fails(self, multi_object_yul_file):
        result = run_yul2venom(str(multi_object_yul_file), check=False)
        assert result.returncode != 0
        assert "multiple yul objects" in result.stderr.lower()

    def test_nonexistent_object_fails(self, multi_object_yul_file):
        result = run_yul2venom(
            str(multi_object_yul_file), "--object", "NonExistent", check=False
        )
        assert result.returncode != 0
        assert "not found" in result.stderr.lower()


class TestErrorHandling:
    """Test error handling for various failure cases."""

    def test_nonexistent_file(self):
        result = run_yul2venom("/nonexistent/path/to/file.yul", check=False)
        assert result.returncode != 0
        assert "not found" in result.stderr.lower() or "error" in result.stderr.lower()

    def test_invalid_yul_syntax(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yul", delete=False) as f:
            f.write("this is not valid yul code")
            f.flush()
            temp_path = f.name

        try:
            result = run_yul2venom(temp_path, check=False)
            assert result.returncode != 0
        finally:
            os.unlink(temp_path)


class TestCompileAllFlag:
    """Test --all flag for translating multiple objects."""

    def test_translate_all_objects(self, multi_object_yul_file):
        result = run_yul2venom(str(multi_object_yul_file), "--all")
        output = result.stdout

        assert "# === Object: First ===" in output
        assert "# === Object: Second ===" in output
        assert_venom_ir(output)

    def test_translate_all_json(self, multi_object_yul_file):
        result = run_yul2venom(str(multi_object_yul_file), "--all", "--json")
        data = json.loads(result.stdout)

        assert "objects" in data
        assert "First" in data["objects"]
        assert "Second" in data["objects"]
        assert_venom_ir(data["objects"]["First"]["venomIR"])


class TestOutputFile:
    """Test output to file."""

    def test_output_to_file(self, simple_yul_file):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".venom", delete=False) as f:
            output_path = f.name

        try:
            result = run_yul2venom(str(simple_yul_file), "-o", output_path)

            assert result.stdout.strip() == ""

            with open(output_path) as f:
                content = f.read().strip()
            assert_venom_ir(content)
        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)


class TestVerboseFlag:
    """Test verbose output."""

    def test_verbose_flag(self, simple_yul_file):
        result = run_yul2venom(str(simple_yul_file), "-v")

        assert_venom_ir(result.stdout)
        assert "Translated:" in result.stderr


class TestObjectAndAllConflict:
    """Test mutual exclusivity of --object and --all."""

    def test_object_and_all_conflict(self, multi_object_yul_file):
        result = run_yul2venom(
            str(multi_object_yul_file), "--object", "First", "--all", check=False
        )
        assert result.returncode != 0


class TestLibraryFlag:
    """Test library linking flags."""

    def test_library_flag_is_accepted_without_references(self, simple_yul_file):
        result = run_yul2venom(
            str(simple_yul_file),
            "--library",
            "Math=0x1234567890123456789012345678901234567890",
        )

        assert_venom_ir(result.stdout)

    def test_library_invalid_format(self, simple_yul_file):
        result = run_yul2venom(
            str(simple_yul_file), "--library", "InvalidFormat", check=False
        )
        assert result.returncode != 0
