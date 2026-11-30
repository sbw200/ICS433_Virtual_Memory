"""Run with: python -m vmsim --help"""
import argparse
import json
from pathlib import Path
from .engine import simulate
from .traceio import read_trace, write_trace
from .workloads import preset, cyclic_workload, skewed_workload
from .analysis import WINDOW, FAULT_THRESHOLD
from .output import metadata, write_json, save_run, print_summary, trace_lines
from .experiments import compare, plot_pressure, plotting


def positive(value):
    try:
        n = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    if n <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return n


def probability(value):
    try:
        p = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a probability from 0 to 1") from error
    if not 0 <= p <= 1:
        raise argparse.ArgumentTypeError("must be a probability from 0 to 1")
    return p


def nonnegative(value):
    try:
        n = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a nonnegative integer") from error
    if n < 0:
        raise argparse.ArgumentTypeError("must be a nonnegative integer")
    return n


def threshold(value):
    try:
        t = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a number greater than 0 and at most 1") from error
    if not 0 < t <= 1:
        raise argparse.ArgumentTypeError("must be a number greater than 0 and at most 1")
    return t


def add_analysis_options(command):
    command.add_argument("--window", type=positive, default=WINDOW,
                         help=f"per-process working-set and fault-rate window (default {WINDOW})")
    command.add_argument("--threshold", type=threshold, default=FAULT_THRESHOLD,
                         help=f"window fault rate that triggers a warning (default {FAULT_THRESHOLD})")


def parser():
    root = argparse.ArgumentParser(description="Virtual memory and page replacement simulator")
    sub = root.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="simulate one policy and save all logs")
    run.add_argument("--trace", type=Path, required=True)
    run.add_argument("--frames", type=positive, required=True)
    run.add_argument("--policy", choices=["fifo", "lru", "clock"], required=True)
    run.add_argument("--out", type=Path, default=Path("results/run"))
    run.add_argument("--show-steps", action="store_true")
    run.add_argument("--plot", action="store_true", help="save working-set/fault-window chart")
    add_analysis_options(run)
    comp = sub.add_parser("compare", help="compare all three policies on one saved trace")
    comp.add_argument("--trace", type=Path, required=True)
    comp.add_argument("--frames", nargs="+", type=positive, default=[2, 3, 4, 8])
    comp.add_argument("--out", type=Path, default=Path("results/comparison"))
    add_analysis_options(comp)
    gen = sub.add_parser("generate", help="write reproducible trace and settings JSON")
    gen.add_argument("--workload", choices=["locality", "pressure", "phase", "anomaly", "skewed", "custom", "custom-skewed"], required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--seed", type=int, default=11)
    gen.add_argument("--write-probability", type=probability, default=.30)
    gen.add_argument("--counts", nargs="+", type=positive, help="custom: references per PID")
    gen.add_argument("--pages", nargs="+", type=positive,
                     help="custom: cyclic page count per PID; custom-skewed: hot page count per PID")
    gen.add_argument("--cold-pages", nargs="+", type=nonnegative, help="custom-skewed: cold page count per PID")
    gen.add_argument("--hot-probability", type=probability, default=.80,
                     help="custom-skewed: chance that a reference uses the hot set (default 0.80)")
    return root


def main(argv=None):
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "generate":
            if args.out.suffix.lower() != ".csv":
                raise ValueError("trace output must use .csv extension")
            if args.workload == "custom":
                if args.counts is None or args.pages is None:
                    raise ValueError("custom workload requires --counts and --pages")
                if args.cold_pages is not None:
                    raise ValueError("--cold-pages applies only to custom-skewed workloads")
                refs = cyclic_workload(args.counts, args.pages, args.seed, args.write_probability)
                settings = {"counts": args.counts, "pages": args.pages, "seed": args.seed,
                            "write_probability": args.write_probability,
                            "interleaving": "ascending-PID round robin"}
            elif args.workload == "custom-skewed":
                if args.counts is None or args.pages is None or args.cold_pages is None:
                    raise ValueError("custom-skewed workload requires --counts, --pages and --cold-pages")
                refs = skewed_workload(args.counts, args.pages, args.cold_pages,
                                       args.hot_probability, args.seed, args.write_probability)
                settings = {"counts": args.counts, "hot_pages": args.pages,
                            "cold_pages": args.cold_pages, "hot_probability": args.hot_probability,
                            "seed": args.seed, "write_probability": args.write_probability,
                            "interleaving": "ascending-PID round robin"}
            else:
                if args.counts is not None or args.pages is not None or args.cold_pages is not None:
                    raise ValueError("--counts, --pages and --cold-pages apply only to custom workloads")
                refs, settings = preset(args.workload, args.seed, args.write_probability)
            write_trace(args.out, refs)
            write_json(args.out.with_suffix(".json"), {"workload": args.workload, **settings})
            print(f"Saved {len(refs)} references to {args.out}")
            return 0
        refs = read_trace(args.trace)
        settings = metadata(args.trace, args.window, args.threshold)
        if args.command == "run":
            if args.plot:
                plotting()
            result = simulate(refs, args.frames, args.policy, args.window, args.threshold)
            save_run(result, args.out, settings)
            if args.plot:
                plot_pressure(result, args.out / "pressure.png")
            print_summary(result)
            if args.show_steps:
                print("\n".join(trace_lines(result)))
        else:
            rows = compare(refs, args.frames, args.out, settings, args.window, args.threshold)
            for row in rows:
                print(f"{row['policy']:5} F={row['frames']:3} faults={row['faults']:5} hits={row['hits']:5}")
            anomalies = json.loads((args.out / "fifo_anomalies.json").read_text())["increases"]
            print(f"FIFO fault-count increases: {len(anomalies)}")
            for item in anomalies:
                print(item)
        print(f"Output: {args.out}")
        return 0
    except (ValueError, OSError, UnicodeError) as error:
        root.error(str(error))


if __name__ == "__main__":
    main()
