"""Post-pilot diagnostic only. Do not choose a winning order on the holdout."""

import argparse
import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

from cases import development
from local import Local
from run import Engine, fingerprint


def presentation(prompt, choices, reverse_text, reverse_grammar):
    visible = [s for s in choices if "+" not in s]
    if reverse_text:
        old = "Pick: " + ", ".join(visible) + "."
        if prompt.count(old) != 1:
            raise ValueError("check the visible prompt")
        prompt = prompt.replace(old, "Pick: " + ", ".join(reversed(visible)) + ".")
    return prompt, (choices[::-1] if reverse_grammar else choices)


def main():
    parser = argparse.ArgumentParser()
    for arg in ("engine", "model", "server", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("supply a new output path")
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        engine = Engine(args.engine.resolve(), folder)
        stack.callback(engine.close)
        local = Local(args.server, args.model, stack.enter_context(tempfile.TemporaryFile()), 2)
        stack.callback(local.close)
        records = []
        for i, case in enumerate(development()):
            variants = ["standard", "text", "grammar", "both"]
            for mode in variants[i:] + variants[:i]:

                def infer(prompt, choices):
                    sent = presentation(
                        prompt, choices, mode in ("text", "both"), mode in ("grammar", "both")
                    )
                    return dict(local(*sent), presented=fingerprint(*sent))

                item = engine.trial("C", case.seed, case, 0, infer)
                decision = item["choices"][0]
                records.append(
                    dict(
                        name=item["name"],
                        variant=mode,
                        request=decision["presented"],
                        answer=decision["text"],
                        executed=item["executed"],
                        passed=item["passed"],
                        sha=item["sha"],
                    )
                )
        with args.out.open("x", encoding="utf8") as stream:
            json.dump(
                dict(model=local.digest, records=records), stream, ensure_ascii=False, indent=2
            )
            print(file=stream)


if __name__ == "__main__":
    main()
