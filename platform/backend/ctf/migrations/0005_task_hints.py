"""Hints move from one per stage to one per task.

Existing ``HintTaken`` rows were stage hints; a stage's hint is now the hint of its flag task,
so each row is pointed at that task.
"""

import django.db.models.deletion
from django.db import migrations, models


def point_hints_at_flag_tasks(apps, schema_editor):
    HintTaken = apps.get_model("ctf", "HintTaken")
    Task = apps.get_model("ctf", "Task")
    flag_tasks = dict(Task.objects.filter(kind="flag").values_list("stage_id", "id"))
    for taken in HintTaken.objects.all():
        task_id = flag_tasks.get(taken.stage_id)
        if task_id is None:
            taken.delete()
        else:
            taken.task_id = task_id
            taken.save(update_fields=["task"])


class Migration(migrations.Migration):

    dependencies = [
        ("ctf", "0004_lab_commits_advisories"),
    ]

    operations = [
        migrations.AddField(
            model_name="task",
            name="hint",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="hinttaken",
            name="task",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="hints_taken",
                to="ctf.task",
            ),
        ),
        migrations.RunPython(point_hints_at_flag_tasks, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="hinttaken", name="hint_unique"),
        migrations.AlterField(
            model_name="hinttaken",
            name="task",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="hints_taken",
                to="ctf.task",
            ),
        ),
        migrations.AddConstraint(
            model_name="hinttaken",
            constraint=models.UniqueConstraint(fields=("team", "task"), name="hint_unique_task"),
        ),
    ]
