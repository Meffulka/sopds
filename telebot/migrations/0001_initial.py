import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("opds_catalog", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="TelegramFileCache",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("variant", models.CharField(choices=[("orig", "orig"), ("zip", "zip"), ("epub", "epub"),
                                                      ("mobi", "mobi")], max_length=8)),
                ("file_id", models.CharField(max_length=255)),
                ("created", models.DateTimeField(auto_now=True)),
                ("book", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                           to="opds_catalog.book")),
            ],
            options=dict(
                constraints=[models.UniqueConstraint(fields=("book", "variant"),
                                                     name="telebot_file_cache_book_variant")],
            ),
        ),
    ]
