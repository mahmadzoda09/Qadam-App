"""Data model: a user's Month holds ordered Habits, each with daily Checks."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Month(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="months"
    )
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    title = models.CharField(max_length=120, default="Месяц")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "year", "month")
        ordering = ["-year", "-month"]
        verbose_name = "месяц"
        verbose_name_plural = "месяцы"

    def __str__(self):
        return f"{self.user} · {self.year}-{self.month:02d}"


class Habit(models.Model):
    month = models.ForeignKey(Month, on_delete=models.CASCADE, related_name="habits")
    emoji = models.CharField(max_length=8, blank=True, default="")
    name = models.CharField(max_length=120)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "привычка"
        verbose_name_plural = "привычки"

    def __str__(self):
        return f"{self.emoji} {self.name}".strip()


class Check(models.Model):
    habit = models.ForeignKey(Habit, on_delete=models.CASCADE, related_name="checks")
    date = models.DateField()
    done = models.BooleanField(default=True)

    class Meta:
        unique_together = ("habit", "date")
        indexes = [models.Index(fields=["habit", "date"], name="check_habit_date_idx")]
        ordering = ["date"]
        verbose_name = "отметка"
        verbose_name_plural = "отметки"

    def __str__(self):
        return f"{self.habit} · {self.date:%Y-%m-%d} · {'✓' if self.done else '✗'}"
