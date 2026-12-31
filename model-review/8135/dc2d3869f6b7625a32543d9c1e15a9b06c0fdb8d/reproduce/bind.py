import sys, json
from pathlib import Path

sys.path.insert(0, "tools/assets")
import mesh_bindings

base = "679febcc9c1ba957596cd57cc4c029d57d885087"
entities = """cityblock3_entity westerngfx_house_1_2 building_landmark_UScongress building_landmark_UScongress_destroyed skyscraper1_entity skyscraper1_small_entity skyscraper2_entity skyscraper2_large_entity skyscraper3_entity skyscraper3_small_entity""".split()


def run(folder, revision):
    out = Path(folder)
    out.mkdir(exist_ok=True, parents=True)
    resolver = mesh_bindings.BindingResolver(".", revision=revision)
    for entity in entities[:10]:
        data = resolver.entity_report(entity)
        (out / (entity + ".json")).write_text(json.dumps(data, indent=2))
        print(
            entity,
            data["complete"],
            data["motion"],
            data["effective_mip_bytes"],
            data["issues"][:2],
            [(i["mesh"]["path"], i["clips"]) for i in data["variants"]],
            flush=True,
        )


if __name__ == "__main__":
    run(sys.argv[1], base if len(sys.argv) > 2 else None)
