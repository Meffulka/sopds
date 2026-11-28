"""Fold 'Ё' into 'Е' in the stored search columns (fix-search-yo-normalization).

Frozen on purpose: does not import ``normalize_search``. Only rows that contain
'Ё' (or a decomposed E + U+0308) are touched, in primary-key ranges so that on a
large catalog each batch is a short autocommitted UPDATE (``atomic = False``);
re-running is idempotent. Full recomputation from the source columns is
``manage.py sopds_util renormalize``.

Reverse is a no-op: title/full_name/ser are untouched, and normalized search
columns keep working with the previous code (it just never matched 'ё').
"""
from django.db import migrations
from django.db.models import F, Max, Min, Q, Value
from django.db.models.functions import Replace

BATCH = 5000
COLUMNS = (("Book", "search_title"), ("Author", "search_full_name"), ("Series", "search_ser"))
COMBINING_DIAERESIS = "̈"


def fold_yo(apps, schema_editor):
    for model_name, col in COLUMNS:
        model = apps.get_model("opds_catalog", model_name)
        bounds = model.objects.aggregate(lo=Min("id"), hi=Max("id"))
        if bounds["lo"] is None:
            continue
        expr = Replace(Replace(F(col), Value("Е" + COMBINING_DIAERESIS), Value("Е")), Value("Ё"), Value("Е"))
        dirty = Q(("%s__contains" % col, "Ё")) | Q(("%s__contains" % col, COMBINING_DIAERESIS))
        for start in range(bounds["lo"], bounds["hi"] + 1, BATCH):
            (model.objects.filter(id__gte=start, id__lt=start + BATCH).filter(dirty)
             .update(**dict([(col, expr)])))


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("opds_catalog", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(fold_yo, migrations.RunPython.noop, elidable=True),
    ]
