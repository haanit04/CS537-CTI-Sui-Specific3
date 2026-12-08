
import json
import base64
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "deployment.json"

LOG_DIR = ROOT / "logs" / "frontend"
LOG_DIR.mkdir(parents=True, exist_ok=True)

config = json.loads(
    CONFIG_FILE.read_text(encoding="utf-8-sig")
)

PACKAGE = config["package_id"]
CLOCK = "0x6"

ARCHITECTURES = [
    "direct_df",
    "direct_dof",
    "bag_df",
    "bag_dof",
    "table_df",
    "table_dof"
]

NAMES = [
    "Malicious IP Indicator",
    "Malware",
    "Relationship"
]


def run_sui(args):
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


def activate_consumer():

    network = run_sui(["active-env"])

    if network != config["network"]:
        raise RuntimeError("Incorrect network")

    run_sui(["switch", "--address", "consumer"])

    active = run_sui(["active-address"])

    if active.lower() != config["consumer_address"].lower():
        raise RuntimeError("Incorrect consumer address")

    print(f"Network: {network}")
    print(f"Consumer: {active}")


def get_collection(module):

    collection = config["architectures"][module]["collection_id"]

    return json.loads(
        run_sui(["object", collection, "--json"])
    )


def show_rankings(module):

    result = get_collection(module)

    ranked = result["content"]["ranked_ctis"]

    ids = config["architectures"][module]["cti_ids"]

    print("\nCURRENT ON-CHAIN RANKING")
    print("-" * 50)

    for rank, cti_id in enumerate(ranked, start=1):

        index = ids.index(cti_id)

        print(
            f"Rank {rank}: CTI {index + 1} "
            f"- {NAMES[index]} "
            f"(Producer {index + 1})"
        )

    print("-" * 50)


def show_collection(module):

    result = get_collection(module)

    content = result["content"]

    print("\nCOLLECTION INFORMATION")
    print("-" * 50)

    print("Architecture:", module)
    print("Collection ID:", result["objectId"])
    print("Registered producers:", len(content["producers"]))
    print("Published CTIs:", len(content["ranked_ctis"]))
    print("Reputation entries:", content["reputation"]["size"])

    show_rankings(module)


def access_cti(module, index):

    architecture = config["architectures"][module]

    collection = architecture["collection_id"]

    cti_id = architecture["cti_ids"][index]

    print(f"\nAccessing CTI {index + 1}...")

    output = run_sui([
        "call",
        "--package", PACKAGE,
        "--module", module,
        "--function", "access_cti",
        "--args", collection, cti_id, CLOCK,
        "--json"
    ])

    result = json.loads(output)

    digest = result["digest"]

    log_file = LOG_DIR / f"{module}_{digest}.json"

    log_file.write_text(
        json.dumps(result, indent=4),
        encoding="utf-8"
    )

    if result["effects"]["status"]["status"] != "success":
        print("Transaction failed.")
        print(result["effects"]["status"])
        return

    print("\nTRANSACTION SUCCESSFUL")
    print("Digest:", digest)

    for event in result.get("events", []):

        event_type = event["type"]
        data = event["parsedJson"]

        if event_type.endswith("::CTIAccessed"):

            raw_content = data["content"]

            if isinstance(raw_content, str):
                decoded = base64.b64decode(raw_content).decode("utf-8")
            else:
                decoded = bytes(raw_content).decode("utf-8")

            print("\nRETRIEVED CTI CONTENT")
            print("-" * 50)

            print(
                json.dumps(
                    json.loads(decoded),
                    indent=4
                )
            )

            print("\nConsumer request count:", data["count"])

            timestamp = datetime.fromtimestamp(
                int(data["timestamp"]) / 1000,
                tz=timezone.utc
            )

            print("Request timestamp:", timestamp.isoformat())

        elif event_type.endswith("::ReputationUpdated"):

            print("\nREPUTATION UPDATE")
            print("-" * 50)

            print("Producer:", data["producer"])
            print("Previous score:", data["old_score"])
            print("Updated score:", data["new_score"])

    gas = result["effects"]["gasUsed"]

    computation = int(gas["computationCost"])
    storage = int(gas["storageCost"])
    rebate = int(gas["storageRebate"])

    total = computation + storage - rebate

    print("\nTRANSACTION GAS COST")
    print("-" * 50)

    print(f"Computation: {computation / 1e9:.9f} SUI")
    print(f"Storage:     {storage / 1e9:.9f} SUI")
    print(f"Rebate:      {rebate / 1e9:.9f} SUI")
    print(f"Net total:   {total / 1e9:.9f} SUI")

    print(
        "\nSuiScan:",
        f"https://suiscan.xyz/testnet/tx/{digest}"
    )

    show_rankings(module)


def architecture_menu(module):

    while True:

        print("\n" + "=" * 50)
        print(f"ARCHITECTURE: {module.upper()}")
        print("=" * 50)

        print("1. View collection information")
        print("2. View ranked CTI list")
        print("3. Access CTI 1")
        print("4. Access CTI 2")
        print("5. Access CTI 3")
        print("0. Return to architecture menu")

        choice = input("\nEnter choice: ").strip()

        try:

            if choice == "1":
                show_collection(module)

            elif choice == "2":
                show_rankings(module)

            elif choice in ["3", "4", "5"]:
                access_cti(module, int(choice) - 3)

            elif choice == "0":
                return

            else:
                print("Invalid choice.")

        except Exception as error:

            print("\nERROR:", error)
            print("Verify transaction state before retrying.")
            return


def main():

    print("=" * 50)
    print("CS 537 - CTI SHARING PLATFORM")
    print("Specific 3: Dynamic Producer Reputation")
    print("=" * 50)

    activate_consumer()

    while True:

        print("\nSELECT STORAGE ARCHITECTURE")
        print("-" * 50)

        for i, module in enumerate(ARCHITECTURES, start=1):
            print(f"{i}. {module.upper()}")

        print("0. Exit")

        choice = input("\nEnter choice: ").strip()

        if choice == "0":
            print("Application closed.")
            break

        if choice.isdigit() and 1 <= int(choice) <= 6:

            module = ARCHITECTURES[int(choice) - 1]

            architecture_menu(module)

        else:
            print("Invalid choice.")


if __name__ == "__main__":
    main()
