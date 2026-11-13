"""Ordered task planning with explicit confirmation before replacing outputs."""
from .config import FAT_LABEL_NAME

TASK_ORDER = ("body", "gtv", "bone", "tissues", "air", "fat")


def plan_tasks(selected, existing_names, tissue_names, confirm):
    selected = set(selected)
    if not selected or selected - set(TASK_ORDER):
        raise ValueError("Select at least one valid task.")
    if "Body" not in existing_names and "body" not in selected and selected - {"gtv", "bone"}:
        raise ValueError("Tissues, Air and Other require Body geometry. Include Body, or select only GTV and/or Bone.")
    outputs = {"body": {"Body"}, "gtv": {"GTV"}, "bone": {"Bone"}, "tissues": set(tissue_names),
               "air": {"Air"}, "fat": {FAT_LABEL_NAME}}
    run, skipped = [], []
    for task in TASK_ORDER:
        if task not in selected:
            continue
        existing = outputs[task] & set(existing_names)
        if task == "fat" and existing and any(name != "fat" for name in run):
            # Selected residual Other depends on every preceding selected task.
            # It cannot be reused after those outputs change.
            run.append(task)
            continue
        if existing and not confirm(task, sorted(existing)):
            skipped.append(task)
        else:
            run.append(task)
    return run, skipped
