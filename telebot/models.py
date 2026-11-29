from django.db import models

VARIANTS = (("orig", "orig"), ("zip", "zip"), ("epub", "epub"), ("kepub", "kepub"), ("azw3", "azw3"))


class TelegramFileCache(models.Model):
    """Telegram ``file_id`` of a book variant already uploaded once (re-sent without disk reads)."""

    book = models.ForeignKey("opds_catalog.Book", on_delete=models.CASCADE, related_name="+")
    variant = models.CharField(max_length=8, choices=VARIANTS)
    file_id = models.CharField(max_length=255)
    created = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["book", "variant"], name="telebot_file_cache_book_variant")]
