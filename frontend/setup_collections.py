
import json
import subprocess
import sys
from pathlib import Path

# Project directories
ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "deployment.json"
LOG_DIR = ROOT / "logs" / "automated_setup"

LOG_DIR.mkdir(parents=True, exist_ok=True)

# Load existing deployment
config = json.loads(
    CONFIG_FILE.read_text(encoding="utf-8-sig")
)

PACKAGE = config["package_id"]
CLOCK = "0x6"

# Direct DF is already initialized
ARCHITECTURES = [
    "direct_dof",
    "bag_df",
    "bag_dof",
    "table_df",
    "table_dof"
]


def save_config():
    """Save blockchain IDs permanently."""
    temp = CONFIG_FILE.with_suffix(".tmp")

    temp.write_text(
        json.dumps(config, indent=4),
        encoding="utf-8"
    )

    temp.replace(CONFIG_FILE)


def run_sui(args):
    """Run a Sui CLI command."""
    result = subprocess.run(
        ["sui", "client"] + args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8"
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stdout + "\n" + result.stderr
        )

    return result.stdout.strip()


def switch_account(alias, expected_address):
    """Switch the active wallet and verify it."""
    run_sui(["switch", "--address", alias])

    active = run_sui(["active-address"])

    if active.lower() != expected_address.lower():
        raise RuntimeError("Incorrect active account")

    print(f"Active account: {alias}")


def execute_transaction(module, function, args, name):
    """Execute and save a transaction without
    repeating previously successful operations."""

    log_file = LOG_DIR / f"{name}.json"
    pending = LOG_DIR / f"{name}.pending"

    if log_file.exists():
        result = json.loads(
            log_file.read_text(encoding="utf-8-sig")
        )

        if result["effects"]["status"]["status"] == "success":
            print(f"Already completed: {name}")

            if pending.exists():
                pending.unlink()

            return result

        raise RuntimeError(f"Inspect failed log: {log_file}")

    if pending.exists():
        raise RuntimeError(
            f"Unresolved transaction: {name}. "
            "Verify blockchain state before retrying."
        )

    pending.write_text(
        "Transaction started",
        encoding="utf-8"
    )

    output = run_sui([
        "call",
        "--package", PACKAGE,
        "--module", module,
        "--function", function,
        "--args", *args,
        "--json"
    ])

    log_file.write_text(output, encoding="utf-8")

    result = json.loads(output)

    status = result["effects"]["status"]["status"]

    if status != "success":
        raise RuntimeError(
            f"Transaction failed: {name}"
        )

    pending.unlink()

    print(f"SUCCESS: {name}")
    print(f"Digest: {result['digest']}")

    return result


def create_collection(module):
    """Create the shared CTI collection."""

    architecture = config["architectures"][module]

    if architecture["collection_id"]:
        return architecture["collection_id"]

    result = execute_transaction(
        module,
        "create_cti_collection",
        [architecture["manager_cap_id"]],
        f"{module}_collection"
    )

    for obj in result["objectChanges"]:
        if (
            obj["type"] == "created"
            and obj.get("objectType", "").endswith(
                f"::{module}::CTICollection"
            )
        ):
            collection_id = obj["objectId"]

            architecture["collection_id"] = collection_id

            save_config()

            print(f"Collection ID: {collection_id}")

            return collection_id

    raise RuntimeError("Collection ID not found")


def register_producers(module, collection):
    """Register the three authentic producers."""

    for i in range(1, 4):
        alias = f"producer{i}"

        address = config["producers"][alias]

        execute_transaction(
            module,
            "enter_producer",
            [collection, address],
            f"{module}_register_p{i}"
        )


def publish_ctis(module, collection):
    """Publish the three CTI datasets."""

    architecture = config["architectures"][module]

    for i in range(1, 4):

        alias = f"producer{i}"

        switch_account(
            alias,
            config["producers"][alias]
        )

        data_file = ROOT / "data" / f"cti{i}.json"

        # Read original UTF-8 JSON data
        content = data_file.read_bytes().decode("utf-8-sig")

        # Validate JSON
        json.loads(content)

        # Convert content into vector<u8>
        byte_vector = json.dumps(
            list(content.encode("utf-8")),
            separators=(",", ":")
        )

        result = execute_transaction(
            module,
            "create_cti",
            [
                collection,
                byte_vector,
                str(i),
                CLOCK
            ],
            f"{module}_cti{i}"
        )

        cti_id = None

        for event in result.get("events", []):
            if event["type"].endswith(
                f"::{module}::CTICreated"
            ):
                cti_id = event["parsedJson"]["cti_id"]
                break

        if not cti_id:
            raise RuntimeError("CTI ID not found")

        ids = architecture["cti_ids"]

        if len(ids) == i - 1:
            ids.append(cti_id)
        elif len(ids) >= i and ids[i - 1] == cti_id:
            pass
        else:
            raise RuntimeError("Saved CTI IDs do not match")

        save_config()

        print(f"CTI {i} ID: {cti_id}")


def verify_collection(module, collection):
    """Check the populated blockchain collection."""

    result = json.loads(
        run_sui(["object", collection, "--json"])
    )

    content = result["content"]

    producers = content["producers"]
    ranked_ctis = content["ranked_ctis"]

    expected_producers = [
        config["producers"][f"producer{i}"]
        for i in range(1, 4)
    ]

    expected_ctis = config["architectures"][module]["cti_ids"]

    if producers != expected_producers:
        raise RuntimeError("Producer verification failed")

    if sorted(ranked_ctis) != sorted(expected_ctis):
        raise RuntimeError("CTI verification failed")

    if len(ranked_ctis) != 3:
        raise RuntimeError("Incorrect CTI count")

    if int(content["reputation"]["size"]) != 3:
        raise RuntimeError("Incorrect reputation table size")

    snapshot = LOG_DIR / f"{module}_final_state.json"

    snapshot.write_text(
        json.dumps(result, indent=4),
        encoding="utf-8"
    )

    print(f"Verified: {module}")
    print(f"Registered producers: {len(producers)}")
    print(f"Published CTIs: {len(ranked_ctis)}")


def setup_architecture(module):

    print("\n" + "=" * 50)
    print(f"SETTING UP: {module.upper()}")
    print("=" * 50)

    switch_account(
        "manager",
        config["manager_address"]
    )

    collection = create_collection(module)

    register_producers(module, collection)

    publish_ctis(module, collection)

    verify_collection(module, collection)

    print(f"{module.upper()} SETUP COMPLETE")


def main():

    network = run_sui(["active-env"])

    if network != config["network"]:
        raise RuntimeError("Incorrect Sui network")

    print(f"Network: {network}")
    print(f"Package: {PACKAGE}")

    selected = ARCHITECTURES

    if len(sys.argv) > 1:
        module = sys.argv[1]

        if module not in ARCHITECTURES:
            raise RuntimeError("Invalid architecture")

        selected = [module]

    for module in selected:
        setup_architecture(module)

    print("\nALL SELECTED ARCHITECTURES INITIALIZED")


if __name__ == "__main__":
    main()
