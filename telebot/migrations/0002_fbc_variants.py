from django.db import migrations, models


def drop_fb2c_conversions(apps, schema_editor):
    # file_ids of fb2c-made epub/mobi uploads: re-convert with fbc on the next request.
    apps.get_model("telebot", "TelegramFileCache").objects.filter(variant__in=("epub", "mobi")).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("telebot", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(drop_fb2c_conversions, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="telegramfilecache",
            name="variant",
            field=models.CharField(choices=[("orig", "orig"), ("zip", "zip"), ("epub", "epub"),
                                            ("kepub", "kepub"), ("azw3", "azw3")], max_length=8),
        ),
    ]
