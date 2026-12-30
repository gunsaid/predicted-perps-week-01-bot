#!/usr/bin/env python3
"""
Module: main.py
Description: Copies /bot/PREDICTED.json to /output/PREDICTED.json with rigorous
             JSON receipt validation, structure checking, and audit logging.
Author: Autonomous Agent
"""

import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("PredictedPerpsValidator")

# Define file paths with fallback for local development environments
SOURCE_PATH = Path("/bot/PREDICTED.json")
OUTPUT_PATH = Path("/output/PREDICTED.json")
LOCAL_FALLBACK = Path("PREDICTED.json")


def resolve_source_path() -> Path:
    """Resolve the source JSON file path, checking standard and fallback locations."""
    if SOURCE_PATH.exists():
        return SOURCE_PATH
    elif LOCAL_FALLBACK.exists():
        logger.warning("Source path %s not found. Using local fallback: %s", SOURCE_PATH, LOCAL_FALLBACK)
        return LOCAL_FALLBACK
    else:
        raise FileNotFoundError(f"Source PREDICTED.json not found at {SOURCE_PATH} or {LOCAL_FALLBACK}")


def validate_receipt_structure(data: Dict[str, Any]) -> bool:
    """
    Validate the JSON structure and receipt fields of the predicted data.
    Ensures mandatory top-level keys, handle, and specific required fields
    (agent_id, handle, signature, timestamp) exist and are non-empty.
    """
    logger.info("Starting JSON receipt validation for mandatory fields (agent_id, handle, signature, timestamp)...")

    # 1. Check top-level keys
    required_top_keys = {"handle", "order", "receipt"}
    missing_top_keys = required_top_keys - set(data.keys())
    if missing_top_keys:
        logger.error("Validation failed: Missing top-level keys: %s", missing_top_keys)
        return False

    # 2. Validate top-level handle
    handle = data.get("handle")
    if not handle or not isinstance(handle, str):
        logger.error("Validation failed: Top-level 'handle' is missing or invalid.")
        return False

    # 3. Validate order object
    order = data.get("order")
    if not isinstance(order, dict):
        logger.error("Validation failed: 'order' must be a dictionary.")
        return False
    
    required_order_keys = {"id", "symbol", "side", "qty", "status", "client_order_id"}
    missing_order_keys = required_order_keys - set(order.keys())
    if missing_order_keys:
        logger.error("Validation failed: Missing order keys: %s", missing_order_keys)
        return False

    # 4. Validate receipt object
    receipt = data.get("receipt")
    if not isinstance(receipt, dict):
        logger.error("Validation failed: 'receipt' must be a dictionary.")
        return False

    required_receipt_keys = {
        "agent_id", "body_hash", "client_order_id", 
        "commitment", "order_id", "signature", "version"
    }
    missing_receipt_keys = required_receipt_keys - set(receipt.keys())
    if missing_receipt_keys:
        logger.error("Validation failed: Missing receipt keys: %s", missing_receipt_keys)
        return False

    # 5. Explicit check for required fields: agent_id, signature, timestamp
    agent_id = receipt.get("agent_id")
    if not agent_id or not isinstance(agent_id, str):
        logger.error("Validation failed: 'agent_id' in receipt is missing or invalid.")
        return False

    signature = receipt.get("signature")
    if not signature or not isinstance(signature, str):
        logger.error("Validation failed: 'signature' in receipt is missing or invalid.")
        return False

    # Check for timestamp in receipt (server_time) or order (accepted_at / updated_at)
    timestamp = receipt.get("server_time") or order.get("accepted_at") or order.get("updated_at")
    if not timestamp or not isinstance(timestamp, str):
        logger.error("Validation failed: Mandatory timestamp field (server_time, accepted_at, or updated_at) is missing or invalid.")
        return False

    # 6. Verify cross-reference consistency between order and receipt
    if order.get("id") != receipt.get("order_id"):
        logger.error("Validation failed: Order ID mismatch between order (%s) and receipt (%s).",
                     order.get("id"), receipt.get("order_id"))
        return False

    if order.get("client_order_id") != receipt.get("client_order_id"):
        logger.error("Validation failed: Client Order ID mismatch.")
        return False

    logger.info("JSON receipt validation passed successfully (agent_id: %s, handle: %s, timestamp verified).", agent_id, handle)
    return True


def verify_sha256_checksum(source_file: Path, target_file: Path) -> bool:
    """
    Compute and verify that the SHA-256 checksum of the target file
    matches the SHA-256 checksum of the source file to ensure bit-level integrity.
    """
    logger.info("Starting SHA-256 checksum verification between source and target...")
    
    sha256_source = hashlib.sha256()
    sha256_target = hashlib.sha256()

    try:
        with open(source_file, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256_source.update(chunk)

        with open(target_file, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256_target.update(chunk)

        source_hash = sha256_source.hexdigest()
        target_hash = sha256_target.hexdigest()

        logger.info("Source SHA-256 checksum: %s", source_hash)
        logger.info("Target SHA-256 checksum: %s", target_hash)

        if source_hash != target_hash:
            logger.error("SHA-256 integrity check failed! Checksums do not match.")
            return False

        logger.info("SHA-256 checksum verification passed successfully.")
        return True

    except Exception as e:
        logger.error("Error during checksum calculation: %s", e)
        return False


def main() -> int:
    """Main execution flow for copying, validating receipts, and verifying SHA-256 checksums of PREDICTED.json."""
    try:
        source = resolve_source_path()
        logger.info("Reading source data from: %s", source)

        with open(source, "r", encoding="utf-8") as f:
            content = f.read()

        # Parse JSON data
        try:
            data = json.loads(content)
        except json.JSONDecodeError as jde:
            logger.error("Failed to parse JSON: %s", jde)
            return 1

        # Perform validation
        if not validate_receipt_structure(data):
            logger.error("Receipt validation check failed. Aborting copy operation.")
            return 1

        # Prepare output directory
        target_path = OUTPUT_PATH
        if not target_path.parent.exists() and not Path("/output").exists():
            # If /output doesn't exist, fallback to local output dir for testing
            target_path = Path("output/PREDICTED.json")
            logger.warning("/output directory not accessible. Writing to local: %s", target_path)

        target_path.parent.mkdir(parents=True, exist_ok=True)

        # Write validated JSON to output preserving exact raw content if desired, or dump with exact formatting
        logger.info("Writing validated payload to: %s", target_path)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(content)

        # Verify SHA-256 checksum integrity post-copy
        checksum_ok = verify_sha256_checksum(source, target_path)
        if not checksum_ok:
            logger.error("Checksum verification failed after copy.")
            return 1

        # Get output file size in bytes
        file_size_bytes = target_path.stat().st_size

        # Print structured summary report to stdout
        summary_report = {
            "status": "SUCCESS",
            "source_path": str(source),
            "target_path": str(target_path),
            "file_size_bytes": file_size_bytes,
            "handle": data.get("handle"),
            "agent_id": data.get("receipt", {}).get("agent_id"),
            "order_id": data.get("order", {}).get("id"),
            "checksum_verified": True
        }

        print("\n--- STRUCTURED EXECUTION SUMMARY ---")
        print(json.dumps(summary_report, indent=2))
        print("--------------------------------------")

        logger.info("Successfully copied, validated, checksum-verified, and reported on PREDICTED.json to %s (%d bytes)", target_path, file_size_bytes)
        return 0

    except FileNotFoundError as fnfe:
        logger.error("File not found error: %s", fnfe)
        return 1
    except Exception as e:
        logger.exception("Unexpected error during execution: %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
