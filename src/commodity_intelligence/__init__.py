"""Commodity Trading Intelligence Engine: semantic quality gates and runtime agent governance."""


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(prog="commodity-intelligence")
    parser.add_argument("command", choices=["demo", "benchmark", "judge", "ui"], nargs="?", default="demo")
    parser.add_argument("--port", type=int, default=8765, help="UI port")
    args = parser.parse_args()
    if args.command == "demo":
        from .demo import main as run
        run()
    elif args.command == "benchmark":
        from .evaluation.governance_benchmark import main as run
        run()
    elif args.command == "judge":
        from .evaluation.judge_experiment import main as run
        run()
    else:
        from .ui.app import serve
        serve(args.port)
