# splent_feature_files

The files of anything in the product. A thing that offers `files` has them, and its owner says who sees them, who changes them and which it takes.

## Giving files to a thing

```python
register_target(
    "submission",
    Submission,
    label=_l("Submission"),
    title=lambda s: s.title,
    url=lambda s: url_for("submissions.show", id=s.id),
    allows={"view": can_read, "edit": can_edit},
    offers={"files": lambda s: {"extensions": ["pdf"], "max_size": "5M", "max_files": 3}},
)
```

`view` is asked to read a file, and `edit` to add or remove one. The terms are optional. The product sets the most, and the owner may ask for less.

The page of the thing calls the slot `target.page`, where the panel with its files is drawn.

```jinja
{% for hook in get_template_hooks("target.page") %}{{ hook(submission) }}{% endfor %}
```

Neither feature imports the other. Without `files` in the product, the page has no panel.

## Everything of somebody

`/attachments` shows each person what they uploaded, wherever it is.

## Settings

| Setting | Default | Means |
|---------|---------|-------|
| `FILES_EXTENSIONS` | `["*"]` | The types taken |
| `FILES_MAX_SIZE` | `20M` | Largest file |
| `FILES_MAX_FILES` | `20` | Most files of a thing |
| `FILES_TRASH_DAYS` | `30` | Days in the trash |

## What it takes care of

- A file is kept only if its transaction is committed.
- Deleting the thing sends its files to the trash, and `splent feature:files sweep`, every night, deletes them for good after `FILES_TRASH_DAYS` days.
- PDF and images open in the browser. Anything else is downloaded.
- Every file has its SHA-256, and adding or removing one is recorded in the audit trail.
