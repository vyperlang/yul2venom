#!/bin/bash

echo "========================================"
echo "Yul-to-Venom Validation System Demo"
echo "========================================"
echo ""

# Test simple Yul translation
echo "1. Testing simple Yul translation..."
echo "----------------------------------------"
python3.11 test_simple.py
echo ""

# Show available Yul fixtures
echo "2. Available Yul fixtures:"
echo "----------------------------------------"
ls test_validation/fixtures/yul/*.yul 2>/dev/null | while read f; do
    echo "   - $(basename "$f")"
done
echo ""

# Run a minimal test with filter
echo "3. Running minimal validation test..."
echo "----------------------------------------"
echo "You can run validation tests with:"
echo "  ./run_tests.sh"

echo ""
echo "========================================"
echo "Demo complete!"
echo ""
echo "For more information, see:"
echo "  • test_validation/README.md"
echo "  • Run: python3.11 -m pytest test_solvenom.py"
echo "========================================"
