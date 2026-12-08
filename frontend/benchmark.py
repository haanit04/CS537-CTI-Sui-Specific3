
import json
import csv
import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BENCHMARK_ROOT = ROOT / "logs" / "benchmark"
RESULTS_ROOT = ROOT / "results" / "benchmark"

RESULTS_ROOT.mkdir(parents=True, exist_ok=True)

ARCHITECTURES = [
    "direct_df",
    "direct_dof",
    "bag_df",
    "bag_dof",
    "table_df",
    "table_dof"
]

CLOCK = "0x6"
MIST_PER_SUI = 1_000_000_000
ROUND_BUDGET = 2_000_000_000

# Maximum budget for one transaction: 0.05 SUI
TRANSACTION_BUDGET = 50_000_000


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


def save_json(path, data):

    temp = path.with_suffix(".tmp")

    temp.write_text(
        json.dumps(data, indent=4),
        encoding="utf-8"
    )

    temp.replace(path)


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def activate_consumer(config):

    network = run_sui(["active-env"])

    if network != config["network"]:
        raise RuntimeError("Incorrect network")

    run_sui(["switch", "--address", "consumer"])

    active = run_sui(["active-address"])

    if active.lower() != config["consumer_address"].lower():
        raise RuntimeError("Incorrect consumer account")

    print("Network:", network)
    print("Consumer:", active)


def get_event(result, event_name):

    for event in result.get("events", []):

        if event["type"].endswith(
            f"::{event_name}"
        ):
            return event["parsedJson"]

    raise RuntimeError(
        f"Missing event: {event_name}"
    )


def extract_result(result, module, n, request_number, config):

    status = result["effects"]["status"]["status"]

    gas = result["effects"]["gasUsed"]

    computation = int(gas["computationCost"])
    storage = int(gas["storageCost"])
    rebate = int(gas["storageRebate"])

    net = computation + storage - rebate

    index = (request_number - 1) % 3

    row = {
        "Architecture": module,
        "TargetRequests": n,
        "RequestNumber": request_number,
        "CTINumber": index + 1,
        "Status": status,
        "ConsumerCount": "",
        "OldReputation": "",
        "NewReputation": "",
        "Timestamp": "",
        "ComputationMIST": computation,
        "StorageMIST": storage,
        "StorageRebateMIST": rebate,
        "NetStorageMIST": storage - rebate,
        "NetTotalMIST": net,
        "NetTotalSUI": net / MIST_PER_SUI,
        "Digest": result["digest"],
        "SuiScan": (
            "https://suiscan.xyz/testnet/tx/"
            + result["digest"]
        )
    }

    if status == "success":

        access = get_event(result, "CTIAccessed")
        reputation = get_event(
            result, "ReputationUpdated"
        )

        expected_cti = config["architectures"][module]["cti_ids"][index]

        expected_producer = config["producers"][
            f"producer{index + 1}"
        ]

        expected_count = (
            (request_number - 1) // 3
        ) + 1

        if access["cti_id"] != expected_cti:
            raise RuntimeError("Incorrect CTI accessed")

        if access["consumer"] != config["consumer_address"]:
            raise RuntimeError("Incorrect consumer")

        if reputation["producer"] != expected_producer:
            raise RuntimeError("Incorrect producer")

        if int(access["count"]) != expected_count:
            raise RuntimeError("Incorrect request count")

        if int(reputation["old_score"]) != expected_count - 1:
            raise RuntimeError("Incorrect old reputation")

        if int(reputation["new_score"]) != expected_count:
            raise RuntimeError("Incorrect new reputation")

        row["ConsumerCount"] = int(access["count"])
        row["OldReputation"] = int(reputation["old_score"])
        row["NewReputation"] = int(reputation["new_score"])
        row["Timestamp"] = access["timestamp"]

    return row


def write_csv(path, rows):

    if not rows:
        return

    with path.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys())
        )

        writer.writeheader()
        writer.writerows(rows)


