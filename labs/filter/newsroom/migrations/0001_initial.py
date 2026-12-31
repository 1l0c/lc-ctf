from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Briefing',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text', models.CharField(max_length=200)),
            ],
        ),
        migrations.CreateModel(
            name='Release',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=120)),
                ('team', models.CharField(max_length=40)),
                ('summary', models.CharField(max_length=240)),
                ('embargo_code', models.CharField(blank=True, max_length=6)),
                ('published', models.DateField()),
            ],
            options={
                'ordering': ['id'],
            },
        ),
    ]
