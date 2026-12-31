from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Note",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name="ID")),
                ("owner", models.CharField(max_length=50)),
                ("title", models.CharField(max_length=120)),
                ("body", models.TextField()),
            ],
            options={"ordering": ["id"]},
        ),
    ]