def save_results(module, n, rows, status):

    csv_file = RESULTS_ROOT / (
        f"{module}_n{n}_transactions.csv"
    )

    write_csv(csv_file, rows)

    computation = sum(
        row["ComputationMIST"] for row in rows
    )

    storage = sum(
        row["StorageMIST"] for row in rows
    )

    rebate = sum(
        row["StorageRebateMIST"] for row in rows
    )

    net = computation + storage - rebate

    completed = sum(
        row["Status"] == "success"
        for row in rows
    )

    summary = {
        "Architecture": module,
        "TargetRequests": n,
        "CompletedRequests": completed,
        "FailedTransactions": len(rows) - completed,
        "Status": status,
        "ComputationMIST": computation,
        "StorageMIST": storage,
        "StorageRebateMIST": rebate,
        "NetStorageMIST": storage - rebate,
        "NetTotalMIST": net,
        "ComputationSUI": computation / MIST_PER_SUI,
        "StorageSUI": storage / MIST_PER_SUI,
        "StorageRebateSUI": rebate / MIST_PER_SUI,
        "NetStorageSUI": (
            (storage - rebate) / MIST_PER_SUI
        ),
        "NetTotalSUI": net / MIST_PER_SUI,
        "AverageCostSUI": (
            net / MIST_PER_SUI / completed
            if completed else 0
        ),
        "BudgetSUI": 2,
        "UnderBudget": net < ROUND_BUDGET,
        "BudgetUtilizationPercent": (
            net / ROUND_BUDGET * 100
        ),
        "FirstTransaction": (
            rows[0]["SuiScan"] if rows else ""
        ),
        "LastTransaction": (
            rows[-1]["SuiScan"] if rows else ""
        )
    }

    summary_file = RESULTS_ROOT / (
        f"{module}_n{n}_summary.json"
    )

    save_json(summary_file, summary)

    return summary


