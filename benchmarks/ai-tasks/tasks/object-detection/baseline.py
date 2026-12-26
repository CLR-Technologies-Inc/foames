"""Dev mean boxes: one box per class at that class's mean dev position and size, scored by how
often the class appears in a dev image."""

NAME = "dev-mean-boxes"


def make(dev_items, ctx):
    boxes = {}
    for it in dev_items:
        for o in it.reference["objects"]:
            boxes.setdefault(o["label"], []).append(o["box"])
    dets = []
    for label, bs in sorted(boxes.items()):
        mean_box = [sum(b[i] for b in bs) / len(bs) for i in range(4)]
        dets.append({"label": label, "box": mean_box, "score": len(bs) / len(dev_items)})
    return lambda item, out_dir: {"detections": [d for d in dets if d["label"] in item.input["labels"]]}
