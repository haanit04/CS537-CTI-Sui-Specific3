
import json
import argparse
import copy
import setup_collections as setup

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEMO_CONFIG = ROOT / "deployment.json"

BENCHMARK_ROOT = ROOT / "logs" / "benchmark"

ARCHITECTURES = [
    "direct_df",
    "direct_dof",
    "bag_df",
    "bag_dof",
    "table_df",
    "table_dof"
]

WORKLOADS = [10, 100, 500, 1000]


def prepare_round(module, n):

    print("\n" + "=" * 60)
    print(f"BENCHMARK SETUP: {module.upper()}")
    print(f"Target requests: {n}")
    print("=" * 60)

    # Each benchmark round has its own directory
    round_dir = BENCHMARK_ROOT / module / f"n_{n}"

    round_dir.mkdir(parents=True, exist_ok=True)

    config_file = round_dir / "deployment.json"

    setup_logs = round_dir / "setup"

    setup_logs.mkdir(parents=True, exist_ok=True)

    demo = json.loads(
        DEMO_CONFIG.read_text(encoding="utf-8-sig")
    )

    # Validate the original datasets
    for i in range(1, 4):

        data_file = ROOT / "data" / f"cti{i}.json"

        json.loads(
            data_file.read_text(encoding="utf-8-sig")
        )

    # Reuse an existing benchmark configuration
    # if this round was already started.
    if config_file.exists():

        benchmark_config = json.loads(
            config_file.read_text(encoding="utf-8-sig")
        )

        if benchmark_config["package_id"] != demo["package_id"]:
            raise RuntimeError("Package ID mismatch")

        print("Existing benchmark configuration loaded.")

    else:

        benchmark_config = copy.deepcopy(demo)

        # Clear demonstration collection and CTI IDs.
        # Keep package and manager capability IDs.
        for architecture in benchmark_config["architectures"].values():

            architecture["collection_id"] = ""
            architecture["cti_ids"] = []

        benchmark_config["benchmark"] = {
            "architecture": module,
            "target_requests": n,
            "access_pattern": "round_robin",
            "budget_mist": 2_000_000_000
        }

        config_file.write_text(
            json.dumps(benchmark_config, indent=4),
            encoding="utf-8"
        )

    # Redirect the tested setup module to
    # this independent benchmark round.
    setup.config = benchmark_config
    setup.CONFIG_FILE = config_file
    setup.LOG_DIR = setup_logs
    setup.PACKAGE = benchmark_config["package_id"]

    if setup.run_sui(["active-env"]) != "testnet":
        raise RuntimeError("Expected Sui Testnet")

    # Create collection, register producers,
    # publish CTIs and verify blockchain state.
    setup.setup_architecture(module)

    architecture = benchmark_config["architectures"][module]

    demo_collection = demo["architectures"][module]["collection_id"]

    if architecture["collection_id"] == demo_collection:
        raise RuntimeError("Benchmark reused demo collection")

    # Save benchmark metadata
    metadata = {
        "architecture": module,
        "target_requests": n,
        "collection_id": architecture["collection_id"],
        "cti_ids": architecture["cti_ids"],
        "setup_complete": True
    }

    (round_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=4),
        encoding="utf-8"
    )

    print("\nBENCHMARK COLLECTION READY")
    print("Architecture:", module)
    print("Target requests:", n)
    print("Collection ID:", architecture["collection_id"])
    print("CTI objects:", len(architecture["cti_ids"]))
    print("Configuration:", config_file)


def main():

    parser = argparse.ArgumentParser(
        description="Prepare independent CTI benchmark collections"
    )

    parser.add_argument(
        "--architecture",
        choices=ARCHITECTURES + ["all"],
        required=True
    )

    parser.add_argument(
        "--n",
        type=int,
        required=True
    )

    args = parser.parse_args()

    if args.n <= 0:
        raise RuntimeError("Request count must be positive")

    if args.architecture == "all":
        selected = ARCHITECTURES
    else:
        selected = [args.architecture]

    for module in selected:
        prepare_round(module, args.n)

    print("\nALL SELECTED BENCHMARK COLLECTIONS READY")


if __name__ == "__main__":
    main()
