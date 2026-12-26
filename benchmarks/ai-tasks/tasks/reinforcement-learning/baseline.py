"""Earliest due date: the dispatch rule that always runs the waiting job due soonest."""

NAME = "earliest-due-date"


def make(dev_items, ctx):
    def predict(item, observation):
        due = {j["id"]: j["due"] for j in item.input["jobs"]}
        return {"job": min(observation["remaining"], key=lambda j: (due[j], j))}

    return predict
