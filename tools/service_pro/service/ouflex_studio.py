"""One-shot, local Studio bridge. Never expose this as a network service."""

import json
import sys
import uuid
from pathlib import Path

if __name__ == "__main__":
    # Studio launches the bundled Python with -I, so only add our own installation directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ouflex_compiler as compiler
import ouflex_model as model


def run(request):
    action = request["action"]
    graph = request["graph"]
    if action == "simulate":
        return compiler.simulate(graph, request.get("second", 0))
    _, _, values = compiler.validate(graph)
    result = dict(simulated=values)
    factory, ek1, output = (Path(request[key]) for key in ("factory", "ek1", "output"))
    if action == "compile":
        report = compiler.build(graph, factory, ek1, output)
        replay = {}
        if graph["schema"] == 2:
            # Show only what can be reconstructed from the finished files.
            cycle = compiler.verify_tree(model.read_files(output / "Device")[0],
                                         hashes=report["generated"]["hashes"])["cycle"]
            prefix = graph["name"] + "."
            replay["cycle"] = [{key.removeprefix(prefix): n for key, n in row.items()} for row in cycle]
        return dict(**result, count=report["generated"]["files"], **replay)
    model.require(graph["schema"] == 1, "internal clock graphs are offline only")
    model.require(action in ("preflight", "deploy") and request.get("bench") is True,
                  "confirm isolation and disconnected loads first")
    # Regenerate before each network operation. A hand-edited build folder cannot change the diagram.
    built, _ = compiler.generate(graph, model.read_files(factory)[0], model.read_files(ek1)[0])
    device = output / "Device"
    model.require(built == model.read_files(device)[0], "compile the diagram again")
    import ouflex_loader as loader

    host = request["host"]
    backup = output / ("backup-" + uuid.uuid4().hex)
    client = loader.LoaderClient(host)
    if action == "preflight":
        review, _, _ = loader.prepare(client, device, backup)
        maps = review["modbus"]
        return dict(**result, plan=review["plan"], sha=review["package"]["sha256"],
                    count=review["backup"]["files"], current=review["before"]["application_count"],
                    oldUnit=maps["unit_before"], newUnit=maps["unit_after"],
                    added=len(maps["added"]), removed=len(maps["removed"]))
    path = Path(request["plan"])
    model.require(path.parent == output and path.name.endswith(".plan.json"), "invalid review file")
    review = json.loads(path.read_text())
    model.require(review["before"]["host"] == host and request.get("confirmed") == review["package"]["sha256"]
                  and review["package"]["hashes"] == {**model.manifest(built),
                                                       loader.ETHERNET: review["backup"]["hashes"][loader.ETHERNET]},
                  "confirm this exact package and controller first")
    report = loader.deploy(client, device, backup, approved=review)
    (output / (backup.name + ".result.json")).write_text(json.dumps(report, indent=2))
    return dict(**result, ok=report["ok"], plan=report["plan"], message=report.get("message", ""))


if __name__ == "__main__":
    try:
        print(json.dumps(run(json.load(sys.stdin, object_pairs_hook=compiler.unique_keys))))
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        sys.exit(1)
