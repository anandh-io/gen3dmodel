"""Ordered task planning with explicit confirmation before replacing outputs."""
TASK_ORDER = ("body", "gtv", "bone", "tissues", "air")


def bone_outputs(tissue_names):
    # Keep the confirmation and actual replacement lists in sync.
    return set(tissue_names) - {"Brain", "Brainstem", "SpinalCord", "Lung", "Thyroid", "Oesophagus"}


def plan_tasks(selected, existing_names, tissue_names, confirm):
    selected = set(selected)
    if not selected or selected - set(TASK_ORDER):
        raise ValueError("Select at least one valid task.")
    if not ({"Body", "BodyShell"} & set(existing_names)) and "body" not in selected and selected - {"gtv", "bone"}:
        raise ValueError("Tissues and Air require Body geometry. Include Body, or select only GTV and/or Bone.")
    outputs = {"body": {"Body", "BodyShell", "Support"}, "gtv": {"GTV"},
               "bone": bone_outputs(tissue_names),
               "tissues": set(tissue_names), "air": {"Air", "Trachea"}}
    run, skipped = [], []
    for task in TASK_ORDER:
        if task not in selected:
            continue
        existing = outputs[task] & set(existing_names)
        if existing and not confirm(task, sorted(existing)):
            skipped.append(task)
        else:
            run.append(task)
    return run, skipped