def benchmark(module, n):

    round_dir = (
        BENCHMARK_ROOT / module / f"n_{n}"
    )

    config_file = round_dir / "deployment.json"
    metadata_file = round_dir / "metadata.json"

    if not config_file.exists():
        raise RuntimeError(
            "Benchmark collection not prepared"
        )

    metadata = load_json(metadata_file)

    if not metadata["setup_complete"]:
        raise RuntimeError("Setup incomplete")

    config = load_json(config_file)

    if config["benchmark"]["architecture"] != module:
        raise RuntimeError("Architecture mismatch")

    if config["benchmark"]["target_requests"] != n:
        raise RuntimeError("Workload mismatch")

    architecture = config["architectures"][module]

    collection = architecture["collection_id"]
    cti_ids = architecture["cti_ids"]

    demo = load_json(ROOT / "deployment.json")

    if collection == demo["architectures"][module]["collection_id"]:
        raise RuntimeError(
            "Refusing to benchmark demo collection"
        )

    tx_dir = round_dir / "transactions"
    tx_dir.mkdir(parents=True, exist_ok=True)

    activate_consumer(config)

    rows = []
    spent = 0
    final_status = "completed"

    print("\n" + "=" * 60)
    print("BENCHMARK:", module.upper())
    print("Target requests:", n)
    print("Collection:", collection)
    print("Round budget: less than 2 SUI")
    print("=" * 60)

    for request_number in range(1, n + 1):

        log_file = tx_dir / (
            f"request_{request_number:06d}.json"
        )

        pending = tx_dir / (
            f"request_{request_number:06d}.pending"
        )

        if log_file.exists():

            result = load_json(log_file)

            if pending.exists():
                pending.unlink()

            print(
                f"Reusing saved request "
                f"{request_number}/{n}"
            )

        else:

            if pending.exists():
                raise RuntimeError(
                    f"Unresolved request {request_number}. "
                    "Inspect blockchain state before retrying."
                )

            remaining = ROUND_BUDGET - spent

            # Keep the round strictly below 2 SUI.
            gas_budget = min(
                TRANSACTION_BUDGET,
                remaining - 1
            )

            # Stop conservatively if there is not
            # enough budget for another transaction.
            if gas_budget < TRANSACTION_BUDGET:

                final_status = "budget_limited"

                print(
                    "Stopping before exceeding "
                    "the round budget."
                )

                break

            index = (request_number - 1) % 3

            pending.write_text(
                "Transaction submitted or pending",
                encoding="utf-8"
            )

            process = subprocess.run(
                [
                    "sui", "client", "call",
                    "--package", config["package_id"],
                    "--module", module,
                    "--function", "access_cti",
                    "--args",
                    collection,
                    cti_ids[index],
                    CLOCK,
                    "--gas-budget", str(gas_budget),
                    "--json"
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8"
            )

            if process.stderr:

                log_file.with_suffix(
                    ".stderr.txt"
                ).write_text(
                    process.stderr,
                    encoding="utf-8"
                )

            try:

                result = json.loads(process.stdout)

                if "effects" not in result:
                    raise ValueError(
                        "Transaction effects missing"
                    )

            except (ValueError, TypeError):

                log_file.with_suffix(
                    ".stdout.txt"
                ).write_text(
                    process.stdout,
                    encoding="utf-8"
                )

                raise RuntimeError(
                    "Transaction outcome uncertain. "
                    "Inspect saved output before retrying."
                )

            save_json(log_file, result)

            pending.unlink()

        row = extract_result(
            result,
            module,
            n,
            request_number,
            config
        )

        rows.append(row)

        spent += row["NetTotalMIST"]

        save_results(
            module,
            n,
            rows,
            "in_progress"
        )

        print(
            f"[{request_number}/{n}] "
            f"CTI {row['CTINumber']} | "
            f"{row['Status']} | "
            f"Reputation: {row['NewReputation']} | "
            f"Gas: {row['NetTotalSUI']:.9f} SUI | "
            f"Cumulative: "
            f"{spent / MIST_PER_SUI:.9f} SUI",
            flush=True
        )

        if row["Status"] != "success":

            final_status = "transaction_failed"

            print("Stopping after failed transaction.")

            break

        if spent >= ROUND_BUDGET:

            final_status = "budget_exceeded"

            break

    summary = save_results(
        module,
        n,
        rows,
        final_status
    )

    final_state = load_json(metadata_file)

    final_state["benchmark_summary"] = summary

    save_json(
        metadata_file,
        final_state
    )

    state = json.loads(
        run_sui([
            "object",
            collection,
            "--json"
        ])
    )

    save_json(
        round_dir / "after_access.json",
        state
    )

    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    print("Architecture:", module)
    print("Target requests:", n)

    print(
        "Completed requests:",
        summary["CompletedRequests"]
    )

    print("Status:", summary["Status"])

    print(
        f"Computation: "
        f"{summary['ComputationSUI']:.9f} SUI"
    )

    print(
        f"Storage: "
        f"{summary['StorageSUI']:.9f} SUI"
    )

    print(
        f"Storage rebate: "
        f"{summary['StorageRebateSUI']:.9f} SUI"
    )

    print(
        f"Net storage: "
        f"{summary['NetStorageSUI']:.9f} SUI"
    )

    print(
        f"Net total: "
        f"{summary['NetTotalSUI']:.9f} SUI"
    )

    print(
        f"Average cost per request: "
        f"{summary['AverageCostSUI']:.9f} SUI"
    )

    print(
        f"Budget utilization: "
        f"{summary['BudgetUtilizationPercent']:.2f}%"
    )

    print(
        "Under 2 SUI budget:",
        summary["UnderBudget"]
    )

    print("\nFINAL ON-CHAIN RANKING")

    for rank, cti_id in enumerate(
        state["content"]["ranked_ctis"],
        start=1
    ):

        index = cti_ids.index(cti_id)

        print(f"Rank {rank}: CTI {index + 1}")

    print("\nResults saved to:", RESULTS_ROOT)

    if final_status == "transaction_failed":
        raise RuntimeError(
            "Benchmark stopped after a failed transaction"
        )

    if final_status == "budget_exceeded":
        raise RuntimeError("Round budget exceeded")


def main():

    parser = argparse.ArgumentParser(
        description="CTI gas benchmarking"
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
        raise RuntimeError(
            "Request count must be positive"
        )

    if args.architecture == "all":
        selected = ARCHITECTURES
    else:
        selected = [args.architecture]

    for module in selected:

        benchmark(module, args.n)


if __name__ == "__main__":
    main()
