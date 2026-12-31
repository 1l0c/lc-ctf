"""Fill in the answer of tasks solved before answers were stored.

A question gets its first accepted answer (the canonical one); a flag gets the team's own
flag. Questions checked by a pattern have no single answer and stay empty.
"""

from django.db import migrations


def backfill(apps, schema_editor):
    from ctf.services import flags

    Completion = apps.get_model("ctf", "Completion")
    rows = Completion.objects.filter(answer="").select_related("task__stage__lab")
    for completion in rows:
        task = completion.task
        if task.kind == "question" and task.answer_type != "regex" and task.accepted_answers:
            completion.answer = str(task.accepted_answers[0])[:200]
        elif task.kind == "flag":
            try:
                completion.answer = flags.derive_flag(completion.team_id, task.stage.lab.slug, task.stage.key)
            except Exception:  # noqa: BLE001 - no flag secret configured: leave it empty
                continue
        else:
            continue
        completion.save(update_fields=["answer"])


class Migration(migrations.Migration):

    dependencies = [
        ("ctf", "0006_completion_answer"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
