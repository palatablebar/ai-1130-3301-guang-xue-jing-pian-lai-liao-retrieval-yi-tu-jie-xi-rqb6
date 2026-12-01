from argparse import ArgumentParser
from pathlib import Path
import json
import sys

from .documents import DocumentError, SCENARIOS, read_file, read_scenario, read_stream
from .receipt import verify
from .workflow import STAGES, WorkflowError, probe, run

ALLOCATION_CHOICES = ("urgent",)


def parser() -> ArgumentParser:
    root = ArgumentParser(description="光学镜片来料检索意图解析")
    commands = root.add_subparsers(dest="command", required=True)
    resolve = commands.add_parser("clarify-lens", help="执行并输出业务决策单")
    data = resolve.add_mutually_exclusive_group()
    data.add_argument("--case", choices=SCENARIOS, default="regular")
    data.add_argument("--input", help="JSON 路径，或 - 读取标准输入")
    resolve.add_argument("--stop-at", choices=STAGES)
    resolve.add_argument("--summary", action="store_true", help="只显示决策及核对指纹")
    allocate = commands.add_parser("allocate-orders", help="签发急单的库存分配")
    data = allocate.add_mutually_exclusive_group()
    data.add_argument("--case", choices=ALLOCATION_CHOICES, default="urgent")
    data.add_argument("--input", help="JSON 路径，或 - 读取标准输入")
    allocate.add_argument("--summary", action="store_true", help="只显示决策及核对指纹")
    stage = commands.add_parser("inspect", help="独立运行某个业务阶段")
    stage.add_argument("stage", choices=STAGES)
    stage.add_argument("--input", type=Path)
    review = commands.add_parser("verify", help="核对已有决策单及原始单据指纹")
    review.add_argument("receipt", type=Path)
    review.add_argument("--input", type=Path)
    return root


def _load(args) -> dict:
    if args.input == "-":
        return read_stream(sys.stdin)
    if args.input:
        return read_file(Path(args.input))
    return read_scenario(args.case)


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "clarify-lens":
            output = run(_load(args), stop_at=args.stop_at)
            if args.summary:
                output = {key: output[key] for key in ("completed", "result", "receipt_sha256")}
        elif args.command == "allocate-orders":
            output = run(_load(args))
            if args.summary:
                output = {key: output[key] for key in ("completed", "result", "receipt_sha256")}
        elif args.command == "inspect":
            values = read_file(args.input) if args.input else None
            output = probe(args.stage, values)
        else:
            output = verify(read_file(args.receipt), read_file(args.input) if args.input else None)
    except (ValueError, TypeError, KeyError) as error:
        details = error.as_dict() if isinstance(error, WorkflowError) else str(error)
        print(json.dumps({"error": details}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if args.command != "verify" or output["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
