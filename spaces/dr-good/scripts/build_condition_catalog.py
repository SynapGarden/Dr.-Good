"""Rebuild the public condition vocabulary from NLM MeSH 2027 descriptors."""

import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SOURCE = "https://nlmpubs.nlm.nih.gov/projects/mesh/MESH_FILES/xmlmesh/desc2027.xml"
OUTPUT = Path(__file__).resolve().parents[1] / "drgood" / "mesh_conditions_2027.txt"


def main() -> None:
    names = set()
    with urllib.request.urlopen(SOURCE, timeout=60) as xml:
        records = ET.iterparse(xml, events=("start", "end"))
        _, root = next(records)
        for event, record in records:
            if event != "end" or record.tag != "DescriptorRecord":
                continue
            trees = (node.text or "" for node in record.findall("TreeNumberList/TreeNumber"))
            if any(tree.startswith("C") and tree.count(".") >= 2 for tree in trees):
                name = record.findtext("DescriptorName/String", "").strip()
                if name:
                    names.add(name)
            root.clear()
    OUTPUT.write_text("\n".join(sorted(names, key=str.casefold)) + "\n", encoding="utf-8")
    print(f"Wrote {len(names)} MeSH condition names.")


if __name__ == "__main__":
    main()
