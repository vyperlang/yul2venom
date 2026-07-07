"""Constants for the test validation framework."""

from dataclasses import dataclass

# Display
SEPARATOR_WIDTH = 60
SEPARATOR = "=" * SEPARATOR_WIDTH

# Translation
YUL_OUTPUT_SUBDIR = "yul"

# Execution
DEFAULT_GAS_LIMIT = 1_000_000
DEFAULT_DEPLOYER_BALANCE = 10**18  # 1 ETH
STORAGE_SLOTS_TO_CHECK = 10

# Deployment gas limit (higher than default for complex deployments)
DEPLOYMENT_GAS_LIMIT = 5_000_000


@dataclass(frozen=True)
class Phase:
    """Compilation phase metadata for progress display."""
    step: int
    total: int
    description: str

    def __str__(self) -> str:
        return f"[{self.step}/{self.total}] {self.description}"


# Translation phases (for progress display)
PHASE_YUL_TO_VENOM = Phase(1, 1, "Translating Yul to Venom IR")
